CREATE TABLE IF NOT EXISTS telegram_channels (
    id SERIAL PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    title VARCHAR(200) NOT NULL,
    category VARCHAR(64) NOT NULL DEFAULT 'general',
    language VARCHAR(16) NOT NULL DEFAULT 'ru',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    trust_weight DOUBLE PRECISION NOT NULL DEFAULT 0.80,
    last_scraped_at TIMESTAMPTZ,
    last_post_id VARCHAR(120),
    posts_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS raw_posts (
    id SERIAL PRIMARY KEY,
    channel_id INTEGER REFERENCES telegram_channels(id) ON DELETE SET NULL,
    channel_username VARCHAR(100) NOT NULL,
    external_post_id VARCHAR(140) UNIQUE NOT NULL,
    post_url TEXT,
    raw_text TEXT NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    views_count INTEGER NOT NULL DEFAULT 0,
    published_at TIMESTAMPTZ NOT NULL,
    scraped_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_synthetic BOOLEAN NOT NULL DEFAULT FALSE,
    cluster_id VARCHAR(64),
    processed BOOLEAN NOT NULL DEFAULT FALSE,
    skip_reason VARCHAR(160)
);

CREATE INDEX IF NOT EXISTS idx_raw_posts_hash ON raw_posts(content_hash);
CREATE INDEX IF NOT EXISTS idx_raw_posts_processed ON raw_posts(processed, scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_raw_posts_channel ON raw_posts(channel_username, published_at DESC);

CREATE TABLE IF NOT EXISTS articles (
    id SERIAL PRIMARY KEY,
    slug VARCHAR(240) UNIQUE NOT NULL,
    title VARCHAR(400) NOT NULL,
    summary TEXT NOT NULL,
    body_markdown TEXT NOT NULL,
    topic VARCHAR(64) NOT NULL DEFAULT 'general',
    tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    language VARCHAR(16) NOT NULL DEFAULT 'ru',
    source_channel VARCHAR(100) NOT NULL,
    source_urls JSONB NOT NULL DEFAULT '[]'::jsonb,
    merged_post_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    verdict VARCHAR(32) NOT NULL DEFAULT 'NEWS_ONLY',
    status VARCHAR(32) NOT NULL DEFAULT 'PENDING_REVIEW',
    auto_approved BOOLEAN NOT NULL DEFAULT FALSE,
    auto_approve_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_code_verifiable BOOLEAN NOT NULL DEFAULT FALSE,
    claim_to_verify TEXT,
    generated_code TEXT,
    code_language VARCHAR(32) NOT NULL DEFAULT 'python',
    code_exit_code INTEGER,
    code_stdout TEXT,
    code_stderr TEXT,
    code_exec_ms INTEGER,
    verdict_explanation TEXT,
    fact_check_summary TEXT,
    fact_check_sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    factuality_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    is_rumor BOOLEAN NOT NULL DEFAULT FALSE,
    freshness_hours DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    is_synthetic BOOLEAN NOT NULL DEFAULT FALSE,
    views_count INTEGER NOT NULL DEFAULT 0,
    llm_tokens_used INTEGER NOT NULL DEFAULT 0,
    llm_cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    source_published_at TIMESTAMPTZ,
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_articles_status_pub ON articles(status, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_verdict ON articles(verdict, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_synthetic ON articles(is_synthetic, status);

CREATE TABLE IF NOT EXISTS verification_runs (
    id SERIAL PRIMARY KEY,
    article_id INTEGER REFERENCES articles(id) ON DELETE CASCADE,
    trigger VARCHAR(32) NOT NULL DEFAULT 'auto',
    verdict VARCHAR(32),
    factuality_score DOUBLE PRECISION,
    is_rumor BOOLEAN,
    code_executed BOOLEAN NOT NULL DEFAULT FALSE,
    code_exit_code INTEGER,
    code_exec_ms INTEGER,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    used_mock BOOLEAN NOT NULL DEFAULT FALSE,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_verification_runs_created ON verification_runs(created_at DESC);

CREATE TABLE IF NOT EXISTS app_settings (
    key VARCHAR(100) PRIMARY KEY,
    value JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS admin_audit_logs (
    id SERIAL PRIMARY KEY,
    actor VARCHAR(64) NOT NULL,
    action VARCHAR(64) NOT NULL,
    target_type VARCHAR(64),
    target_id VARCHAR(64),
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
