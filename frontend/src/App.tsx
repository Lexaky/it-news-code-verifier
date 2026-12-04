import { useCallback, useEffect, useState } from "react";
import { BarChart3, Code2, ExternalLink, Newspaper, Shield } from "lucide-react";
import { Article, PublicConfig, SummaryStats, api } from "./api";
import { AdminView } from "./components/AdminView";
import { AnalyticsView } from "./components/AnalyticsView";
import { ArticleDetailView } from "./components/ArticleDetailView";
import { FeedView } from "./components/FeedView";

type Page = "feed" | "analytics" | "admin";

export default function App() {
  const [page, setPage] = useState<Page>("feed");
  const [selectedArticle, setSelectedArticle] = useState<Article | null>(null);
  const [stats, setStats] = useState<SummaryStats | null>(null);
  const [publicConfig, setPublicConfig] = useState<PublicConfig | null>(null);

  const refreshStats = useCallback(() => {
    api.getSummaryStats().then(setStats).catch(() => {});
    api.getPublicConfig().then(setPublicConfig).catch(() => {});
  }, []);

  useEffect(() => {
    refreshStats();
    const timer = setInterval(refreshStats, 20_000);
    return () => clearInterval(timer);
  }, [refreshStats]);

  const openArticle = async (art: Article) => {
    setSelectedArticle(art);
    window.scrollTo({ top: 0, behavior: "smooth" });
    try {
      const full = await api.getArticle(art.id);
      setSelectedArticle(full);
    } catch {
      // keep preview data
    }
  };

  return (
    <div className="min-h-screen flex flex-col">
      {/* Sticky Navbar */}
      <header className="sticky top-0 z-40 border-b border-slate-800/80 bg-slate-950/85 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <button
            onClick={() => {
              setSelectedArticle(null);
              setPage("feed");
            }}
            className="flex items-center gap-2.5 text-left group"
          >
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-emerald-400 to-sky-500 flex items-center justify-center shadow-lg shadow-emerald-500/20">
              <Code2 className="w-5 h-5 text-slate-950" />
            </div>
            <div>
              <div className="text-sm font-extrabold tracking-tight text-white group-hover:text-emerald-300 transition">
                CodeFact<span className="text-emerald-400">.News</span>
              </div>
              <div className="text-[10px] font-mono text-slate-400 hidden sm:block">
                LLM Code-Verified IT Aggregator
              </div>
            </div>
          </button>

          <nav className="flex items-center gap-1 sm:gap-2">
            {[
              { id: "feed", label: "Лента", icon: Newspaper },
              { id: "analytics", label: "Аналитика", icon: BarChart3 },
              { id: "admin", label: "Админка", icon: Shield }
            ].map((item) => {
              const Icon = item.icon;
              const active = page === item.id && !selectedArticle;
              return (
                <button
                  key={item.id}
                  onClick={() => {
                    setSelectedArticle(null);
                    setPage(item.id as Page);
                  }}
                  className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold transition ${
                    active
                      ? "bg-slate-800 text-emerald-300 border border-slate-700"
                      : "text-slate-300 hover:bg-slate-900 hover:text-white"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{item.label}</span>
                </button>
              );
            })}

            {publicConfig?.grafana_url && (
              <a
                href={publicConfig.grafana_url}
                target="_blank"
                rel="noreferrer"
                className="hidden md:inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-semibold bg-sky-500/10 text-sky-300 border border-sky-500/30 hover:bg-sky-500/20 transition"
              >
                Grafana
                <ExternalLink className="w-3 h-3" />
              </a>
            )}
          </nav>

          {/* Live status pill */}
          <div className="hidden lg:flex items-center gap-2 text-[11px] font-mono">
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border ${
                publicConfig?.deepseek_configured
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                  : "bg-amber-500/10 border-amber-500/30 text-amber-300"
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  publicConfig?.deepseek_configured ? "bg-emerald-400 animate-pulse" : "bg-amber-400"
                }`}
              />
              {publicConfig?.deepseek_configured ? "DeepSeek Live" : "Preview Mode"}
            </span>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 md:py-8">
        {selectedArticle ? (
          <ArticleDetailView article={selectedArticle} onBack={() => setSelectedArticle(null)} />
        ) : page === "feed" ? (
          <FeedView stats={stats} onSelectArticle={openArticle} />
        ) : page === "analytics" ? (
          <AnalyticsView stats={stats} publicConfig={publicConfig} />
        ) : (
          <AdminView onDataChanged={refreshStats} />
        )}
      </main>

      <footer className="border-t border-slate-900 py-5 text-center text-xs text-slate-500">
        CodeFact News · FastAPI + DeepSeek Agents + Isolated Python Sandbox · Redis Streams + Vector + ClickHouse +
        PostgreSQL + VictoriaMetrics + Grafana
      </footer>
    </div>
  );
}
