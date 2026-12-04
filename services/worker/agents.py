import json
import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from shared.config import get_settings
from shared.db import get_auto_approve_policy, get_deepseek_config, get_deepseek_spend
from shared.models import Article, RawPost, VerificationRun
from shared.streams import STREAM_PIPELINE_EVENTS, publish_stream
from shared.telemetry import SANDBOX_EXEC_DURATION, build_pipeline_event
from worker.deepseek_client import DeepSeekClient, DeepSeekUnavailableError
from worker.web_search import build_search_query, search_web_evidence

logger = logging.getLogger("codefact.agents")
settings = get_settings()

FACT_CHECK_SYSTEM = """Ты — главный редактор и фактчекер IT-портала с автоматической верификацией кодом.
Тебе даны один или несколько постов из IT Telegram-каналов и результаты свежего поиска в интернете.
Твои задачи:
1. Объединить факты из переданных постов и веб-источников, отбросить кликбейт, рекламу и неподтверждённые слухи.
2. Сформулировать новость максимально ёмко, чётко и профессионально на русском языке (в Markdown).
3. Оценить фактологичность (factuality_score от 0.0 до 1.0) и является ли новость слухом (is_rumor: true/false).
4. Определить, содержит ли новость конкретное техническое утверждение, которое РЕАЛЬНО можно проверить запуском изолированного Python 3.12 скрипта (только стандартная библиотека Python + numpy, БЕЗ доступа к интернету и внешним API).
   Примеры проверяемого кодом: поведение языка Python / алгоритмы / математика / структуры данных / парсинг / регулярки / криптография / производительность stdlib / numpy / SQLite in-memory / JSON / datetime / float / IEEE-754.
   Примеры НЕ проверяемого кодом: кадровые новости, релиз коммерческого продукта с закрытым API, обсуждение бизнеса/законов, выход новой видеокарты или облачного тарифа.

Ответь СТРОГО валидным JSON объектом со следующими ключами:
{
  "title": "Ёмкий заголовок на русском (до 140 символов)",
  "summary": "Краткое резюме в 1-2 предложениях на русском",
  "body_markdown": "Структурированный текст новости в Markdown (### Суть, ### Детали, ### Фактчекинг)",
  "topic": "один из: python, ai-ml, security, devops, web, databases, rust-go, hardware, engineering, general",
  "tags": ["tag1", "tag2", "tag3"],
  "factuality_score": 0.85,
  "is_rumor": false,
  "fact_check_summary": "Краткий вывод по сверке с источниками в сети и между каналами",
  "is_code_verifiable": false,
  "claim_to_verify": "Конкретное проверяемое кодом утверждение (или пустая строка если is_code_verifiable=false)"
}"""

CODE_GEN_SYSTEM = """Ты — инженер-верификатор. Напиши короткий, воспроизводимый и самодостаточный скрипт на Python 3.12, который эмпирически проверяет указанное техническое утверждение.
Правила песочницы:
- Доступны ТОЛЬКО стандартная библиотека Python 3.12 (math, statistics, re, json, sqlite3, timeit, decimal, hashlib, asyncio, collections, itertools, dataclasses, typing и т.д.) и numpy.
- НЕТ доступа к интернету. ЗАПРЕЩЕНЫ импорты: socket, urllib, http, subprocess, multiprocessing, ctypes, shutil, ssl, resource, signal.
- ЗАПРЕЩЕНЫ функции: eval, exec, compile, __import__, input.
- Скрипт должен работать быстро (< 4 секунд) и печатать ясный, однозначный результат проверки (включая фактические значения и строку вида CLAIM_SUPPORTED: True или CLAIM_SUPPORTED: False).
- НЕ подгоняй вывод под утверждение — честно проверяй реальное поведение!

Ответь СТРОГО валидным JSON объектом:
{
  "code": "полный исходный код Python",
  "expected_behavior": "что должен вывести код, если утверждение статьи верно"
}"""

