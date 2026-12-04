import { useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Clock,
  Code2,
  Eye,
  FileText,
  Filter,
  Radio,
  Search,
  Sparkles,
  XCircle
} from "lucide-react";
import { Article, SummaryStats, api } from "../api";
import { VerdictBadge } from "./VerdictBadge";

interface Props {
  stats: SummaryStats | null;
  onSelectArticle: (article: Article) => void;
}

function formatRelTime(iso: string | null): string {
  if (!iso) return "недавно";
  const diffMin = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 60000));
  if (diffMin < 60) return `${diffMin} мин назад`;
  const h = Math.floor(diffMin / 60);
  if (h < 24) return `${h} ч назад`;
  return `${Math.floor(h / 24)} дн назад`;
}

export function FeedView({ stats, onSelectArticle }: Props) {
  const [articles, setArticles] = useState<Article[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [verdict, setVerdict] = useState("ALL");
  const [channel, setChannel] = useState("");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [query, setQuery] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    const params: Record<string, string> = { limit: "40", source_filter: sourceFilter };
    if (verdict !== "ALL") params.verdict = verdict;
    if (channel) params.channel = channel;
    if (query.trim()) params.q = query.trim();

    api
      .getArticles(params)
      .then((res) => {
        if (!active) return;
        setArticles(res.items);
        setTotal(res.total);
      })
      .catch(() => {})
      .finally(() => active && setLoading(false));

    return () => {
      active = false;
    };
  }, [verdict, channel, sourceFilter, query]);

  return (
    <div className="space-y-6">
      {/* Hero Banner */}
      <section className="rounded-3xl border border-slate-800/90 bg-gradient-to-br from-slate-900/90 via-slate-900/70 to-emerald-950/30 p-6 md:p-8 shadow-2xl">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6">
          <div className="max-w-2xl space-y-3">
            <div className="inline-flex items-center gap-2 rounded-full bg-emerald-500/10 border border-emerald-500/30 px-3 py-1 text-xs font-medium text-emerald-300">
              <Sparkles className="w-3.5 h-3.5" />
              LLM-агенты DeepSeek + изолированное исполнение кода + Big Data пайплайн
            </div>
            <h1 className="text-2xl md:text-4xl font-extrabold tracking-tight text-white">
              IT-новости, проверенные <span className="text-emerald-400">реальным кодом</span>
            </h1>
            <p className="text-sm md:text-base text-slate-300 leading-relaxed">
              Агрегатор собирает новости из популярных Telegram-каналов, сверяет факты в интернете и между каналами,
              генерирует тестовый код и запускает его в изолированной песочнице. Подтверждённые факты получают бейдж{" "}
              <span className="text-emerald-300 font-semibold">VERIFIED</span>, ложные технические утверждения —{" "}
              <span className="text-rose-300 font-semibold">REFUTED</span>.
            </p>
          </div>

          {/* KPI Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-2 gap-3 min-w-[260px]">
            <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-3.5">
              <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> Верифицировано
              </div>
              <div className="text-2xl font-bold text-emerald-300 mt-1">{stats?.articles.verified ?? 0}</div>
            </div>
            <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-3.5">
              <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <XCircle className="w-3.5 h-3.5 text-rose-400" /> Опровергнуто
              </div>
              <div className="text-2xl font-bold text-rose-300 mt-1">{stats?.articles.refuted ?? 0}</div>
            </div>
            <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-3.5">
              <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <Radio className="w-3.5 h-3.5 text-sky-400" /> ТГ-каналов
              </div>
              <div className="text-2xl font-bold text-sky-300 mt-1">{stats?.channels_active ?? 0}</div>
            </div>
            <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-3.5">
              <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <Activity className="w-3.5 h-3.5 text-amber-400" /> Событий (24ч)
              </div>
              <div className="text-2xl font-bold text-amber-300 mt-1">
                {(stats?.clickhouse.pipeline_events_24h ?? 0).toLocaleString()}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Filter Bar */}
      <section className="flex flex-col md:flex-row gap-3 items-stretch md:items-center justify-between bg-slate-900/60 border border-slate-800/80 rounded-2xl p-3">
        <div className="flex flex-wrap gap-1.5">
          {[
            { id: "ALL", label: "Все статьи", icon: Filter },
            { id: "VERIFIED", label: "Верифицировано", icon: CheckCircle2 },
            { id: "REFUTED", label: "Опровергнуто", icon: XCircle },
            { id: "NEWS_ONLY", label: "Новости", icon: FileText }
          ].map((tab) => {
            const Icon = tab.icon;
            const active = verdict === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setVerdict(tab.id)}
                className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold transition ${
                  active
                    ? "bg-emerald-500 text-slate-950 shadow-lg shadow-emerald-500/20"
                    : "bg-slate-950/60 text-slate-300 hover:bg-slate-800 border border-slate-800"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={channel}
            onChange={(e) => setChannel(e.target.value)}
            className="bg-slate-950 border border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
          >
            <option value="">Все ТГ-каналы</option>
            {(stats?.channels || []).map((ch) => (
              <option key={ch.id} value={ch.username}>
                @{ch.username}
              </option>
            ))}
          </select>

          <select
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            className="bg-slate-950 border border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
          >
            <option value="all">Все источники</option>
            <option value="real">Только реальный Telegram</option>
            <option value="synthetic">Демо-эталоны</option>
          </select>

          <div className="relative flex-1 md:w-56">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Поиск по новостям..."
              className="w-full bg-slate-950 border border-slate-800 rounded-xl pl-8 pr-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
            />
          </div>
        </div>
      </section>

      {/* Articles Grid */}
      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-64 rounded-2xl bg-slate-900/60 border border-slate-800 animate-pulse" />
          ))}
        </div>
      ) : articles.length === 0 ? (
        <div className="text-center py-16 rounded-2xl border border-slate-800 bg-slate-900/40">
          <p className="text-slate-300 font-medium">По выбранным фильтрам статей пока нет.</p>
          <p className="text-xs text-slate-500 mt-1">
            Попробуйте сбросить фильтры или запустить парсинг Telegram-каналов в Админ-панели.
          </p>
        </div>
      ) : (
        <>
          <div className="text-xs text-slate-400">
            Найдено опубликованных статей: <span className="text-slate-200 font-semibold">{total}</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {articles.map((art) => (
              <article
                key={art.id}
                onClick={() => onSelectArticle(art)}
                className="group cursor-pointer flex flex-col justify-between rounded-2xl border border-slate-800/90 bg-slate-900/65 hover:bg-slate-900 hover:border-emerald-500/40 p-5 transition-all duration-200 hover:-translate-y-0.5 shadow-lg"
              >
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <VerdictBadge verdict={art.verdict} />
                    <span className="text-[11px] font-mono text-slate-400">@{art.source_channel}</span>
                  </div>

                  <h2 className="text-base font-bold text-slate-100 group-hover:text-emerald-300 transition leading-snug line-clamp-3">
                    {art.title}
                  </h2>

                  <p className="text-xs text-slate-400 leading-relaxed line-clamp-3">{art.summary}</p>

                  {art.is_code_verifiable && (
                    <div className="flex items-center gap-2 rounded-xl bg-slate-950/90 border border-slate-800 px-3 py-2 text-[11px] font-mono">
                      <Code2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                      <span className="text-slate-300 truncate">
                        Python sandbox · exit={art.code_exit_code ?? "—"} · {art.code_exec_ms ?? 0}ms
                      </span>
                    </div>
                  )}
                </div>

                <div className="pt-4 mt-4 border-t border-slate-800/70 space-y-2.5">
                  <div className="flex flex-wrap gap-1.5">
                    {(art.tags || []).slice(0, 4).map((tag) => (
                      <span
                        key={tag}
                        className="px-2 py-0.5 rounded-md bg-slate-800/80 text-[10px] font-medium text-slate-300"
                      >
                        #{tag}
                      </span>
                    ))}
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3 h-3" />
                      {formatRelTime(art.published_at || art.created_at)}
                    </span>
                    <div className="flex items-center gap-3">
                      <span
                        title="Оценка фактологичности"
                        className={`font-semibold ${
                          art.factuality_score >= 0.8
                            ? "text-emerald-400"
                            : art.factuality_score >= 0.65
                            ? "text-amber-300"
                            : "text-rose-400"
                        }`}
                      >
                        Факт: {Math.round(art.factuality_score * 100)}%
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Eye className="w-3 h-3" />
                        {art.views_count}
                      </span>
                    </div>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
