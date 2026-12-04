import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from prometheus_client import Counter, Gauge, Histogram

from shared.config import get_settings

logger = logging.getLogger("codefact.telemetry")

PIPELINE_EVENTS_COUNTER = Counter(
    "codefact_pipeline_events_total",
    "Total pipeline events processed",
    ["stage", "source_type", "verdict"],
)
SANDBOX_EXEC_DURATION = Histogram(
    "codefact_sandbox_exec_seconds",
    "Code sandbox execution duration in seconds",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
LLM_COST_COUNTER = Counter(
    "codefact_llm_cost_usd_total",
    "Cumulative DeepSeek LLM cost in USD",
)
QUEUE_DEPTH_GAUGE = Gauge(
    "codefact_redis_stream_length",
    "Current Redis stream length",
    ["stream"],
)


def fmt_ch_dt64(dt: datetime | None = None) -> str:
    d = (dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return d.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def fmt_ch_hour(dt: datetime | None = None) -> str:
    d = (dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return d.strftime("%Y-%m-%d %H:00:00")


def build_pipeline_event(
    *,
    stage: str,
    source_type: str = "telegram",
    is_synthetic: bool = False,
    scenario: str = "real",
    channel: str = "unknown",
    topic: str = "general",
    verdict: str = "PENDING",
    status: str = "PENDING",
    is_code_verifiable: bool = False,
    code_exit_code: int = 0,
    code_exec_ms: int = 0,
    latency_ms: int = 0,
    factuality_score: float = 0.0,
    is_rumor: bool = False,
    freshness_hours: float = 0.0,
    llm_tokens: int = 0,
    llm_cost_usd: float = 0.0,
    article_id: int = 0,
    cohort_bucket: str | None = None,
    error_type: str = "",
    event_time: datetime | None = None,
) -> dict[str, Any]:
    now = event_time or datetime.now(timezone.utc)
    return {
        "event_id": str(uuid.uuid4()),
        "event_time": fmt_ch_dt64(now),
        "stage": stage,
        "source_type": source_type,
        "is_synthetic": 1 if is_synthetic else 0,
        "scenario": scenario,
        "channel": channel,
        "topic": topic,
        "verdict": verdict,
        "status": status,
        "is_code_verifiable": 1 if is_code_verifiable else 0,
        "code_exit_code": int(code_exit_code),
        "code_exec_ms": int(max(0, code_exec_ms)),
        "latency_ms": int(max(0, latency_ms)),
        "factuality_score": float(factuality_score),
        "is_rumor": 1 if is_rumor else 0,
        "freshness_hours": float(max(0.0, freshness_hours)),
        "llm_tokens": int(max(0, llm_tokens)),
        "llm_cost_usd": float(max(0.0, llm_cost_usd)),
        "article_id": int(max(0, article_id)),
        "cohort_bucket": cohort_bucket or now.strftime("%Y-%m-%d %H:00"),
        "error_type": error_type or "",
    }


def send_to_vector(endpoint: str, events: list[dict[str, Any]]) -> bool:
    if not events:
        return True
    settings = get_settings()
    url = f"{settings.vector_url}{endpoint}"
    try:
        with httpx.Client(timeout=4.0) as client:
            if len(events) == 1:
                resp = client.post(url, json=events[0])
            else:
                body = "\n".join(json.dumps(e, ensure_ascii=False, default=str) for e in events)
                resp = client.post(url, content=body.encode("utf-8"), headers={"Content-Type": "application/x-ndjson"})
            if resp.status_code < 300:
                return True
            logger.warning("Vector returned %s on %s: %s", resp.status_code, endpoint, resp.text[:200])
    except Exception as exc:
        logger.warning("Vector push failed (%s): %s", endpoint, exc)
    return False


def insert_clickhouse_direct(table: str, rows: list[dict[str, Any]]) -> bool:
    if not rows:
        return True
    settings = get_settings()
    ndjson = "\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in rows)
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(
                f"{settings.clickhouse_url}/",
                params={
                    "database": settings.clickhouse_db,
                    "query": f"INSERT INTO {table} FORMAT JSONEachRow",
                },
                auth=(settings.clickhouse_user, settings.clickhouse_password),
                content=ndjson.encode("utf-8"),
            )
            return resp.status_code < 300
    except Exception as exc:
        logger.warning("ClickHouse direct insert failed (%s): %s", table, exc)
        return False


def emit_pipeline_events(events: list[dict[str, Any]]) -> None:
    for ev in events:
        PIPELINE_EVENTS_COUNTER.labels(
            stage=str(ev.get("stage", "unknown")),
            source_type=str(ev.get("source_type", "unknown")),
            verdict=str(ev.get("verdict", "PENDING")),
        ).inc()
        cost = float(ev.get("llm_cost_usd", 0.0) or 0.0)
        if cost > 0 and not ev.get("is_synthetic"):
            LLM_COST_COUNTER.inc(cost)
    if not send_to_vector("/events/pipeline", events):
        insert_clickhouse_direct("pipeline_events", events)


def emit_reader_events(events: list[dict[str, Any]]) -> None:
    if not send_to_vector("/events/reader", events):
        insert_clickhouse_direct("reader_events", events)


def emit_service_log(service: str, level: str, message: str, metadata: dict[str, Any] | None = None) -> None:
    payload = {
        "timestamp": fmt_ch_dt64(),
        "service": service,
        "level": level.upper(),
        "message": message[:2000],
        "metadata": json.dumps(metadata or {}, ensure_ascii=False, default=str)[:2000],
    }
    send_to_vector("/events/logs", [payload])


def query_clickhouse_json(sql: str) -> list[dict[str, Any]]:
    settings = get_settings()
    with httpx.Client(timeout=8.0) as client:
        resp = client.post(
            f"{settings.clickhouse_url}/",
            params={"database": settings.clickhouse_db, "default_format": "JSONEachRow"},
            auth=(settings.clickhouse_user, settings.clickhouse_password),
            content=sql.encode("utf-8"),
        )
        resp.raise_for_status()
        lines = [ln.strip() for ln in resp.text.splitlines() if ln.strip()]
        return [json.loads(ln) for ln in lines]


def ensure_clickhouse_schema() -> bool:
    """Self-healing OLAP schema creation over lightweight HTTP (:8123)."""
    settings = get_settings()
    stmts = [
        f"CREATE DATABASE IF NOT EXISTS {settings.clickhouse_db}",
        f"""CREATE TABLE IF NOT EXISTS {settings.clickhouse_db}.pipeline_events (
            event_id String, event_time DateTime64(3, 'UTC'), ingested_at DateTime64(3, 'UTC') DEFAULT now64(3),
            stage LowCardinality(String), source_type LowCardinality(String), is_synthetic UInt8,
            scenario LowCardinality(String), channel LowCardinality(String), topic LowCardinality(String),
            verdict LowCardinality(String), status LowCardinality(String), is_code_verifiable UInt8,
            code_exit_code Int32, code_exec_ms UInt32, latency_ms UInt32, factuality_score Float32,
            is_rumor UInt8, freshness_hours Float32, llm_tokens UInt32, llm_cost_usd Float32,
            article_id UInt64, cohort_bucket LowCardinality(String), error_type LowCardinality(String),
            latency_bucket LowCardinality(String) DEFAULT 'unknown'
        ) ENGINE = MergeTree PARTITION BY toYYYYMM(event_time) ORDER BY (event_time, stage, channel)
          TTL toDateTime(event_time) + INTERVAL 90 DAY""",
        f"""CREATE TABLE IF NOT EXISTS {settings.clickhouse_db}.reader_events (
            event_id String, event_time DateTime64(3, 'UTC'), article_id UInt64,
            channel LowCardinality(String), topic LowCardinality(String), verdict LowCardinality(String),
            action LowCardinality(String), is_synthetic UInt8, cohort_hour DateTime('UTC'), dwell_seconds UInt32
        ) ENGINE = MergeTree PARTITION BY toYYYYMM(event_time) ORDER BY (event_time, verdict, channel)
          TTL toDateTime(event_time) + INTERVAL 90 DAY""",
        f"""CREATE TABLE IF NOT EXISTS {settings.clickhouse_db}.service_logs (
            timestamp DateTime64(3, 'UTC'), service LowCardinality(String), level LowCardinality(String),
            message String, metadata String
        ) ENGINE = MergeTree PARTITION BY toYYYYMM(timestamp) ORDER BY (timestamp, service, level)
          TTL toDateTime(timestamp) + INTERVAL 30 DAY""",
    ]
    try:
        with httpx.Client(timeout=10.0) as client:
            for sql in stmts:
                resp = client.post(
                    f"{settings.clickhouse_url}/",
                    auth=(settings.clickhouse_user, settings.clickhouse_password),
                    content=sql.encode("utf-8"),
                )
                resp.raise_for_status()
        return True
    except Exception as exc:
        logger.warning("ensure_clickhouse_schema failed: %s", exc)
        return False