JUDGE_SYSTEM = """Ты — строгий технический судья верификации новостей.
Тебе даны: утверждение статьи, сгенерированный проверочный код, его фактический вывод (stdout/stderr) и код возврата (exit_code).
Вынеси вердикт:
- "VERIFIED" — если код выполнился корректно (exit_code == 0) и фактический вывод ПОДТВЕРЖДАЕТ концепцию/утверждение статьи.
- "REFUTED" — если код выполнился корректно (exit_code == 0), но фактический вывод ОПРОВЕРГАЕТ или противоречит утверждению статьи.
- "NEWS_ONLY" — если утверждение оказалось невозможно корректно проверить в офлайн-песочнице Python (или код упал из-за отсутствия внешней библиотеки/API, не связанной с истинностью новости).

Ответь СТРОГО валидным JSON объектом:
{
  "verdict": "VERIFIED | REFUTED | NEWS_ONLY",
  "explanation": "Понятное объяснение вердикта на русском языке со ссылкой на фактический вывод кода (2-4 предложения)",
  "updated_title": "Опционально уточнённый заголовок, если вердикт REFUTED (например: 'Опровержение: ...'), иначе пустая строка"
}"""


def _tokenize(text: str) -> set[str]:
    cleaned = re.sub(r"https?://\S+", " ", text.lower())
    words = re.findall(r"[a-zA-Z0-9\u0400-\u04FF]{4,}", cleaned)
    return set(words)


def _slugify(title: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9\u0400-\u04FF]+", "-", title.lower()).strip("-")
    base = clean[:80] if clean else "news"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def find_related_posts(session: Session, post: RawPost, hours_window: int = 36) -> list[RawPost]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours_window)
    candidates = session.scalars(
        select(RawPost)
        .where(
            RawPost.id != post.id,
            RawPost.is_synthetic.is_(False),
            RawPost.scraped_at >= since,
        )
        .order_by(desc(RawPost.scraped_at))
        .limit(80)
    ).all()

    base_tokens = _tokenize(post.raw_text)
    if len(base_tokens) < 5:
        return []

    related: list[RawPost] = []
    for cand in candidates:
        if cand.channel_username == post.channel_username:
            continue
        ctok = _tokenize(cand.raw_text)
        if not ctok:
            continue
        inter = len(base_tokens & ctok)
        union = len(base_tokens | ctok)
        jaccard = inter / union if union else 0.0
        if jaccard >= 0.28 and inter >= 4:
            related.append(cand)
            if len(related) >= 3:
                break
    return related


def execute_in_sandbox(code: str, language: str = "python", timeout_seconds: float = 8.0) -> dict[str, Any]:
    start = time.perf_counter()
    with httpx.Client(timeout=timeout_seconds + 5.0) as client:
        resp = client.post(
            f"{settings.sandbox_url}/execute",
            json={"code": code, "language": language, "timeout_seconds": timeout_seconds},
        )
        resp.raise_for_status()
        res = resp.json()
    SANDBOX_EXEC_DURATION.observe(time.perf_counter() - start)
    return res


