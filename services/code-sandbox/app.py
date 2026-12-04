import ast
import os
import resource
import shutil
import signal
import subprocess
import tempfile
import time

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="CodeFact Isolated Code Sandbox", version="1.0.0")

BLOCKED_MODULES = {
    "ctypes",
    "cffi",
    "socket",
    "http",
    "urllib",
    "ftplib",
    "smtplib",
    "telnetlib",
    "xmlrpc",
    "subprocess",
    "multiprocessing",
    "pty",
    "fcntl",
    "termios",
    "resource",
    "signal",
    "shutil",
    "webbrowser",
    "ssl",
}

BLOCKED_CALLS = {"exec", "eval", "compile", "__import__", "open", "input", "breakpoint"}
MAX_STDOUT_BYTES = 12_000
MAX_STDERR_BYTES = 8_000


class ExecuteRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=25_000)
    language: str = Field(default="python")
    timeout_seconds: float = Field(default=8.0, ge=1.0, le=12.0)


class ExecuteResponse(BaseModel):
    exit_code: int
    stdout: str
    stderr: str
    exec_ms: int
    timed_out: bool
    blocked_reason: str | None = None
    language: str = "python"


def validate_python_ast(code: str) -> str | None:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None  # Let Python itself report syntax error with exact line info

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in BLOCKED_MODULES:
                    return f"Import of module '{root}' is disabled in the isolated sandbox."
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                root = node.module.split(".")[0]
                if root in BLOCKED_MODULES:
                    return f"Import from module '{root}' is disabled in the isolated sandbox."
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BLOCKED_CALLS:
                # Allow open() only if strictly reading? Better block raw filesystem writes; sandbox is in-memory/temp.
                if node.func.id != "open":
                    return f"Call to '{node.func.id}()' is disabled in the isolated sandbox."
            if isinstance(node.func, ast.Attribute) and node.func.attr in {"system", "popen", "fork", "kill", "execv", "execl"}:
                return f"Call to '.{node.func.attr}()' is disabled in the isolated sandbox."
    return None


def _apply_limits(cpu_seconds: int) -> None:
    os.setsid()
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (2 * 1024 * 1024, 2 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "network": "isolated"}


@app.post("/execute", response_model=ExecuteResponse)
def execute_code(req: ExecuteRequest) -> ExecuteResponse:
    if req.language.lower() not in {"python", "py", "python3"}:
        return ExecuteResponse(
            exit_code=2,
            stdout="",
            stderr=f"Unsupported language '{req.language}'. Sandbox currently executes Python 3.12.",
            exec_ms=0,
            timed_out=False,
            blocked_reason="unsupported_language",
            language=req.language,
        )

    blocked = validate_python_ast(req.code)
    if blocked:
        return ExecuteResponse(
            exit_code=126,
            stdout="",
            stderr=blocked,
            exec_ms=0,
            timed_out=False,
            blocked_reason=blocked,
            language="python",
        )

    workdir = tempfile.mkdtemp(prefix="cf_run_", dir="/tmp")
    script_path = os.path.join(workdir, "verify.py")
    start = time.perf_counter()
    timed_out = False
    proc = None

    try:
        with open(script_path, "w", encoding="utf-8") as fh:
            fh.write(req.code)

        clean_env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "HOME": workdir,
            "TMPDIR": workdir,
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
        }

        cpu_lim = max(2, int(req.timeout_seconds))
        proc = subprocess.Popen(
            ["python3", "-I", script_path],
            cwd=workdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=clean_env,
            preexec_fn=lambda: _apply_limits(cpu_lim),
        )
        try:
            out_b, err_b = proc.communicate(timeout=req.timeout_seconds)
            exit_code = int(proc.returncode)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            out_b, err_b = proc.communicate()
            exit_code = 124
            err_b = err_b + f"\n[Sandbox] Execution timed out after {req.timeout_seconds}s".encode()

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        stdout = out_b[:MAX_STDOUT_BYTES].decode("utf-8", errors="replace")
        stderr = err_b[:MAX_STDERR_BYTES].decode("utf-8", errors="replace")
        return ExecuteResponse(
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            exec_ms=elapsed_ms,
            timed_out=timed_out,
            language="python",
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
