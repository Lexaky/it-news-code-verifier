import logging
import math
import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from prometheus_client import Counter, Gauge, start_http_server

from shared.config import get_settings
from shared.streams import (
    STREAM_PIPELINE_EVENTS,
    STREAM_READER_EVENTS,
    get_generator_config,
    publish_stream,
    set_generator_config,
)
from shared.telemetry import (
    build_pipeline_event,
    emit_pipeline_events,
    emit_reader_events,
    emit_service_log,
    ensure_clickhouse_schema,
    fmt_ch_dt64,
    fmt_ch_hour,
    query_clickhouse_json,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("codefact.generator")
settings = get_settings()

GEN_EVENTS_COUNTER = Counter("codefact_generator_events_total", "Synthetic events generated", ["scenario", "stage"])
GEN_SCENARIO_GAUGE = Gauge("codefact_generator_scenario_active", "Current active generator scenario", ["scenario"])

# Zipf-like popularity weights across IT Telegram channels
CHANNELS = [
    ("habr_com", 0.24, 0.90),
    ("tproger", 0.20, 0.85),
    ("python2day", 0.16, 0.86),
    ("ai_newz", 0.14, 0.81),
    ("exploitex", 0.11, 0.76),
    ("codecamp", 0.09, 0.80),
    ("proghub", 0.06, 0.79),
]

# Topics with correlated code-verifiability probability & base latency multiplier
TOPICS = [
    ("python", 0.22, 0.72, 1.15),
    ("ai-ml", 0.20, 0.34, 1.35),
    ("security", 0.14, 0.42, 1.25),
    ("devops", 0.13, 0.46, 1.10),
    ("web", 0.11, 0.52, 1.00),
    ("databases", 0.08, 0.65, 1.20),
    ("rust-go", 0.07, 0.60, 1.30),
    ("engineering", 0.05, 0.22, 0.90),
]

ERROR_TYPES = ["scraper_timeout", "sandbox_oom", "sandbox_timeout", "llm_rate_limit", "html_parse_error"]


def _weighted_choice(items: list[tuple[Any, ...]]) -> tuple[Any, ...]:
    weights = [it[1] for it in items]
    return random.choices(items, weights=weights, k=1)[0]


def _diurnal_multiplier(dt: datetime) -> float:
    """Realistic 24-hour diurnal cycle: low at 02:00-05:00 UTC, peak at 10:00-18:00 UTC."""
    hour = dt.hour + dt.minute / 60.0
    wave = math.sin((hour - 6.0) * math.pi / 12.0)
    return 1.0 + 0.42 * wave


def synthesize_pipeline_journey(
    event_time: datetime,
    scenario: str,
    anomaly_rate: float = 0.04,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generates a realistic multi-stage pipeline trace + correlated reader cohort events."""
    channel, _cw, trust = _weighted_choice(CHANNELS)
    topic, _tw, code_prob, lat_mult = _weighted_choice(TOPICS)

    is_anomaly = scenario == "anomaly"
    is_peak = scenario == "peak"

    err_prob = 0.28 if is_anomaly else (0.07 if is_peak else anomaly_rate)
    rumor_prob = 0.38 if is_anomaly else (0.14 if is_peak else 0.09)
    lat_scale = 2.6 if is_anomaly else (1.7 if is_peak else 1.0)

    pipe_events: list[dict[str, Any]] = []
    reader_events: list[dict[str, Any]] = []
    cohort_bucket = event_time.strftime("%Y-%m-%d %H:00")
    article_id = random.randint(10_000, 999_999)

    # Stage 1: Raw Ingested
    t_cur = event_time
    ingest_lat = int(max(12, random.lognormvariate(3.6, 0.45) * lat_scale))
    pipe_events.append(
        build_pipeline_event(
            stage="ingested",
            source_type="synthetic",
            is_synthetic=True,
            scenario=scenario,
            channel=channel,
            topic=topic,
            verdict="PENDING",
            status="RAW",
            latency_ms=ingest_lat,
            article_id=article_id,
            cohort_bucket=cohort_bucket,
            event_time=t_cur,
        )
    )

    # Simulate early scraper/queue failure or ad/duplicate drop
    if random.random() < err_prob * 0.45:
        pipe_events.append(
            build_pipeline_event(
                stage="error",
                source_type="synthetic",
                is_synthetic=True,
                scenario=scenario,
                channel=channel,
                topic=topic,
                verdict="ERROR",
                status="ERROR",
                latency_ms=int(random.lognormvariate(6.8, 0.5)),
                error_type=random.choice(ERROR_TYPES),
                article_id=article_id,
                cohort_bucket=cohort_bucket,
                event_time=t_cur + timedelta(milliseconds=ingest_lat),
            )
        )
        return pipe_events, reader_events

    # ~18% filtered out as duplicates/ads before deduplicated stage (realistic conversion funnel!)
    if random.random() < (0.30 if is_anomaly else 0.18):
        return pipe_events, reader_events

    # Stage 2: Deduplicated
    t_cur = t_cur + timedelta(milliseconds=ingest_lat + random.randint(40, 220))
    pipe_events.append(
        build_pipeline_event(
            stage="deduplicated",
            source_type="synthetic",
            is_synthetic=True,
            scenario=scenario,
            channel=channel,
            topic=topic,
            verdict="PENDING",
            status="QUEUED",
            latency_ms=int(random.lognormvariate(4.1, 0.4) * lat_scale),
            article_id=article_id,
            cohort_bucket=cohort_bucket,
            event_time=t_cur,
        )
    )

    # Stage 3: Fact-Checked (correlated with channel trust & scenario)
    is_rumor = random.random() < rumor_prob
    mean_fact = (trust - 0.35) if is_rumor else (trust - (0.12 if is_anomaly else 0.0))
    factuality = max(0.12, min(0.99, random.gauss(mean_fact, 0.10)))
    freshness = max(0.1, random.expovariate(1.0 / 9.0))
    is_code_verifiable = random.random() < code_prob
    fc_lat = int(max(180, random.lognormvariate(6.6, 0.5) * lat_mult * lat_scale))
    t_cur = t_cur + timedelta(milliseconds=fc_lat)

    pipe_events.append(
        build_pipeline_event(
            stage="fact_checked",
            source_type="synthetic",
            is_synthetic=True,
            scenario=scenario,
            channel=channel,
            topic=topic,
            verdict="PENDING",
            status="FACT_CHECKED",
            is_code_verifiable=is_code_verifiable,
            latency_ms=fc_lat,
            factuality_score=round(factuality, 3),
            is_rumor=is_rumor,
            freshness_hours=round(freshness, 2),
            article_id=article_id,
            cohort_bucket=cohort_bucket,
            event_time=t_cur,
        )
    )

    # Stage 4: Code Sandbox Verification (if code-verifiable)
    verdict = "NEWS_ONLY"
    code_exit = 0
    code_exec_ms = 0
    if is_code_verifiable:
        sandbox_fail = random.random() < (0.36 if is_anomaly else 0.08)
        code_exec_ms = int(max(18, random.lognormvariate(5.0, 0.75) * (2.5 if is_anomaly else 1.0)))
        if sandbox_fail:
            code_exit = random.choice([1, 124, 137])
            verdict = "INCONCLUSIVE"
        else:
            code_exit = 0
            # Higher factuality correlates strongly with VERIFIED vs REFUTED!
            verdict = "VERIFIED" if random.random() < (0.45 + 0.45 * factuality) else "REFUTED"

        t_cur = t_cur + timedelta(milliseconds=code_exec_ms + random.randint(150, 600))
        pipe_events.append(
            build_pipeline_event(
                stage="code_tested",
                source_type="synthetic",
                is_synthetic=True,
                scenario=scenario,
                channel=channel,
                topic=topic,
                verdict=verdict,
                status="CODE_TESTED",
                is_code_verifiable=True,
                code_exit_code=code_exit,
                code_exec_ms=code_exec_ms,
                latency_ms=code_exec_ms + int(random.lognormvariate(5.5, 0.4)),
                factuality_score=round(factuality, 3),
                is_rumor=is_rumor,
                freshness_hours=round(freshness, 2),
                article_id=article_id,
                cohort_bucket=cohort_bucket,
                event_time=t_cur,
            )
        )

    # Stage 5: Auto-Approve Decision -> Published vs Pending Review vs Error
    if random.random() < err_prob * 0.55:
        pipe_events.append(
            build_pipeline_event(
                stage="error",
                source_type="synthetic",
                is_synthetic=True,
                scenario=scenario,
                channel=channel,
                topic=topic,
                verdict="ERROR",
                status="ERROR",
                latency_ms=int(random.lognormvariate(7.0, 0.5)),
                error_type=random.choice(ERROR_TYPES),
                article_id=article_id,
                cohort_bucket=cohort_bucket,
                event_time=t_cur + timedelta(milliseconds=120),
            )
        )
        return pipe_events, reader_events

    auto_approved = (not is_rumor) and (factuality >= 0.65) and (freshness <= 48.0) and (verdict in {"VERIFIED", "REFUTED", "NEWS_ONLY"})
    final_stage = "published" if auto_approved else "pending_review"
    final_status = "PUBLISHED" if auto_approved else "PENDING_REVIEW"
    total_lat = int((t_cur - event_time).total_seconds() * 1000) + random.randint(50, 300)

    pipe_events.append(
        build_pipeline_event(
            stage=final_stage,
            source_type="synthetic",
            is_synthetic=True,
            scenario=scenario,
            channel=channel,
            topic=topic,
            verdict=verdict,
            status=final_status,
            is_code_verifiable=is_code_verifiable,
            code_exit_code=code_exit,
            code_exec_ms=code_exec_ms,
            latency_ms=total_lat,
            factuality_score=round(factuality, 3),
            is_rumor=is_rumor,
            freshness_hours=round(freshness, 2),
            article_id=article_id,
            cohort_bucket=cohort_bucket,
            event_time=t_cur + timedelta(milliseconds=150),
        )
    )

    # Generate correlated reader cohort events for published articles
    if auto_approved:
        cohort_hr = fmt_ch_hour(event_time)
        views_n = random.randint(2, 6)
        code_ctr = 0.52 if verdict == "REFUTED" else (0.38 if verdict == "VERIFIED" else 0.04)
        base_dwell = 95 if verdict == "REFUTED" else (78 if verdict == "VERIFIED" else 42)
        now_utc = datetime.now(timezone.utc)

        for _ in range(views_n):
            lag_min = int(random.expovariate(1.0 / 55.0))
            ev_dt = min(now_utc, event_time + timedelta(minutes=lag_min))
            dwell = int(max(5, random.gauss(base_dwell, 22)))
            reader_events.append(
                {
                    "event_id": str(uuid.uuid4()),
                    "event_time": fmt_ch_dt64(ev_dt),
                    "article_id": article_id,
                    "channel": channel,
                    "topic": topic,
                    "verdict": verdict,
                    "action": "view",
                    "is_synthetic": 1,
                    "cohort_hour": cohort_hr,
                    "dwell_seconds": dwell,
                }
            )
            if random.random() < code_ctr:
                reader_events.append(
                    {
                        "event_id": str(uuid.uuid4()),
                        "event_time": fmt_ch_dt64(ev_dt + timedelta(seconds=12)),
                        "article_id": article_id,
                        "channel": channel,
                        "topic": topic,
                        "verdict": verdict,
                        "action": "code_expand",
                        "is_synthetic": 1,
                        "cohort_hour": cohort_hr,
                        "dwell_seconds": dwell + random.randint(15, 45),
                    }
                )
            if random.random() < 0.16:
                reader_events.append(
                    {
                        "event_id": str(uuid.uuid4()),
                        "event_time": fmt_ch_dt64(ev_dt + timedelta(seconds=25)),
                        "article_id": article_id,
                        "channel": channel,
                        "topic": topic,
                        "verdict": verdict,
                        "action": "source_click",
                        "is_synthetic": 1,
                        "cohort_hour": cohort_hr,
                        "dwell_seconds": dwell,
                    }
                )

    return pipe_events, reader_events


def backfill_history_if_empty() -> None:
    """Seeds 4 hours of realistic historical patterns so Grafana dashboards work immediately on boot."""
    ensure_clickhouse_schema()
    try:
        rows = query_clickhouse_json("SELECT count() AS cnt FROM codefact_analytics.pipeline_events")
        existing = int(rows[0]["cnt"]) if rows else 0
        if existing >= 200:
            logger.info("ClickHouse already has %d pipeline_events, skipping cold-start backfill", existing)
            return
    except Exception as exc:
        logger.warning("ClickHouse check before backfill failed: %s", exc)
        time.sleep(5)

    logger.info("Running cold-start 4-hour historical synthetic backfill for Grafana dashboards...")
    now = datetime.now(timezone.utc)
    pipe_batch: list[dict[str, Any]] = []
    reader_batch: list[dict[str, Any]] = []

    for mins_ago in range(240, 1, -1):
        dt = now - timedelta(minutes=mins_ago)
        # Inject one historical peak window (130-115m ago) and one anomaly window (48-40m ago)
        if 40 <= mins_ago <= 48:
            scen = "anomaly"
            count = random.randint(6, 10)
        elif 115 <= mins_ago <= 130:
            scen = "peak"
            count = random.randint(4, 7)
        else:
            scen = "normal"
            expected = max(1.0, 2.2 * _diurnal_multiplier(dt))
            count = max(1, int(random.gauss(expected, 0.7)))

        for _ in range(count):
            jitter = timedelta(seconds=random.randint(0, 58))
            pe, re_evs = synthesize_pipeline_journey(dt + jitter, scen)
            pipe_batch.extend(pe)
            reader_batch.extend(re_evs)

        if len(pipe_batch) >= 250:
            emit_pipeline_events(pipe_batch)
            pipe_batch.clear()
            time.sleep(0.2)
        if len(reader_batch) >= 250:
            emit_reader_events(reader_batch)
            reader_batch.clear()
            time.sleep(0.2)

    if pipe_batch:
        emit_pipeline_events(pipe_batch)
    if reader_batch:
        emit_reader_events(reader_batch)
    logger.info("Historical 4-hour backfill complete!")


def main() -> None:
    start_http_server(9102)
    logger.info("Data Generator Prometheus metrics listening on :9102")
    time.sleep(6)
    emit_service_log("data-generator", "INFO", "Synthetic Big Data Stream Generator started")
    backfill_history_if_empty()

    while True:
        try:
            cfg = get_generator_config()
            if not cfg.get("enabled", True):
                time.sleep(2.0)
                continue

            scenario = str(cfg.get("scenario", "normal"))
            burst_until = float(cfg.get("burst_until", 0.0) or 0.0)
            if burst_until > 0 and time.time() > burst_until and scenario == "anomaly":
                set_generator_config({"scenario": "normal", "burst_until": 0.0})
                scenario = "normal"

            for s in ("normal", "peak", "anomaly"):
                GEN_SCENARIO_GAUGE.labels(scenario=s).set(1 if s == scenario else 0)

            now = datetime.now(timezone.utc)
            base_rate = float(cfg.get("rate_per_min", 18.0))
            diurnal = _diurnal_multiplier(now)
            scen_mult = 5.0 if scenario == "anomaly" else (3.5 if scenario == "peak" else 1.0)
            effective_rpm = max(1.0, base_rate * diurnal * scen_mult)

            # Sleep interval from exponential distribution (Poisson arrival process!)
            mean_sleep = 60.0 / effective_rpm
            sleep_s = max(0.15, min(8.0, random.expovariate(1.0 / mean_sleep)))

            pe, re_evs = synthesize_pipeline_journey(
                now,
                scenario=scenario,
                anomaly_rate=float(cfg.get("anomaly_rate", 0.04)),
            )
            for ev in pe:
                publish_stream(STREAM_PIPELINE_EVENTS, ev)
                GEN_EVENTS_COUNTER.labels(scenario=scenario, stage=ev["stage"]).inc()
            for rev in re_evs:
                publish_stream(STREAM_READER_EVENTS, rev)

            time.sleep(sleep_s)
        except Exception as exc:
            logger.exception("Generator iteration error: %s", exc)
            time.sleep(3.0)


if __name__ == "__main__":
    main()
