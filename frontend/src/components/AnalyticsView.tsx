import { Activity, AlertTriangle, BarChart3, Database, ExternalLink, Layers, Server } from "lucide-react";
import { PublicConfig, SummaryStats } from "../api";

interface Props {
  stats: SummaryStats | null;
  publicConfig: PublicConfig | null;
}

const FUNNEL_ORDER = [
  { key: "ingested", label: "1. Raw Ingested (TG + Synthetic)" },
  { key: "deduplicated", label: "2. Deduplicated & Validated" },
  { key: "fact_checked", label: "3. Fact-Checked (Web + LLM)" },
  { key: "code_tested", label: "4. Code Executed in Sandbox" },
  { key: "published", label: "5. Published Articles" }
];

export function AnalyticsView({ stats, publicConfig }: Props) {
  const funnelMap = new Map((stats?.clickhouse.funnel || []).map((f) => [f.stage, Number(f.cnt)]));
  const maxFunnel = Math.max(1, ...FUNNEL_ORDER.map((s) => funnelMap.get(s.key) || 0));
  const zScore = stats?.clickhouse.z_score ?? 0;

  return (
    <div className="space-y-6">
      {/* Grafana CTA Banner */}
      <section className="rounded-3xl border border-sky-500/30 bg-gradient-to-br from-slate-900 via-slate-900 to-sky-950/40 p-6 md:p-8 flex flex-col lg:flex-row items-start lg:items-center justify-between gap-6">
        <div className="space-y-2 max-w-2xl">
          <div className="inline-flex items-center gap-2 rounded-full bg-sky-500/10 border border-sky-500/30 px-3 py-1 text-xs font-medium text-sky-300">
            <BarChart3 className="w-3.5 h-3.5" />
            End-to-End Big Data Stack: Redis Streams → Vector → ClickHouse + VictoriaMetrics → Grafana
          </div>
          <h2 className="text-2xl font-extrabold text-white">Интерактивные дашборды аналитики в Grafana</h2>
          <p className="text-sm text-slate-300">
            В Grafana уже настроены 2 предсобранных дашборда с переключением фильтра{" "}
            <code className="text-sky-300">All / Real Telegram Only / Synthetic Load Only</code>: временные ряды,
            Top-N каналов и тем, распределения и гистограммы, воронка конверсии, когортный анализ читателей и Z-score
            детектор аномалий.
          </p>
        </div>

        <a
          href={publicConfig?.grafana_url || "http://localhost:3001"}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-2 px-5 py-3 rounded-2xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold text-sm transition shadow-lg shadow-sky-500/20 shrink-0"
        >
          Открыть Grafana
          <ExternalLink className="w-4 h-4" />
        </a>
      </section>

      {/* Architecture Flow Cards */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-1.5">
          <div className="text-xs text-slate-400 flex items-center gap-1.5">
            <Activity className="w-4 h-4 text-emerald-400" /> 1. Генератор + TG-парсер
          </div>
          <div className="text-lg font-bold text-white uppercase">{stats?.generator.scenario || "normal"}</div>
          <div className="text-xs text-slate-400">
            {stats?.generator.enabled ? `${stats.generator.rate_per_min} соб/мин (база)` : "На паузе"} ·{" "}
            {stats?.channels_active ?? 0} ТГ-каналов
          </div>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-1.5">
          <div className="text-xs text-slate-400 flex items-center gap-1.5">
            <Layers className="w-4 h-4 text-sky-400" /> 2. Сборщик (Redis + Vector)
          </div>
          <div className="text-lg font-bold text-white">
            {(stats?.streams["stream:pipeline_events"]?.length ?? 0).toLocaleString()} в буфере
          </div>
          <div className="text-xs text-slate-400">
            DLQ: {stats?.streams["stream:dlq"]?.length ?? 0} · Consumer Groups + XACK
          </div>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-1.5">
          <div className="text-xs text-slate-400 flex items-center gap-1.5">
            <Database className="w-4 h-4 text-purple-400" /> 3. Хранилище (ClickHouse + PG)
          </div>
          <div className="text-lg font-bold text-white">
            {(stats?.clickhouse.pipeline_events_24h ?? 0).toLocaleString()} строк (24ч)
          </div>
          <div className="text-xs text-slate-400">
            Reader cohorts: {(stats?.clickhouse.reader_events_24h ?? 0).toLocaleString()} событий
          </div>
        </div>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-1.5">
          <div className="text-xs text-slate-400 flex items-center gap-1.5">
            <AlertTriangle className={`w-4 h-4 ${Math.abs(zScore) >= 2.2 ? "text-rose-400" : "text-amber-400"}`} /> 4.
            Аномалии (Z-Score)
          </div>
          <div
            className={`text-lg font-bold ${
              Math.abs(zScore) >= 2.5 ? "text-rose-400" : Math.abs(zScore) >= 1.8 ? "text-amber-300" : "text-emerald-400"
            }`}
          >
            z = {zScore.toFixed(2)}
          </div>
          <div className="text-xs text-slate-400">
            {Math.abs(zScore) >= 2.5 ? "Обнаружен всплеск нагрузки!" : "В пределах нормального baseline"}
          </div>
        </div>
      </section>

      {/* Funnel + Top Channels */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <Server className="w-4 h-4 text-emerald-400" /> Воронка конверсии пайплайна (ClickHouse, 24ч)
          </h3>
          <div className="space-y-3">
            {FUNNEL_ORDER.map((step) => {
              const cnt = funnelMap.get(step.key) || 0;
              const pct = Math.round((cnt / maxFunnel) * 100);
              return (
                <div key={step.key} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-300">{step.label}</span>
                    <span className="font-mono text-slate-200 font-semibold">
                      {cnt.toLocaleString()} ({pct}%)
                    </span>
                  </div>
                  <div className="h-2.5 rounded-full bg-slate-950 overflow-hidden border border-slate-800">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-sky-400 transition-all duration-500"
                      style={{ width: `${Math.max(2, pct)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
          <h3 className="text-sm font-bold text-white">Топ-N Telegram-каналов (ClickHouse, 24ч)</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">Канал</th>
                  <th className="py-2 px-2 text-right">Ingested</th>
                  <th className="py-2 px-2 text-right">Published</th>
                  <th className="py-2 pl-2 text-right">Avg Factuality</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {(stats?.clickhouse.top_channels || []).map((row) => (
                  <tr key={row.channel} className="hover:bg-slate-800/40">
                    <td className="py-2.5 pr-3 font-mono text-sky-300">@{row.channel}</td>
                    <td className="py-2.5 px-2 text-right font-mono text-slate-200">{row.ingested}</td>
                    <td className="py-2.5 px-2 text-right font-mono text-emerald-300">{row.published}</td>
                    <td className="py-2.5 pl-2 text-right font-mono text-amber-300">
                      {Math.round(Number(row.avg_factuality || 0) * 100)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
