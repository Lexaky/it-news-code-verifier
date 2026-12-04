import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Activity,
  Bot,
  Check,
  Edit3,
  KeyRound,
  LogOut,
  Play,
  Plus,
  Radio,
  RefreshCw,
  Save,
  Settings,
  Shield,
  Sliders,
  Trash2,
  X,
  Zap
} from "lucide-react";
import {
  AdminSettings,
  Article,
  PipelineStatus,
  TelegramChannel,
  api,
  getToken,
  setToken
} from "../api";
import { StatusBadge, VerdictBadge } from "./VerdictBadge";

interface Props {
  onDataChanged: () => void;
}

export function AdminView({ onDataChanged }: Props) {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState("");

  const [tab, setTab] = useState<"articles" | "channels" | "settings" | "generator">("articles");
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Articles state
  const [articles, setArticles] = useState<Article[]>([]);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [editing, setEditing] = useState<Article | null>(null);
  const [sandboxRunning, setSandboxRunning] = useState(false);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newArt, setNewArt] = useState({
    title: "",
    raw_text: "",
    source_channel: "manual_editor",
    topic: "python",
    run_agent_pipeline: true
  });

  // Channels state
  const [channels, setChannels] = useState<TelegramChannel[]>([]);
  const [newCh, setNewCh] = useState({ username: "", title: "", category: "programming", trust_weight: 0.8 });

  // Settings & Pipeline state
  const [settings, setSettings] = useState<AdminSettings | null>(null);
  const [dsKeyInput, setDsKeyInput] = useState("");
  const [pipeline, setPipeline] = useState<PipelineStatus | null>(null);

  const flash = (type: "ok" | "err", text: string) => {
    setNotice({ type, text });
    setTimeout(() => setNotice(null), 4500);
  };

  const loadAll = useCallback(async () => {
    try {
      await api.adminMe();
      setAuthed(true);
      const [arts, chs, sets, pipe] = await Promise.all([
        api.adminGetArticles(statusFilter === "ALL" ? { limit: "100" } : { status: statusFilter, limit: "100" }),
        api.adminGetChannels(),
        api.adminGetSettings(),
        api.adminPipelineStatus()
      ]);
      setArticles(arts.items);
      setChannels(chs);
      setSettings(sets);
      setPipeline(pipe);
    } catch {
      setAuthed(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    if (getToken()) {
      loadAll();
    }
  }, [loadAll]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setAuthError("");
    try {
      const res = await api.adminLogin(username, password);
      setToken(res.access_token);
      setAuthed(true);
      setPassword("");
      await loadAll();
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Ошибка авторизации");
    }
  };

  const handleLogout = () => {
    setToken(null);
    setAuthed(false);
  };

  if (!authed) {
    return (
      <div className="max-w-md mx-auto mt-10 rounded-3xl border border-slate-800 bg-slate-900/80 p-8 shadow-2xl space-y-6">
        <div className="text-center space-y-2">
          <div className="w-12 h-12 rounded-2xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center mx-auto">
            <Shield className="w-6 h-6 text-emerald-400" />
          </div>
          <h2 className="text-xl font-bold text-white">Вход в Админ-панель</h2>
          <p className="text-xs text-slate-400">
            Управление Telegram-каналами, редактирование новостей, авто-апрув, DeepSeek API и генератор данных
          </p>
        </div>

        <form onSubmit={handleLogin} className="space-y-4">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Логин</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3.5 py-2.5 text-sm text-white focus:outline-none focus:border-emerald-500"
              required
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Пароль</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3.5 py-2.5 text-sm text-white focus:outline-none focus:border-emerald-500"
              required
            />
          </div>
          {authError && <p className="text-xs text-rose-400">{authError}</p>}
          <button
            type="submit"
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-sm transition"
          >
            Войти
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header & Tabs */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/75 p-4">
        <div className="flex flex-wrap gap-1.5">
          {[
            { id: "articles", label: `Новости и редактор (${articles.length})`, icon: Edit3 },
            { id: "channels", label: `Telegram-каналы (${channels.length})`, icon: Radio },
            { id: "settings", label: "Авто-апрув и DeepSeek", icon: Settings },
            { id: "generator", label: "Генератор и Пайплайн", icon: Activity }
          ].map((t) => {
            const Icon = t.icon;
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id as typeof tab)}
                className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold transition ${
                  active
                    ? "bg-emerald-500 text-slate-950"
                    : "bg-slate-950 text-slate-300 hover:bg-slate-800 border border-slate-800"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 transition"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Обновить
          </button>
          <button
            onClick={handleLogout}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 transition"
          >
            <LogOut className="w-3.5 h-3.5" /> Выйти
          </button>
        </div>
      </div>

      {notice && (
        <div
          className={`rounded-xl px-4 py-3 text-xs font-medium border ${
            notice.type === "ok"
              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
              : "bg-rose-500/15 border-rose-500/40 text-rose-200"
          }`}
        >
          {notice.text}
        </div>
      )}

      {/* DeepSeek Key Warning Banner if not configured */}
      {settings && !settings.deepseek.has_api_key && (
        <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs text-amber-200">
            <strong>DeepSeek API ключ пока не задан.</strong> Система работает в резервном режиме предпросмотра (без
            траты токенов). Добавьте ключ во вкладке «Авто-апрув и DeepSeek», чтобы включить полную LLM-верификацию и
            генерацию кода.
          </div>
          <button
            onClick={() => setTab("settings")}
            className="px-3 py-1.5 rounded-lg bg-amber-400 text-slate-950 font-semibold text-xs hover:bg-amber-300"
          >
            Ввести API-ключ
          </button>
        </div>
      )}

      {/* ==================== TAB 1: ARTICLES ==================== */}
      {tab === "articles" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex gap-1.5">
              {["ALL", "PENDING_REVIEW", "PUBLISHED", "REJECTED"].map((st) => (
                <button
                  key={st}
                  onClick={() => setStatusFilter(st)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition ${
                    statusFilter === st
                      ? "bg-slate-200 text-slate-950 border-slate-200"
                      : "bg-slate-900 text-slate-300 border-slate-800 hover:bg-slate-800"
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>
            <button
              onClick={() => setShowCreateModal(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs transition"
            >
              <Plus className="w-4 h-4" /> Создать / Проверить новость вручную
            </button>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="p-3">Статья</th>
                  <th className="p-3">Канал</th>
                  <th className="p-3">Вердикт</th>
                  <th className="p-3">Статус</th>
                  <th className="p-3 text-right">Факт / Код</th>
                  <th className="p-3 text-right">Действия</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {articles.map((art) => (
                  <tr key={art.id} className="hover:bg-slate-800/35">
                    <td className="p-3 max-w-md">
                      <div className="font-semibold text-slate-100 line-clamp-2">{art.title}</div>
                      <div className="text-[11px] text-slate-500 mt-0.5 line-clamp-1">{art.summary}</div>
                    </td>
                    <td className="p-3 font-mono text-sky-300">@{art.source_channel}</td>
                    <td className="p-3">
                      <VerdictBadge verdict={art.verdict} />
                    </td>
                    <td className="p-3">
                      <StatusBadge status={art.status} />
                    </td>
                    <td className="p-3 text-right font-mono">
                      <div>{Math.round(art.factuality_score * 100)}%</div>
                      <div className="text-[10px] text-slate-500">
                        {art.is_code_verifiable ? `exit=${art.code_exit_code ?? "?"}` : "no code"}
                      </div>
                    </td>
                    <td className="p-3">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          title="Редактировать"
                          onClick={() => setEditing({ ...art })}
                          className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200"
                        >
                          <Edit3 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          title="Перепроверить ИИ-агентом"
                          onClick={async () => {
                            await api.adminReverifyArticle(art.id);
                            flash("ok", `Статья #${art.id} отправлена на перепроверку агенту DeepSeek`);
                          }}
                          className="p-1.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/30 text-sky-300"
                        >
                          <Bot className="w-3.5 h-3.5" />
                        </button>
                        {art.status !== "PUBLISHED" && (
                          <button
                            title="Одобрить и опубликовать"
                            onClick={async () => {
                              await api.adminApproveArticle(art.id);
                              flash("ok", `Статья #${art.id} опубликована`);
                              await loadAll();
                              onDataChanged();
                            }}
                            className="p-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/30 text-emerald-300"
                          >
                            <Check className="w-3.5 h-3.5" />
                          </button>
                        )}
                        {art.status !== "REJECTED" && (
                          <button
                            title="Отклонить"
                            onClick={async () => {
                              await api.adminRejectArticle(art.id);
                              flash("ok", `Статья #${art.id} отклонена`);
                              await loadAll();
                              onDataChanged();
                            }}
                            className="p-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/30 text-amber-300"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        )}
                        <button
                          title="Удалить"
                          onClick={async () => {
                            if (!confirm(`Удалить статью #${art.id}?`)) return;
                            await api.adminDeleteArticle(art.id);
                            flash("ok", `Статья #${art.id} удалена`);
                            await loadAll();
                            onDataChanged();
                          }}
                          className="p-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/30 text-rose-300"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ==================== TAB 2: TELEGRAM CHANNELS ==================== */}
      {tab === "channels" && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-bold text-white">Добавить публичный Telegram-канал</h3>
                <p className="text-xs text-slate-400">
                  Укажите `@username` или ссылку `https://t.me/channel` — парсинг идёт через `t.me/s/` без ключей Telegram.
                </p>
              </div>
              <button
                onClick={async () => {
                  await api.adminScrapeNow();
                  flash("ok", "Запущен внеплановый парсинг всех активных ТГ-каналов и агентная проверка!");
                }}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold text-xs transition"
              >
                <RefreshCw className="w-3.5 h-3.5" /> Спарсить и проверить сейчас
              </button>
            </div>

            <form
              onSubmit={async (e) => {
                e.preventDefault();
                try {
                  await api.adminAddChannel({
                    username: newCh.username,
                    title: newCh.title || undefined,
                    category: newCh.category,
                    language: "ru",
                    trust_weight: newCh.trust_weight
                  });
                  setNewCh({ username: "", title: "", category: "programming", trust_weight: 0.8 });
                  flash("ok", "Telegram-канал добавлен!");
                  await loadAll();
                  onDataChanged();
                } catch (err) {
                  flash("err", err instanceof Error ? err.message : "Ошибка добавления канала");
                }
              }}
              className="grid grid-cols-1 md:grid-cols-5 gap-3"
            >
              <input
                type="text"
                required
                placeholder="@channel или t.me/channel"
                value={newCh.username}
                onChange={(e) => setNewCh({ ...newCh, username: e.target.value })}
                className="rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-white"
              />
              <input
                type="text"
                placeholder="Название (необязательно)"
                value={newCh.title}
                onChange={(e) => setNewCh({ ...newCh, title: e.target.value })}
                className="rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-white"
              />
              <select
                value={newCh.category}
                onChange={(e) => setNewCh({ ...newCh, category: e.target.value })}
                className="rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-white"
              >
                <option value="programming">programming</option>
                <option value="python">python</option>
                <option value="ai-ml">ai-ml</option>
                <option value="security">security</option>
                <option value="devops">devops</option>
                <option value="engineering">engineering</option>
              </select>
              <input
                type="number"
                step="0.05"
                min="0.1"
                max="1.0"
                value={newCh.trust_weight}
                onChange={(e) => setNewCh({ ...newCh, trust_weight: Number(e.target.value) })}
                className="rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-white"
                title="Вес доверия канала (0.1–1.0)"
              />
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs py-2"
              >
                <Plus className="w-4 h-4" /> Добавить
              </button>
            </form>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="p-3">Канал</th>
                  <th className="p-3">Категория</th>
                  <th className="p-3">Доверие</th>
                  <th className="p-3">Постов</th>
                  <th className="p-3">Последний парсинг</th>
                  <th className="p-3 text-right">Управление</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {channels.map((ch) => (
                  <tr key={ch.id} className="hover:bg-slate-800/35">
                    <td className="p-3">
                      <div className="font-mono text-sky-300 font-semibold">@{ch.username}</div>
                      <div className="text-[11px] text-slate-400">{ch.title}</div>
                    </td>
                    <td className="p-3 text-slate-300">{ch.category}</td>
                    <td className="p-3 font-mono text-emerald-300">{Math.round(ch.trust_weight * 100)}%</td>
                    <td className="p-3 font-mono text-slate-200">{ch.posts_count}</td>
                    <td className="p-3 text-slate-400">
                      {ch.last_scraped_at ? new Date(ch.last_scraped_at).toLocaleString("ru-RU") : "ещё не парсился"}
                    </td>
                    <td className="p-3 text-right">
                      <div className="inline-flex items-center gap-2">
                        <button
                          onClick={async () => {
                            await api.adminScrapeNow(ch.username);
                            flash("ok", `Запущен парсинг @${ch.username}`);
                          }}
                          className="px-2.5 py-1 rounded-lg bg-sky-500/15 text-sky-300 hover:bg-sky-500/25"
                        >
                          Спарсить
                        </button>
                        <button
                          onClick={async () => {
                            await api.adminUpdateChannel(ch.id, { enabled: !ch.enabled });
                            await loadAll();
                          }}
                          className={`px-2.5 py-1 rounded-lg font-medium ${
                            ch.enabled
                              ? "bg-emerald-500/15 text-emerald-300"
                              : "bg-slate-800 text-slate-400"
                          }`}
                        >
                          {ch.enabled ? "Включён" : "Выключен"}
                        </button>
                        <button
                          onClick={async () => {
                            if (!confirm(`Удалить канал @${ch.username}?`)) return;
                            await api.adminDeleteChannel(ch.id);
                            await loadAll();
                          }}
                          className="p-1.5 rounded-lg bg-rose-500/15 text-rose-300 hover:bg-rose-500/25"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ==================== TAB 3: SETTINGS & DEEPSEEK ==================== */}
      {tab === "settings" && settings && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* DeepSeek Config & Budget Guard */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-emerald-400" /> DeepSeek API и контроль бюджета (\$9)
            </h3>

            <div className="rounded-xl bg-slate-950 border border-slate-800 p-4 space-y-2">
              <div className="flex justify-between text-xs">
                <span className="text-slate-400">Статус ключа:</span>
                <span className={settings.deepseek.has_api_key ? "text-emerald-400 font-semibold" : "text-amber-300"}>
                  {settings.deepseek.has_api_key
                    ? `Подключён (${settings.deepseek.api_key_masked})`
                    : "Не задан (режим предпросмотра)"}
                </span>
              </div>
              <div className="flex justify-between text-xs">
                <span className="text-slate-400">Расход за 24ч / Всего:</span>
                <span className="font-mono text-slate-200">
                  ${settings.deepseek.spend.daily_cost_usd.toFixed(4)} / $
                  {settings.deepseek.spend.total_cost_usd.toFixed(4)}
                </span>
              </div>
              <div className="flex justify-between text-xs">
                <span className="text-slate-400">Токенов / Прогонов LLM:</span>
                <span className="font-mono text-slate-300">
                  {settings.deepseek.spend.total_tokens.toLocaleString()} tok · {settings.deepseek.spend.total_llm_runs}{" "}
                  вызовов
                </span>
              </div>
              <div className="h-2 rounded-full bg-slate-900 overflow-hidden mt-2">
                <div
                  className="h-full bg-emerald-500"
                  style={{
                    width: `${Math.min(
                      100,
                      (settings.deepseek.spend.total_cost_usd / Math.max(0.01, settings.deepseek.total_budget_usd)) * 100
                    )}%`
                  }}
                />
              </div>
            </div>

            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">Новый DeepSeek API Key (sk-...)</label>
                <input
                  type="password"
                  value={dsKeyInput}
                  onChange={(e) => setDsKeyInput(e.target.value)}
                  placeholder="Вставьте sk-... чтобы сохранить в защищённые настройки БД"
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white font-mono"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 mb-1">Лимит в сутки ($)</label>
                  <input
                    type="number"
                    step="0.1"
                    value={settings.deepseek.daily_budget_usd}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        deepseek: { ...settings.deepseek, daily_budget_usd: Number(e.target.value) }
                      })
                    }
                    className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">Общий лимит ($)</label>
                  <input
                    type="number"
                    step="0.5"
                    value={settings.deepseek.total_budget_usd}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        deepseek: { ...settings.deepseek, total_budget_usd: Number(e.target.value) }
                      })
                    }
                    className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                  />
                </div>
              </div>
              <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.deepseek.mock_mode}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      deepseek: { ...settings.deepseek, mock_mode: e.target.checked }
                    })
                  }
                />
                Включить Mock-режим (принудительно не тратить DeepSeek баланс)
              </label>

              <button
                onClick={async () => {
                  await api.adminUpdateDeepSeek({
                    api_key: dsKeyInput || undefined,
                    daily_budget_usd: settings.deepseek.daily_budget_usd,
                    total_budget_usd: settings.deepseek.total_budget_usd,
                    mock_mode: settings.deepseek.mock_mode
                  });
                  setDsKeyInput("");
                  flash("ok", "Настройки DeepSeek API и лимиты бюджета сохранены!");
                  await loadAll();
                  onDataChanged();
                }}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold"
              >
                <Save className="w-4 h-4" /> Сохранить DeepSeek
              </button>
            </div>
          </div>

          {/* Auto-Approve Criteria */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Sliders className="w-4 h-4 text-sky-400" /> Критерии автоматического Approve новостей
            </h3>

            <div className="space-y-3 text-xs">
              <label className="flex items-center justify-between p-2.5 rounded-xl bg-slate-950 border border-slate-800">
                <span>Включить автоматическую публикацию (Auto-Approve)</span>
                <input
                  type="checkbox"
                  checked={settings.policy.enabled}
                  onChange={(e) =>
                    setSettings({ ...settings, policy: { ...settings.policy, enabled: e.target.checked } })
                  }
                />
              </label>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-slate-400 mb-1">Макс. возраст (часы)</label>
                  <input
                    type="number"
                    value={settings.policy.max_freshness_hours}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        policy: { ...settings.policy, max_freshness_hours: Number(e.target.value) }
                      })
                    }
                    className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">Мин. факт (0–1)</label>
                  <input
                    type="number"
                    step="0.05"
                    min="0"
                    max="1"
                    value={settings.policy.min_factuality_score}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        policy: { ...settings.policy, min_factuality_score: Number(e.target.value) }
                      })
                    }
                    className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">Статей за цикл</label>
                  <input
                    type="number"
                    min="1"
                    max="20"
                    value={settings.policy.max_real_articles_per_cycle}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        policy: { ...settings.policy, max_real_articles_per_cycle: Number(e.target.value) }
                      })
                    }
                    className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                  />
                </div>
              </div>

              {[
                { key: "reject_rumors", label: "Отправлять слухи (is_rumor=true) на ручную проверку" },
                { key: "enable_web_fact_check", label: "Проверять факты через веб-поиск (Google News, HN, Habr, Wiki)" },
                { key: "require_code_execution_if_verifiable", label: "Требовать успешный запуск кода, если тезис проверяемый" },
                { key: "auto_publish_verified", label: "Авто-публикация VERIFIED (код подтвердил новость)" },
                { key: "auto_publish_refuted", label: "Авто-публикация REFUTED (код опроверг новость)" },
                { key: "auto_publish_news_only", label: "Авто-публикация NEWS_ONLY (переработанная новость без кода)" }
              ].map((item) => (
                <label key={item.key} className="flex items-center gap-2.5 text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(settings.policy[item.key as keyof AdminSettings["policy"]])}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        policy: { ...settings.policy, [item.key]: e.target.checked }
                      })
                    }
                  />
                  {item.label}
                </label>
              ))}

              <div className="rounded-xl bg-slate-950 border border-slate-800 p-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-slate-300 font-medium">Отсечка «только новые посты» (watermark)</div>
                  <div className="text-[11px] text-slate-400 font-mono">
                    С {settings.ingest_since ? new Date(settings.ingest_since).toLocaleString("ru-RU") : "текущего момента"}
                  </div>
                </div>
                <button
                  onClick={async () => {
                    const res = await api.adminResetCutoff();
                    flash("ok", `Отсечка обновлена на сейчас (пропущено старых в очереди: ${res.skipped_backlog})`);
                    await loadAll();
                  }}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold"
                >
                  Отсечь старые на сейчас
                </button>
              </div>

              <button
                onClick={async () => {
                  await api.adminUpdatePolicy(settings.policy);
                  flash("ok", "Политика авто-апрува обновлена!");
                }}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold"
              >
                <Save className="w-4 h-4" /> Сохранить правила
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ==================== TAB 4: DATA GENERATOR & PIPELINE ==================== */}
      {tab === "generator" && pipeline && (
        <div className="space-y-6">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-bold text-white flex items-center gap-2">
                  <Zap className="w-4 h-4 text-amber-400" /> Управление синтетическим генератором данных (для Grafana)
                </h3>
                <p className="text-xs text-slate-400">
                  Генерирует поток событий (Redis Streams → Vector → ClickHouse) с реалистичными паттернами без траты
                  баланса DeepSeek.
                </p>
              </div>
              <span className="px-3 py-1 rounded-full text-xs font-mono uppercase bg-slate-800 text-emerald-300">
                Сценарий: {pipeline.generator.scenario} ({pipeline.generator.enabled ? "ACTIVE" : "PAUSED"})
              </span>
            </div>

            <div className="flex flex-wrap gap-2">
              {[
                { scen: "normal", label: "Normal (штатный режим)", cls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40" },
                { scen: "peak", label: "Peak Load (пик x3.5)", cls: "bg-amber-500/15 text-amber-300 border-amber-500/40" },
                { scen: "anomaly", label: "Anomaly (всплеск + ошибки/слухи)", cls: "bg-rose-500/15 text-rose-300 border-rose-500/40" }
              ].map((b) => (
                <button
                  key={b.scen}
                  onClick={async () => {
                    await api.adminControlGenerator({ scenario: b.scen, enabled: true });
                    flash("ok", `Генератор переключён в сценарий: ${b.scen.toUpperCase()}`);
                    await loadAll();
                    onDataChanged();
                  }}
                  className={`px-3.5 py-2 rounded-xl text-xs font-semibold border transition hover:brightness-125 ${b.cls}`}
                >
                  {b.label}
                </button>
              ))}

              <button
                onClick={async () => {
                  await api.adminControlGenerator({ trigger_burst_seconds: 120, enabled: true });
                  flash("ok", "Запущен 2-минутный всплеск аномалий! Откройте дашборд 02 в Grafana.");
                  await loadAll();
                }}
                className="px-3.5 py-2 rounded-xl text-xs font-bold bg-rose-500 hover:bg-rose-400 text-slate-950"
              >
                ⚡ Всплеск аномалий (2 мин)
              </button>

              <button
                onClick={async () => {
                  await api.adminControlGenerator({ enabled: !pipeline.generator.enabled });
                  await loadAll();
                }}
                className="px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200"
              >
                {pipeline.generator.enabled ? "Поставить на паузу" : "Возобновить генератор"}
              </button>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-5 gap-3 pt-2">
              {Object.entries(pipeline.clickhouse_rows).map(([tbl, cnt]) => (
                <div key={tbl} className="rounded-xl bg-slate-950 border border-slate-800 p-3">
                  <div className="text-[11px] font-mono text-slate-400">CH.{tbl}</div>
                  <div className="text-lg font-bold text-white mt-0.5">{cnt.toLocaleString()}</div>
                </div>
              ))}
              <div className="rounded-xl bg-slate-950 border border-slate-800 p-3">
                <div className="text-[11px] font-mono text-slate-400">PG.raw_posts</div>
                <div className="text-lg font-bold text-sky-300 mt-0.5">
                  {pipeline.raw_posts.total} ({pipeline.raw_posts.unprocessed} queue)
                </div>
              </div>
              <div className="rounded-xl bg-slate-950 border border-slate-800 p-3">
                <div className="text-[11px] font-mono text-slate-400">Redis DLQ</div>
                <div className="text-lg font-bold text-amber-300 mt-0.5">
                  {pipeline.streams["stream:dlq"]?.length ?? 0}
                </div>
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-3 overflow-x-auto">
            <h3 className="text-sm font-bold text-white">Последние прогоны агентов верификации</h3>
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">ID / Статья</th>
                  <th className="py-2 px-2">Триггер</th>
                  <th className="py-2 px-2">Вердикт</th>
                  <th className="py-2 px-2">Код</th>
                  <th className="py-2 px-2">Токены / $</th>
                  <th className="py-2 pl-2 text-right">Время</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {pipeline.recent_runs.map((r) => (
                  <tr key={r.id}>
                    <td className="py-2 pr-3 text-slate-200">
                      #{r.id} (art #{r.article_id ?? "—"})
                    </td>
                    <td className="py-2 px-2 text-slate-400">
                      {r.trigger} {r.used_mock ? "(preview)" : "(DeepSeek)"}
                    </td>
                    <td className="py-2 px-2 text-emerald-300">{r.verdict || "—"}</td>
                    <td className="py-2 px-2 text-slate-300">
                      {r.code_executed ? `exit=${r.code_exit_code} (${r.code_exec_ms}ms)` : "—"}
                    </td>
                    <td className="py-2 px-2 text-amber-300">
                      {r.tokens} / ${r.cost_usd.toFixed(5)}
                    </td>
                    <td className="py-2 pl-2 text-right text-slate-400">{r.duration_ms}ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ==================== MODAL: ARTICLE EDITOR ==================== */}
      {editing && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-4xl max-h-[92vh] overflow-y-auto rounded-3xl border border-slate-700 bg-slate-900 p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-base font-bold text-white">Редактор статьи #{editing.id}</h3>
              <button onClick={() => setEditing(null)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div className="md:col-span-2">
                <label className="block text-slate-400 mb-1">Заголовок</label>
                <input
                  value={editing.title}
                  onChange={(e) => setEditing({ ...editing, title: e.target.value })}
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                />
              </div>
              <div className="md:col-span-2">
                <label className="block text-slate-400 mb-1">Краткое резюме</label>
                <textarea
                  rows={2}
                  value={editing.summary}
                  onChange={(e) => setEditing({ ...editing, summary: e.target.value })}
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                />
              </div>
              <div className="md:col-span-2">
                <label className="block text-slate-400 mb-1">Текст статьи (Markdown)</label>
                <textarea
                  rows={6}
                  value={editing.body_markdown}
                  onChange={(e) => setEditing({ ...editing, body_markdown: e.target.value })}
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Вердикт</label>
                <select
                  value={editing.verdict}
                  onChange={(e) => setEditing({ ...editing, verdict: e.target.value })}
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                >
                  <option value="VERIFIED">VERIFIED (Подтверждено кодом)</option>
                  <option value="REFUTED">REFUTED (Опровергнуто кодом)</option>
                  <option value="NEWS_ONLY">NEWS_ONLY (Новость)</option>
                  <option value="INCONCLUSIVE">INCONCLUSIVE</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Статус публикации</label>
                <select
                  value={editing.status}
                  onChange={(e) => setEditing({ ...editing, status: e.target.value })}
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                >
                  <option value="PUBLISHED">PUBLISHED</option>
                  <option value="PENDING_REVIEW">PENDING_REVIEW</option>
                  <option value="REJECTED">REJECTED</option>
                  <option value="DRAFT">DRAFT</option>
                </select>
              </div>
              <div className="md:col-span-2">
                <div className="flex items-center justify-between mb-1">
                  <label className="text-slate-400">Проверочный Python-код (запускается в code-sandbox)</label>
                  <button
                    disabled={sandboxRunning}
                    onClick={async () => {
                      if (!editing.generated_code?.trim()) return;
                      setSandboxRunning(true);
                      try {
                        const res = await api.adminRunCode(editing.id, editing.generated_code);
                        setEditing(res.article);
                        flash(
                          "ok",
                          `Код выполнен в песочнице: exit=${res.sandbox.exit_code} (${res.sandbox.exec_ms}ms)`
                        );
                      } catch (err) {
                        flash("err", err instanceof Error ? err.message : "Ошибка sandbox");
                      } finally {
                        setSandboxRunning(false);
                      }
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 font-semibold"
                  >
                    <Play className="w-3 h-3" /> {sandboxRunning ? "Запуск..." : "Запустить код в Sandbox"}
                  </button>
                </div>
                <textarea
                  rows={6}
                  value={editing.generated_code || ""}
                  onChange={(e) =>
                    setEditing({
                      ...editing,
                      generated_code: e.target.value,
                      is_code_verifiable: Boolean(e.target.value.trim())
                    })
                  }
                  placeholder="print('Hello from sandbox')"
                  className="w-full rounded-xl bg-black/70 border border-slate-800 px-3 py-2 text-emerald-200 font-mono"
                />
              </div>
              {(editing.code_stdout || editing.code_stderr) && (
                <div className="md:col-span-2 rounded-xl bg-slate-950 border border-slate-800 p-3 font-mono text-[11px] space-y-1">
                  <div className="text-slate-400">
                    Результат последнего запуска: exit={editing.code_exit_code} · {editing.code_exec_ms}ms
                  </div>
                  {editing.code_stdout && <pre className="text-emerald-300 whitespace-pre-wrap">{editing.code_stdout}</pre>}
                  {editing.code_stderr && <pre className="text-rose-300 whitespace-pre-wrap">{editing.code_stderr}</pre>}
                </div>
              )}
              <div className="md:col-span-2">
                <label className="block text-slate-400 mb-1">Пояснение вердикта</label>
                <textarea
                  rows={2}
                  value={editing.verdict_explanation || ""}
                  onChange={(e) => setEditing({ ...editing, verdict_explanation: e.target.value })}
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
              <button
                onClick={() => setEditing(null)}
                className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300 text-xs font-semibold"
              >
                Отмена
              </button>
              <button
                onClick={async () => {
                  await api.adminUpdateArticle(editing.id, {
                    title: editing.title,
                    summary: editing.summary,
                    body_markdown: editing.body_markdown,
                    verdict: editing.verdict,
                    status: editing.status,
                    is_code_verifiable: editing.is_code_verifiable,
                    generated_code: editing.generated_code,
                    verdict_explanation: editing.verdict_explanation
                  });
                  flash("ok", `Статья #${editing.id} сохранена!`);
                  setEditing(null);
                  await loadAll();
                  onDataChanged();
                }}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold"
              >
                <Save className="w-4 h-4" /> Сохранить изменения
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ==================== MODAL: CREATE MANUAL TEST ARTICLE ==================== */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-2xl rounded-3xl border border-slate-700 bg-slate-900 p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-base font-bold text-white">Создать и проверить новость через агента</h3>
              <button onClick={() => setShowCreateModal(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">Заголовок / тема</label>
                <input
                  value={newArt.title}
                  onChange={(e) => setNewArt({ ...newArt, title: e.target.value })}
                  placeholder="Например: В Python 3.12 операция 0.1 + 0.2 == 0.3 всегда возвращает True"
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Текст новости (можно с проверяемым утверждением)</label>
                <textarea
                  rows={6}
                  value={newArt.raw_text}
                  onChange={(e) => setNewArt({ ...newArt, raw_text: e.target.value })}
                  placeholder="Вставьте текст новости или технический тезис для автоматической проверки DeepSeek + песочницей..."
                  className="w-full rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-white"
                />
              </div>
              <label className="flex items-center gap-2 text-slate-300">
                <input
                  type="checkbox"
                  checked={newArt.run_agent_pipeline}
                  onChange={(e) => setNewArt({ ...newArt, run_agent_pipeline: e.target.checked })}
                />
                Сразу прогнать через DeepSeek Fact-Check + Code-Sandbox агента
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
              <button
                onClick={() => setShowCreateModal(false)}
                className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300 text-xs"
              >
                Отмена
              </button>
              <button
                onClick={async () => {
                  try {
                    await api.adminCreateArticle({ ...newArt, publish_immediately: !newArt.run_agent_pipeline });
                    setShowCreateModal(false);
                    setNewArt({ title: "", raw_text: "", source_channel: "manual_editor", topic: "python", run_agent_pipeline: true });
                    flash("ok", "Новость создана и поставлена в очередь на проверку агентом!");
                    await loadAll();
                  } catch (err) {
                    flash("err", err instanceof Error ? err.message : "Ошибка создания");
                  }
                }}
                className="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs"
              >
                Создать и проверить
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
