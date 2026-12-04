import { useState } from "react";
import { Check, Copy, Cpu, Terminal, ShieldAlert, ShieldCheck } from "lucide-react";
import { Article, api } from "../api";

export function CodeProofPanel({ article }: { article: Article }) {
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(true);

  if (!article.generated_code && !article.is_code_verifiable) {
    return null;
  }

  const isRefuted = article.verdict === "REFUTED";
  const isVerified = article.verdict === "VERIFIED";

  const handleCopy = () => {
    if (!article.generated_code) return;
    navigator.clipboard.writeText(article.generated_code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
    api.trackReader(article.id, "code_expand", 15).catch(() => {});
  };

  const toggleExpand = () => {
    const next = !expanded;
    setExpanded(next);
    if (next) {
      api.trackReader(article.id, "code_expand", 10).catch(() => {});
    }
  };

  return (
    <div
      className={`rounded-2xl border overflow-hidden ${
        isVerified
          ? "border-emerald-500/30 bg-emerald-950/15"
          : isRefuted
          ? "border-rose-500/30 bg-rose-950/15"
          : "border-slate-700/60 bg-slate-900/60"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-slate-800/80 bg-slate-900/80">
        <div className="flex items-center gap-2.5">
          {isVerified ? (
            <ShieldCheck className="w-5 h-5 text-emerald-400" />
          ) : isRefuted ? (
            <ShieldAlert className="w-5 h-5 text-rose-400" />
          ) : (
            <Terminal className="w-5 h-5 text-sky-400" />
          )}
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Автоматическая проверка кодом в изолированной песочнице
            </h3>
            <p className="text-xs text-slate-400">
              Python 3.12 · Без сети (`sandbox_net` internal) · exit_code={article.code_exit_code ?? "—"} ·{" "}
              {article.code_exec_ms ?? 0} ms
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {article.generated_code && (
            <button
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? "Скопировано" : "Копировать код"}
            </button>
          )}
          <button
            onClick={toggleExpand}
            className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition"
          >
            {expanded ? "Свернуть" : "Показать код"}
          </button>
        </div>
      </div>

      {article.claim_to_verify && (
        <div className="px-5 py-3 bg-slate-900/40 border-b border-slate-800/60 text-xs">
          <span className="text-slate-400 uppercase tracking-wider font-semibold mr-2">Проверяемый тезис:</span>
          <span className="text-slate-200">{article.claim_to_verify}</span>
        </div>
      )}

      {expanded && (
        <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-slate-800/80">
          <div className="p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-[11px] font-mono uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Cpu className="w-3.5 h-3.5 text-sky-400" />
                verify.py (сгенерировано агентом)
              </span>
            </div>
            <pre className="font-mono text-xs leading-relaxed text-slate-200 bg-slate-950/90 border border-slate-800 rounded-xl p-4 overflow-x-auto max-h-80">
              <code>{article.generated_code || "# Код не прикреплён"}</code>
            </pre>
          </div>

          <div className="p-4 flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-mono uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Terminal className="w-3.5 h-3.5 text-emerald-400" />
                Вывод контейнера code-sandbox
              </span>
              <span
                className={`font-mono text-[11px] px-2 py-0.5 rounded ${
                  article.code_exit_code === 0
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "bg-rose-500/15 text-rose-300"
                }`}
              >
                exit {article.code_exit_code ?? "?"} · {article.code_exec_ms ?? 0}ms
              </span>
            </div>
            <pre className="font-mono text-xs leading-relaxed text-emerald-200/95 bg-black/70 border border-slate-800 rounded-xl p-4 overflow-x-auto max-h-52 whitespace-pre-wrap">
              {article.code_stdout?.trim() || "(stdout пустой)"}
            </pre>
            {article.code_stderr?.trim() && (
              <pre className="font-mono text-xs leading-relaxed text-rose-300 bg-rose-950/30 border border-rose-500/30 rounded-xl p-3 overflow-x-auto max-h-32 whitespace-pre-wrap">
                {article.code_stderr}
              </pre>
            )}
            {article.verdict_explanation && (
              <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-3.5 text-xs text-slate-200 leading-relaxed">
                <span className="font-semibold text-slate-100 block mb-1">Заключение агента-судьи:</span>
                {article.verdict_explanation}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
