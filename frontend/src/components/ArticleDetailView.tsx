import { useEffect, useRef } from "react";
import { ArrowLeft, CheckCircle2, Clock, ExternalLink, Eye, Globe, ShieldCheck, Sparkles } from "lucide-react";
import { Article, api } from "../api";
import { CodeProofPanel } from "./CodeProofPanel";
import { VerdictBadge } from "./VerdictBadge";

interface Props {
  article: Article;
  onBack: () => void;
}

export function ArticleDetailView({ article, onBack }: Props) {
  const openedAt = useRef(Date.now());

  useEffect(() => {
    openedAt.current = Date.now();
    return () => {
      const dwell = Math.max(1, Math.round((Date.now() - openedAt.current) / 1000));
      if (dwell >= 3) {
        api.trackReader(article.id, "dwell", dwell).catch(() => {});
      }
    };
  }, [article.id]);

  const paragraphs = (article.body_markdown || "").split(/\n\n+/).filter(Boolean);

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <button
        onClick={onBack}
        className="inline-flex items-center gap-2 text-xs font-medium text-slate-300 hover:text-emerald-300 transition"
      >
        <ArrowLeft className="w-4 h-4" />
        Вернуться к ленте новостей
      </button>

      <article className="rounded-3xl border border-slate-800 bg-slate-900/75 p-6 md:p-8 space-y-6 shadow-2xl">
        <header className="space-y-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <VerdictBadge verdict={article.verdict} size="md" />
            <span className="px-2.5 py-1 rounded-full bg-slate-800 text-xs font-mono text-slate-300">
              @{article.source_channel}
            </span>
            <span className="px-2.5 py-1 rounded-full bg-slate-800/70 text-xs text-slate-300">
              #{article.topic}
            </span>
            {article.auto_approved && (
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-[11px] text-emerald-300">
                <Sparkles className="w-3 h-3" /> Auto-Approved
              </span>
            )}
          </div>

          <h1 className="text-2xl md:text-3xl font-extrabold text-white leading-tight">{article.title}</h1>
          <p className="text-base text-slate-300 leading-relaxed">{article.summary}</p>

          <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400 pt-2 border-t border-slate-800">
            <span className="inline-flex items-center gap-1">
              <Clock className="w-3.5 h-3.5" />
              Опубликовано:{" "}
              {article.published_at ? new Date(article.published_at).toLocaleString("ru-RU") : "черновик"}
            </span>
            <span className="inline-flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
              Фактологичность: <strong className="text-slate-200">{Math.round(article.factuality_score * 100)}%</strong>
            </span>
            <span className="inline-flex items-center gap-1">
              <Eye className="w-3.5 h-3.5" />
              Просмотров: {article.views_count}
            </span>
            {article.llm_tokens_used > 0 && (
              <span className="font-mono text-[11px] text-slate-500">
                DeepSeek: {article.llm_tokens_used} tok (${article.llm_cost_usd.toFixed(5)})
              </span>
            )}
          </div>
        </header>

        {/* Code Proof Panel */}
        <CodeProofPanel article={article} />

        {/* Body */}
        <div className="space-y-4 text-sm md:text-[15px] text-slate-200 leading-relaxed">
          {paragraphs.map((p, idx) => {
            if (p.startsWith("### ")) {
              return (
                <h3 key={idx} className="text-lg font-bold text-white pt-2">
                  {p.replace(/^###\s+/, "")}
                </h3>
              );
            }
            if (p.startsWith("> ")) {
              return (
                <blockquote
                  key={idx}
                  className="border-l-2 border-amber-400/60 bg-amber-500/5 pl-4 py-2 text-xs text-amber-200/90 rounded-r-lg"
                >
                  {p.replace(/^>\s+/, "")}
                </blockquote>
              );
            }
            return (
              <p key={idx} className="whitespace-pre-line">
                {p}
              </p>
            );
          })}
        </div>

        {/* Fact-Check & Cross Sources */}
        <section className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-4 border-t border-slate-800">
          <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 space-y-2.5">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <Globe className="w-3.5 h-3.5 text-sky-400" /> Фактчекинг и источники
            </h4>
            <p className="text-xs text-slate-300 leading-relaxed">
              {article.fact_check_summary || "Сверено по исходному Telegram-каналу."}
            </p>
            <div className="space-y-1.5 pt-1">
              {(article.source_urls || []).map((url, idx) => (
                <a
                  key={`src-${idx}`}
                  href={url}
                  target="_blank"
                  rel="noreferrer"
                  onClick={() => api.trackReader(article.id, "source_click", 5).catch(() => {})}
                  className="flex items-center gap-1.5 text-xs text-sky-400 hover:text-sky-300 truncate"
                >
                  <ExternalLink className="w-3 h-3 shrink-0" />
                  <span className="truncate">{url}</span>
                </a>
              ))}
              {(article.fact_check_sources || []).map((s, idx) => (
                <a
                  key={`fc-${idx}`}
                  href={s.url}
                  target="_blank"
                  rel="noreferrer"
                  onClick={() => api.trackReader(article.id, "source_click", 5).catch(() => {})}
                  className="flex items-center gap-1.5 text-xs text-emerald-400 hover:text-emerald-300 truncate"
                >
                  <ExternalLink className="w-3 h-3 shrink-0" />
                  <span className="truncate">
                    {s.source ? `[${s.source}] ` : ""}
                    {s.title}
                  </span>
                </a>
              ))}
            </div>
          </div>

          <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 space-y-2.5">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> Критерии Auto-Approve
            </h4>
            <div className="flex flex-wrap gap-1.5">
              {(article.auto_approve_reasons || []).length > 0 ? (
                article.auto_approve_reasons.map((r, i) => (
                  <span
                    key={i}
                    className={`px-2 py-1 rounded-md text-[11px] font-mono border ${
                      r.includes("stale") || r.includes("rumor_detected") || r.includes("low_") || r.includes("failed")
                        ? "bg-rose-500/10 text-rose-300 border-rose-500/30"
                        : "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
                    }`}
                  >
                    {r}
                  </span>
                ))
              ) : (
                <span className="text-xs text-slate-500">Опубликовано вручную</span>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5 pt-2">
              {(article.tags || []).map((t) => (
                <span key={t} className="px-2 py-0.5 rounded bg-slate-800 text-[11px] text-slate-300">
                  #{t}
                </span>
              ))}
            </div>
          </div>
        </section>
      </article>
    </div>
  );
}
