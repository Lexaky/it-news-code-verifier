export interface FactCheckSource {
  source?: string;
  title: string;
  url: string;
  snippet?: string;
}

export interface Article {
  id: number;
  slug: string;
  title: string;
  summary: string;
  body_markdown: string;
  topic: string;
  tags: string[];
  language: string;
  source_channel: string;
  source_urls: string[];
  merged_post_ids: string[];
  verdict: "VERIFIED" | "REFUTED" | "NEWS_ONLY" | "INCONCLUSIVE" | string;
  status: "PUBLISHED" | "PENDING_REVIEW" | "REJECTED" | "DRAFT" | string;
  auto_approved: boolean;
  auto_approve_reasons: string[];
  is_code_verifiable: boolean;
  claim_to_verify: string | null;
  generated_code: string | null;
  code_language: string;
  code_exit_code: number | null;
  code_stdout: string | null;
  code_stderr: string | null;
  code_exec_ms: number | null;
  verdict_explanation: string | null;
  fact_check_summary: string | null;
  fact_check_sources: FactCheckSource[];
  factuality_score: number;
  is_rumor: boolean;
  freshness_hours: number;
  is_synthetic: boolean;
  views_count: number;
  llm_tokens_used: number;
  llm_cost_usd: number;
  source_published_at: string | null;
  published_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface TelegramChannel {
  id: number;
  username: string;
  title: string;
  category: string;
  language: string;
  enabled: boolean;
  trust_weight: number;
  last_scraped_at: string | null;
  last_post_id: string | null;
  posts_count: number;
  created_at: string | null;
}

export interface PublicConfig {
  grafana_url: string;
  deepseek_configured: boolean;
  generator_scenario: string;
  generator_enabled: boolean;
}

export interface SummaryStats {
  articles: {
    published: number;
    real_published: number;
    verified: number;
    refuted: number;
    news_only: number;
    pending_review: number;
  };
  channels_active: number;
  channels: TelegramChannel[];
  streams: Record<string, { length: number }>;
  generator: {
    enabled: boolean;
    scenario: string;
    rate_per_min: number;
    anomaly_rate: number;
    burst_until: number;
  };
  clickhouse: {
    pipeline_events_24h: number;
    reader_events_24h: number;
    funnel: { stage: string; cnt: number }[];
    top_channels: { channel: string; ingested: number; published: number; avg_factuality: number }[];
    z_score: number;
  };
}

export interface AdminSettings {
  ingest_since?: string;
  policy: {
    enabled: boolean;
    max_freshness_hours: number;
    min_factuality_score: number;
    reject_rumors: boolean;
    auto_publish_verified: boolean;
    auto_publish_refuted: boolean;
    auto_publish_news_only: boolean;
    require_code_execution_if_verifiable: boolean;
    enable_web_fact_check: boolean;
    max_real_articles_per_cycle: number;
  };
  deepseek: {
    has_api_key: boolean;
    api_key_masked: string;
    base_url: string;
    model: string;
    daily_budget_usd: number;
    total_budget_usd: number;
    mock_mode: boolean;
    spend: {
      daily_cost_usd: number;
      total_cost_usd: number;
      total_tokens: number;
      total_llm_runs: number;
    };
  };
  generator: {
    enabled: boolean;
    scenario: string;
    rate_per_min: number;
    anomaly_rate: number;
    burst_until: number;
  };
}

export interface PipelineStatus {
  streams: Record<string, { length: number }>;
  generator: AdminSettings["generator"];
  raw_posts: { total: number; unprocessed: number };
  clickhouse_rows: Record<string, number>;
  recent_runs: {
    id: number;
    article_id: number | null;
    trigger: string;
    verdict: string | null;
    factuality_score: number | null;
    is_rumor: boolean | null;
    code_executed: boolean;
    code_exit_code: number | null;
    code_exec_ms: number | null;
    tokens: number;
    cost_usd: number;
    duration_ms: number;
    used_mock: boolean;
    error_message: string | null;
    created_at: string | null;
  }[];
  audit_logs: {
    id: number;
    actor: string;
    action: string;
    target_type: string | null;
    target_id: string | null;
    details: Record<string, unknown>;
    created_at: string | null;
  }[];
}

const TOKEN_KEY = "codefact_admin_token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request<T>(url: string, options: RequestInit = {}, auth = false): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined)
  };
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  const resp = await fetch(url, { ...options, headers });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      detail = body.detail || JSON.stringify(body);
    } catch {
      // ignore
    }
    if (resp.status === 401 && auth) {
      setToken(null);
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getPublicConfig: () => request<PublicConfig>("/api/config/public"),
  getSummaryStats: () => request<SummaryStats>("/api/stats/summary"),
  getArticles: (params: Record<string, string>) => {
    const qs = new URLSearchParams(params).toString();
    return request<{ total: number; items: Article[] }>(`/api/articles?${qs}`);
  },
  getArticle: (ref: string | number) => request<Article>(`/api/articles/${ref}`),
  trackReader: (articleId: number, action: string, dwell_seconds = 0) =>
    request(`/api/articles/${articleId}/track`, {
      method: "POST",
      body: JSON.stringify({ action, dwell_seconds })
    }),

  // Admin
  adminLogin: (username: string, password: string) =>
    request<{ access_token: string; username: string }>("/api/admin/login", {
      method: "POST",
      body: JSON.stringify({ username, password })
    }),
  adminMe: () => request<{ username: string; role: string }>("/api/admin/me", {}, true),
  adminGetArticles: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(params).toString();
    return request<{ total: number; items: Article[] }>(`/api/admin/articles?${qs}`, {}, true);
  },
  adminCreateArticle: (payload: {
    title: string;
    raw_text: string;
    source_channel: string;
    topic: string;
    run_agent_pipeline: boolean;
    publish_immediately: boolean;
  }) => request<Article>("/api/admin/articles", { method: "POST", body: JSON.stringify(payload) }, true),
  adminUpdateArticle: (id: number, payload: Partial<Article>) =>
    request<Article>(`/api/admin/articles/${id}`, { method: "PATCH", body: JSON.stringify(payload) }, true),
  adminApproveArticle: (id: number) =>
    request<Article>(`/api/admin/articles/${id}/approve`, { method: "POST" }, true),
  adminRejectArticle: (id: number) =>
    request<Article>(`/api/admin/articles/${id}/reject`, { method: "POST" }, true),
  adminRunCode: (id: number, code: string) =>
    request<{ sandbox: { exit_code: number; stdout: string; stderr: string; exec_ms: number }; article: Article }>(
      `/api/admin/articles/${id}/run-code`,
      { method: "POST", body: JSON.stringify({ code, language: "python" }) },
      true
    ),
  adminReverifyArticle: (id: number) =>
    request(`/api/admin/articles/${id}/reverify`, { method: "POST" }, true),
  adminDeleteArticle: (id: number) =>
    request(`/api/admin/articles/${id}`, { method: "DELETE" }, true),

  adminGetChannels: () => request<TelegramChannel[]>("/api/admin/channels", {}, true),
  adminAddChannel: (payload: { username: string; title?: string; category: string; language: string; trust_weight: number }) =>
    request<TelegramChannel>("/api/admin/channels", { method: "POST", body: JSON.stringify(payload) }, true),
  adminUpdateChannel: (id: number, payload: Partial<TelegramChannel>) =>
    request<TelegramChannel>(`/api/admin/channels/${id}`, { method: "PATCH", body: JSON.stringify(payload) }, true),
  adminDeleteChannel: (id: number) =>
    request(`/api/admin/channels/${id}`, { method: "DELETE" }, true),
  adminScrapeNow: (channelUsername?: string) => {
    const qs = channelUsername ? `?channel_username=${encodeURIComponent(channelUsername)}` : "";
    return request(`/api/admin/channels/scrape-now${qs}`, { method: "POST" }, true);
  },

  adminGetSettings: () => request<AdminSettings>("/api/admin/settings", {}, true),
  adminUpdatePolicy: (policy: AdminSettings["policy"]) =>
    request("/api/admin/settings/policy", { method: "PUT", body: JSON.stringify(policy) }, true),
  adminResetCutoff: () =>
    request<{ status: string; ingest_since: string; skipped_backlog: number }>(
      "/api/admin/settings/reset-cutoff",
      { method: "POST" },
      true
    ),
  adminUpdateDeepSeek: (payload: Record<string, unknown>) =>
    request("/api/admin/settings/deepseek", { method: "PUT", body: JSON.stringify(payload) }, true),
  adminControlGenerator: (payload: Record<string, unknown>) =>
    request("/api/admin/generator", { method: "PUT", body: JSON.stringify(payload) }, true),
  adminPipelineStatus: () => request<PipelineStatus>("/api/admin/pipeline/status", {}, true)
};
