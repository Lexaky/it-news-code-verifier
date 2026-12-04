CREATE DATABASE IF NOT EXISTS codefact_analytics;

CREATE TABLE IF NOT EXISTS codefact_analytics.pipeline_events
(
    event_id String,
    event_time DateTime64(3, 'UTC'),
    ingested_at DateTime64(3, 'UTC') DEFAULT now64(3),
    stage LowCardinality(String),
    source_type LowCardinality(String),
    is_synthetic UInt8,
    scenario LowCardinality(String),
    channel LowCardinality(String),
    topic LowCardinality(String),
    verdict LowCardinality(String),
    status LowCardinality(String),
    is_code_verifiable UInt8,
    code_exit_code Int32,
    code_exec_ms UInt32,
    latency_ms UInt32,
    factuality_score Float32,
    is_rumor UInt8,
    freshness_hours Float32,
    llm_tokens UInt32,
    llm_cost_usd Float32,
    article_id UInt64,
    cohort_bucket LowCardinality(String),
    error_type LowCardinality(String),
    latency_bucket LowCardinality(String) DEFAULT 'unknown'
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(event_time)
ORDER BY (event_time, stage, channel)
TTL toDateTime(event_time) + INTERVAL 90 DAY;

CREATE TABLE IF NOT EXISTS codefact_analytics.reader_events
(
    event_id String,
    event_time DateTime64(3, 'UTC'),
    article_id UInt64,
    channel LowCardinality(String),
    topic LowCardinality(String),
    verdict LowCardinality(String),
    action LowCardinality(String),
    is_synthetic UInt8,
    cohort_hour DateTime('UTC'),
    dwell_seconds UInt32
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(event_time)
ORDER BY (event_time, verdict, channel)
TTL toDateTime(event_time) + INTERVAL 90 DAY;

CREATE TABLE IF NOT EXISTS codefact_analytics.service_logs
(
    timestamp DateTime64(3, 'UTC'),
    service LowCardinality(String),
    level LowCardinality(String),
    message String,
    metadata String
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(timestamp)
ORDER BY (timestamp, service, level)
TTL toDateTime(timestamp) + INTERVAL 30 DAY;