def evaluate_auto_approve(
    *,
    policy: dict[str, Any],
    verdict: str,
    is_code_verifiable: bool,
    code_exit_code: int | None,
    factuality_score: float,
    is_rumor: bool,
    freshness_hours: float,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    passed = True

    if not policy.get("enabled", True):
        return False, ["auto_approve_disabled"]

    max_hours = float(policy.get("max_freshness_hours", 48.0))
    if freshness_hours <= max_hours:
        reasons.append(f"freshness_ok:{freshness_hours:.1f}h<={max_hours:.0f}h")
    else:
        passed = False
        reasons.append(f"stale_news:{freshness_hours:.1f}h>{max_hours:.0f}h")

    min_fact = float(policy.get("min_factuality_score", 0.65))
    if factuality_score >= min_fact:
        reasons.append(f"factuality_ok:{factuality_score:.2f}>={min_fact:.2f}")
    else:
        passed = False
        reasons.append(f"low_factuality:{factuality_score:.2f}<{min_fact:.2f}")

    if policy.get("reject_rumors", True):
        if is_rumor:
            passed = False
            reasons.append("rumor_detected")
        else:
            reasons.append("not_a_rumor")

    if verdict == "VERIFIED":
        if is_code_verifiable and policy.get("require_code_execution_if_verifiable", True) and code_exit_code != 0:
            passed = False
            reasons.append("code_failed_execution")
        elif policy.get("auto_publish_verified", True):
            reasons.append("code_verified_allowed")
        else:
            passed = False
            reasons.append("verified_manual_review_required")
    elif verdict == "REFUTED":
        if is_code_verifiable and policy.get("require_code_execution_if_verifiable", True) and code_exit_code != 0:
            passed = False
            reasons.append("code_failed_execution")
        elif policy.get("auto_publish_refuted", True):
            reasons.append("code_refuted_auto_publish")
        else:
            passed = False
            reasons.append("refuted_manual_review_required")
    elif verdict == "NEWS_ONLY":
        if policy.get("auto_publish_news_only", True):
            reasons.append("news_only_allowed")
        else:
            passed = False
            reasons.append("news_only_manual_review_required")
    else:
        passed = False
        reasons.append(f"verdict_{verdict.lower()}_requires_review")

    return passed, reasons


def _detect_topic_heuristic(text: str) -> str:
    low = text.lower()
    mapping = [
        ("python", ("python", "питон", "django", "fastapi", "pydantic", "pytest", "asyncio", "pep ")),
        ("ai-ml", ("llm", "gpt", "deepseek", "нейросет", "claude", "gemini", "openai", "transformer", "rag", "ии ", "ai ")),
        ("security", ("уязвимост", "cve-", "взлом", "эксплоит", "хакер", "ddos", "безопасност", "ransomware", "zero-day")),
        ("devops", ("docker", "kubernetes", "k8s", "linux", "nginx", "ci/cd", "devops", "terraform", "облак")),
        ("databases", ("postgres", "clickhouse", "redis", "sqlite", "mysql", "sql", "баз данн", "mongodb")),
        ("rust-go", ("rust", "golang", " go ", "cargo", "компилятор", "c++")),
        ("web", ("javascript", "typescript", "react", "vue", "browser", "chrome", "css", "node.js", "nextjs")),
    ]
    for topic, keys in mapping:
        if any(k in low for k in keys):
            return topic
    return "engineering"


def _heuristic_fallback_pipeline(
    raw_text: str,
    channel: str,
    web_sources: list[dict[str, Any]],
    fallback_reason: str,
) -> dict[str, Any]:
    lines = [ln.strip() for ln in raw_text.strip().splitlines() if ln.strip()]
    first_line = re.sub(r"[🔥⚡🚀❗🔴🟢💡📌👉👇]+", "", lines[0] if lines else "IT-новость").strip()
    title = (first_line[:130] + "...") if len(first_line) > 130 else first_line
    if len(title) < 12:
        title = f"IT-новость из @{channel}: {raw_text[:80].strip()}"

    body_clean = "\n\n".join(lines[:10])
    summary = (lines[1] if len(lines) > 1 else raw_text)[:240].strip()
    topic = _detect_topic_heuristic(raw_text)
    lower = raw_text.lower()
    is_rumor = any(w in lower for w in ("слух", "инсайд", "якобы", "неподтвержд", "rumor", "leak"))
    factuality = 0.58 if is_rumor else (0.78 if web_sources else 0.72)

    # Detect embedded Python code blocks for real sandbox verification even in preview mode
    code_match = re.search(r"```(?:python|py)?\s*\n(.*?)```", raw_text, flags=re.DOTALL | re.IGNORECASE)
    generated_code = None
    is_code_verifiable = False
    claim = None
    verdict = "NEWS_ONLY"
    sandbox_res = None
    explanation = (
        f"Обработано в режиме предпросмотра ({fallback_reason}). "
        "Добавьте DeepSeek API ключ в Админ-панели и нажмите «Перепроверить ИИ» для полного агентного разбора."
    )

    if code_match and len(code_match.group(1).strip()) >= 15:
        generated_code = code_match.group(1).strip()
        is_code_verifiable = True
        claim = "Исполняемость приведённого в новости фрагмента Python-кода."
        try:
            sandbox_res = execute_in_sandbox(generated_code)
            if sandbox_res["exit_code"] == 0:
                verdict = "VERIFIED"
                explanation = "Фрагмент Python-кода из поста успешно выполнен в изолированной песочнице (exit code 0)."
            else:
                verdict = "REFUTED"
                explanation = f"Фрагмент кода завершился с ошибкой (exit code {sandbox_res['exit_code']}) в песочнице."
        except Exception as exc:
            explanation = f"Не удалось выполнить код в песочнице: {exc}"

    body_markdown = (
        f"### Выжимка новости\n{body_clean}\n\n"
        f"> *Примечание: статья обработана в базовом режиме (`{fallback_reason}`). "
        f"Для глубокой переработки и генерации проверочного кода через DeepSeek добавьте API-ключ в Админ-панели.*"
    )

    return {
        "title": title,
        "summary": summary,
        "body_markdown": body_markdown,
        "topic": topic,
        "tags": [topic, channel, "telegram"],
        "factuality_score": factuality,
        "is_rumor": is_rumor,
        "fact_check_summary": (
            f"Найдено {len(web_sources)} смежных веб-источников. Требуется DeepSeek API ключ для семантической сверки."
            if web_sources
            else "Базовая эвристическая оценка (DeepSeek API ключ ещё не задан)."
        ),
        "is_code_verifiable": is_code_verifiable,
        "claim_to_verify": claim,
        "generated_code": generated_code,
        "sandbox_res": sandbox_res,
        "verdict": verdict,
        "verdict_explanation": explanation,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cost_usd": 0.0,
        "used_mock": True,
    }


def run_verification_pipeline(
    session: Session,
    *,
    raw_text: str,
    channel_username: str,
    source_urls: list[str],
    source_published_at: datetime,
    related_posts: list[RawPost] | None = None,
    existing_article: Article | None = None,
    merged_post_ids: list[str] | None = None,
    trigger: str = "auto",
) -> Article:
    t0 = time.perf_counter()
    policy = get_auto_approve_policy(session)
    ds_cfg = get_deepseek_config(session)
    ds_spend = get_deepseek_spend(session)

    now = datetime.now(timezone.utc)
    freshness_hours = max(0.0, (now - source_published_at).total_seconds() / 3600.0)
    related_posts = related_posts or []
    merged_post_ids = merged_post_ids or []

    # 1. Web Fact-Check Search
    web_sources: list[dict[str, Any]] = []
    if policy.get("enable_web_fact_check", True):
        query = build_search_query(raw_text)
        if query:
            web_sources = search_web_evidence(query, max_results=5)

    # 2. Run DeepSeek Agent Pipeline (or safe fallback if key absent / budget hit)
    client = DeepSeekClient(ds_cfg, ds_spend)
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_cost_usd = 0.0
    used_mock = False
    error_message = None

    try:
        client.ensure_available()

        cross_block = ""
        if related_posts:
            snippets = [f"- [@{p.channel_username}]: {p.raw_text[:700]}" for p in related_posts]
            cross_block = "\n\nПохожие новости из других Telegram-каналов (для объединения и сверки):\n" + "\n".join(snippets)

        web_block = ""
        if web_sources:
            ws = [f"- [{s['source']}] {s['title']} ({s['url']}): {s.get('snippet', '')}" for s in web_sources]
            web_block = "\n\nРезультаты веб-поиска для фактчекинга:\n" + "\n".join(ws)

        user_prompt = (
            f"Основной пост из Telegram-канала @{channel_username} (опубликован {source_published_at.isoformat()}):\n"
            f"{raw_text[:3500]}"
            f"{cross_block}"
            f"{web_block}"
        )

        fc_res = client.chat_json(FACT_CHECK_SYSTEM, user_prompt, temperature=0.2, max_tokens=1600)
        total_prompt_tokens += fc_res.prompt_tokens
        total_completion_tokens += fc_res.completion_tokens
        total_cost_usd += fc_res.cost_usd
        fc = fc_res.data

        title = str(fc.get("title") or "IT-новость").strip()[:380]
        summary = str(fc.get("summary") or raw_text[:240]).strip()
        body_markdown = str(fc.get("body_markdown") or raw_text).strip()
        topic = str(fc.get("topic") or "general").strip().lower()[:60]
        tags = fc.get("tags") if isinstance(fc.get("tags"), list) else [topic]
        tags = [str(t).strip().lower()[:32] for t in tags[:6] if str(t).strip()]
        factuality_score = max(0.0, min(1.0, float(fc.get("factuality_score", 0.75))))
        is_rumor = bool(fc.get("is_rumor", False))
        fact_check_summary = str(fc.get("fact_check_summary") or "").strip()
        is_code_verifiable = bool(fc.get("is_code_verifiable", False))
        claim_to_verify = str(fc.get("claim_to_verify") or "").strip() or None

        publish_stream(
            STREAM_PIPELINE_EVENTS,
            build_pipeline_event(
                stage="fact_checked",
                source_type="telegram" if trigger == "auto" else "manual",
                is_synthetic=False,
                scenario="real",
                channel=channel_username,
                topic=topic,
                verdict="PENDING",
                status="PROCESSING",
                is_code_verifiable=is_code_verifiable,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                factuality_score=factuality_score,
                is_rumor=is_rumor,
                freshness_hours=freshness_hours,
                llm_tokens=fc_res.prompt_tokens + fc_res.completion_tokens,
                llm_cost_usd=fc_res.cost_usd,
            ),
        )

        generated_code = None
        sandbox_res = None
        verdict = "NEWS_ONLY"
        verdict_explanation = "Статья носит информационный характер и не требует верификации кодом."

        # Stage 3 & 4: Code Generation + Sandbox Execution + Judge
        if is_code_verifiable and claim_to_verify:
            cg_prompt = (
                f"Заголовок новости: {title}\n"
                f"Проверяемое техническое утверждение: {claim_to_verify}\n"
                f"Контекст: {summary}"
            )
            cg_res = client.chat_json(CODE_GEN_SYSTEM, cg_prompt, temperature=0.1, max_tokens=1200)
            total_prompt_tokens += cg_res.prompt_tokens
            total_completion_tokens += cg_res.completion_tokens
            total_cost_usd += cg_res.cost_usd

            generated_code = str(cg_res.data.get("code") or "").strip()
            expected_behavior = str(cg_res.data.get("expected_behavior") or "").strip()

            if generated_code:
                sandbox_res = execute_in_sandbox(generated_code, language="python", timeout_seconds=8.0)

                # One self-repair pass if the agent's own test script hit a syntax or sandbox import restriction
                if sandbox_res["exit_code"] != 0 and (
                    sandbox_res.get("blocked_reason")
                    or "SyntaxError" in (sandbox_res.get("stderr") or "")
                    or "ModuleNotFoundError" in (sandbox_res.get("stderr") or "")
                ):
                    fix_prompt = (
                        f"Предыдущий проверочный скрипт завершился ошибкой в песочнице:\n"
                        f"stderr: {sandbox_res.get('stderr', '')[:800]}\n"
                        f"Исходный код:\n{generated_code}\n\n"
                        f"Исправь скрипт, используя ТОЛЬКО разрешённую стандартную библиотеку Python 3.12 и numpy."
                    )
                    try:
                        fix_res = client.chat_json(CODE_GEN_SYSTEM, fix_prompt, temperature=0.1, max_tokens=1200)
                        total_prompt_tokens += fix_res.prompt_tokens
                        total_completion_tokens += fix_res.completion_tokens
                        total_cost_usd += fix_res.cost_usd
                        fixed_code = str(fix_res.data.get("code") or "").strip()
                        if fixed_code:
                            generated_code = fixed_code
                            sandbox_res = execute_in_sandbox(generated_code, language="python", timeout_seconds=8.0)
                    except Exception as exc:
                        logger.warning("Code self-repair failed: %s", exc)

                # Judge Verdict
                judge_prompt = (
                    f"Заголовок: {title}\n"
                    f"Проверяемое утверждение: {claim_to_verify}\n"
                    f"Ожидаемое поведение при истинности: {expected_behavior}\n\n"
                    f"Выполненный код:\n```python\n{generated_code}\n```\n\n"
                    f"exit_code: {sandbox_res['exit_code']}\n"
                    f"exec_ms: {sandbox_res['exec_ms']}\n"
                    f"stdout:\n{sandbox_res.get('stdout', '')[:2500]}\n"
                    f"stderr:\n{sandbox_res.get('stderr', '')[:1200]}"
                )
                j_res = client.chat_json(JUDGE_SYSTEM, judge_prompt, temperature=0.1, max_tokens=700)
                total_prompt_tokens += j_res.prompt_tokens
                total_completion_tokens += j_res.completion_tokens
                total_cost_usd += j_res.cost_usd

                raw_verdict = str(j_res.data.get("verdict") or "NEWS_ONLY").upper().strip()
                verdict = raw_verdict if raw_verdict in {"VERIFIED", "REFUTED", "NEWS_ONLY"} else "NEWS_ONLY"
                verdict_explanation = str(j_res.data.get("explanation") or "").strip()
                updated_title = str(j_res.data.get("updated_title") or "").strip()
                if verdict == "REFUTED" and updated_title:
                    title = updated_title[:380]

                publish_stream(
                    STREAM_PIPELINE_EVENTS,
                    build_pipeline_event(
                        stage="code_tested",
                        source_type="telegram" if trigger == "auto" else "manual",
                        is_synthetic=False,
                        scenario="real",
                        channel=channel_username,
                        topic=topic,
                        verdict=verdict,
                        status="PROCESSING",
                        is_code_verifiable=True,
                        code_exit_code=sandbox_res["exit_code"],
                        code_exec_ms=sandbox_res["exec_ms"],
                        latency_ms=int((time.perf_counter() - t0) * 1000),
                        factuality_score=factuality_score,
                        is_rumor=is_rumor,
                        freshness_hours=freshness_hours,
                        llm_tokens=cg_res.prompt_tokens + cg_res.completion_tokens + j_res.prompt_tokens + j_res.completion_tokens,
                        llm_cost_usd=cg_res.cost_usd + j_res.cost_usd,
                    ),
                )

    except DeepSeekUnavailableError as exc:
        used_mock = True
        fb = _heuristic_fallback_pipeline(raw_text, channel_username, web_sources, str(exc))
        title = fb["title"]
        summary = fb["summary"]
        body_markdown = fb["body_markdown"]
        topic = fb["topic"]
        tags = fb["tags"]
        factuality_score = fb["factuality_score"]
        is_rumor = fb["is_rumor"]
        fact_check_summary = fb["fact_check_summary"]
        is_code_verifiable = fb["is_code_verifiable"]
        claim_to_verify = fb["claim_to_verify"]
        generated_code = fb["generated_code"]
        sandbox_res = fb["sandbox_res"]
        verdict = fb["verdict"]
        verdict_explanation = fb["verdict_explanation"]

        publish_stream(
            STREAM_PIPELINE_EVENTS,
            build_pipeline_event(
                stage="fact_checked",
                source_type="telegram" if trigger == "auto" else "manual",
                is_synthetic=False,
                scenario="real",
                channel=channel_username,
                topic=topic,
                verdict=verdict,
                status="PROCESSING",
                is_code_verifiable=is_code_verifiable,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                factuality_score=factuality_score,
                is_rumor=is_rumor,
                freshness_hours=freshness_hours,
            ),
        )
    except Exception as exc:
        logger.exception("DeepSeek pipeline error on @%s: %s", channel_username, exc)
        error_message = str(exc)
        used_mock = True
        fb = _heuristic_fallback_pipeline(raw_text, channel_username, web_sources, f"llm_error:{type(exc).__name__}")
        title = fb["title"]
        summary = fb["summary"]
        body_markdown = fb["body_markdown"]
        topic = fb["topic"]
        tags = fb["tags"]
        factuality_score = fb["factuality_score"]
        is_rumor = fb["is_rumor"]
        fact_check_summary = f"Ошибка LLM-агента ({exc}); применён резервный разбор."
        is_code_verifiable = fb["is_code_verifiable"]
        claim_to_verify = fb["claim_to_verify"]
        generated_code = fb["generated_code"]
        sandbox_res = fb["sandbox_res"]
        verdict = fb["verdict"]
        verdict_explanation = fb["verdict_explanation"]

        publish_stream(
            STREAM_PIPELINE_EVENTS,
            build_pipeline_event(
                stage="error",
                source_type="telegram" if trigger == "auto" else "manual",
                is_synthetic=False,
                scenario="real",
                channel=channel_username,
                topic=topic,
                verdict="ERROR",
                status="ERROR",
                latency_ms=int((time.perf_counter() - t0) * 1000),
                error_type=type(exc).__name__,
            ),
        )

    # Stage 5: Auto-Approve Policy Evaluation
    code_exit = sandbox_res["exit_code"] if sandbox_res else None
    auto_ok, reasons = evaluate_auto_approve(
        policy=policy,
        verdict=verdict,
        is_code_verifiable=is_code_verifiable,
        code_exit_code=code_exit,
        factuality_score=factuality_score,
        is_rumor=is_rumor,
        freshness_hours=freshness_hours,
    )
    final_status = "PUBLISHED" if auto_ok else "PENDING_REVIEW"

    all_urls = list(dict.fromkeys(source_urls + [p.post_url for p in related_posts if p.post_url]))
    all_merged = list(dict.fromkeys(merged_post_ids + [p.external_post_id for p in related_posts]))

    if existing_article is None:
        article = Article(
            slug=_slugify(title),
            title=title,
            summary=summary,
            body_markdown=body_markdown,
            topic=topic,
            tags=tags,
            language="ru",
            source_channel=channel_username,
            source_urls=all_urls,
            merged_post_ids=all_merged,
            verdict=verdict,
            status=final_status,
            auto_approved=auto_ok,
            auto_approve_reasons=reasons,
            is_code_verifiable=is_code_verifiable,
            claim_to_verify=claim_to_verify,
            generated_code=generated_code,
            code_language="python",
            code_exit_code=sandbox_res["exit_code"] if sandbox_res else None,
            code_stdout=sandbox_res["stdout"] if sandbox_res else None,
            code_stderr=sandbox_res["stderr"] if sandbox_res else None,
            code_exec_ms=sandbox_res["exec_ms"] if sandbox_res else None,
            verdict_explanation=verdict_explanation,
            fact_check_summary=fact_check_summary,
            fact_check_sources=web_sources,
            factuality_score=factuality_score,
            is_rumor=is_rumor,
            freshness_hours=freshness_hours,
            is_synthetic=False,
            llm_tokens_used=total_prompt_tokens + total_completion_tokens,
            llm_cost_usd=total_cost_usd,
            source_published_at=source_published_at,
            published_at=now if final_status == "PUBLISHED" else None,
        )
        session.add(article)
        session.flush()
    else:
        article = existing_article
        article.title = title
        article.summary = summary
        article.body_markdown = body_markdown
        article.topic = topic
        article.tags = tags
        article.verdict = verdict
        article.auto_approved = auto_ok
        article.auto_approve_reasons = reasons
        if auto_ok:
            article.status = "PUBLISHED"
            if article.published_at is None:
                article.published_at = now
        else:
            article.status = "PENDING_REVIEW"
        article.is_code_verifiable = is_code_verifiable
        article.claim_to_verify = claim_to_verify
        article.generated_code = generated_code
        article.code_exit_code = sandbox_res["exit_code"] if sandbox_res else None
        article.code_stdout = sandbox_res["stdout"] if sandbox_res else None
        article.code_stderr = sandbox_res["stderr"] if sandbox_res else None
        article.code_exec_ms = sandbox_res["exec_ms"] if sandbox_res else None
        article.verdict_explanation = verdict_explanation
        article.fact_check_summary = fact_check_summary
        article.fact_check_sources = web_sources
        article.factuality_score = factuality_score
        article.is_rumor = is_rumor
        article.freshness_hours = freshness_hours
        article.llm_tokens_used = (article.llm_tokens_used or 0) + total_prompt_tokens + total_completion_tokens
        article.llm_cost_usd = (article.llm_cost_usd or 0.0) + total_cost_usd
        article.updated_at = now
        session.flush()

    duration_ms = int((time.perf_counter() - t0) * 1000)
    session.add(
        VerificationRun(
            article_id=article.id,
            trigger=trigger,
            verdict=verdict,
            factuality_score=factuality_score,
            is_rumor=is_rumor,
            code_executed=sandbox_res is not None,
            code_exit_code=sandbox_res["exit_code"] if sandbox_res else None,
            code_exec_ms=sandbox_res["exec_ms"] if sandbox_res else None,
            prompt_tokens=total_prompt_tokens,
            completion_tokens=total_completion_tokens,
            cost_usd=total_cost_usd,
            duration_ms=duration_ms,
            used_mock=used_mock,
            error_message=error_message,
        )
    )
    session.flush()

    publish_stream(
        STREAM_PIPELINE_EVENTS,
        build_pipeline_event(
            stage="published" if final_status == "PUBLISHED" else "pending_review",
            source_type="telegram" if trigger == "auto" else "manual",
            is_synthetic=False,
            scenario="real",
            channel=channel_username,
            topic=topic,
            verdict=verdict,
            status=final_status,
            is_code_verifiable=is_code_verifiable,
            code_exit_code=sandbox_res["exit_code"] if sandbox_res else 0,
            code_exec_ms=sandbox_res["exec_ms"] if sandbox_res else 0,
            latency_ms=duration_ms,
            factuality_score=factuality_score,
            is_rumor=is_rumor,
            freshness_hours=freshness_hours,
            llm_tokens=total_prompt_tokens + total_completion_tokens,
            llm_cost_usd=total_cost_usd,
            article_id=article.id,
        ),
    )

    return article
