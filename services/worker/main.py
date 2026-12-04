import logging
import threading
import time
from datetime import datetime, timezone

from prometheus_client import start_http_server
from sqlalchemy import select

from shared.config import get_settings
from shared.db import db_session, get_auto_approve_policy, get_ingest_since, init_db
from shared.models import Article, RawPost, TelegramChannel
from shared.streams import (
    STREAM_COMMANDS,
    STREAM_PIPELINE_EVENTS,
    STREAM_READER_EVENTS,
    ack_message,
    claim_stale_messages,
    ensure_consumer_group,
    get_stream_stats,
    publish_stream,
    push_dlq,
    read_group_messages,
)
from shared.telemetry import (
    QUEUE_DEPTH_GAUGE,
    build_pipeline_event,
    emit_pipeline_events,
    emit_reader_events,
    emit_service_log,
    ensure_clickhouse_schema,
)
from worker.agents import find_related_posts, run_verification_pipeline
from worker.tg_scraper import is_likely_ad_or_noise, scrape_public_channel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("codefact.worker")
settings = get_settings()

GROUP_COLLECTOR = "cg_collector"
GROUP_COMMANDS = "cg_commands"
CONSUMER_ID = "worker-1"

_scrape_lock = threading.Lock()


def _extract_tg_post_num(external_post_id: str | None) -> int:
    if not external_post_id or "/" not in external_post_id:
        return 0
    tail = external_post_id.rsplit("/", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def run_scrape_and_verify_cycle(only_channel: str | None = None) -> None:
    if not _scrape_lock.acquire(blocking=False):
        logger.info("Scrape cycle already running, skipping concurrent trigger")
        return
    try:
        with db_session() as session:
            policy = get_auto_approve_policy(session)
            max_per_cycle = int(policy.get("max_real_articles_per_cycle", 4))
            ingest_since = get_ingest_since(session)
            stmt = select(TelegramChannel).where(TelegramChannel.enabled.is_(True))
            if only_channel:
                stmt = stmt.where(TelegramChannel.username == only_channel.lower())
            channels = session.scalars(stmt.order_by(TelegramChannel.id)).all()
            ch_list = [(c.id, c.username, c.last_post_id, c.created_at) for c in channels]

            # Automatically mark any historical backlog older than ingest_since as skipped
            stale_backlog = session.scalars(
                select(RawPost).where(
                    RawPost.processed.is_(False),
                    RawPost.is_synthetic.is_(False),
                    RawPost.published_at < ingest_since,
                )
            ).all()
            for old_rp in stale_backlog:
                old_rp.processed = True
                old_rp.skip_reason = "older_than_ingest_since"
            if stale_backlog:
                logger.info("Skipped %d historical RawPosts older than cutoff %s", len(stale_backlog), ingest_since.isoformat())

        if not ch_list:
            logger.info("No enabled Telegram channels to scrape")
            return

        new_post_ids: list[int] = []
        for ch_id, uname, prev_last_post_id, ch_created_at in ch_list:
            try:
                scraped = scrape_public_channel(uname, limit=12)
            except Exception as exc:
                logger.warning("Failed to scrape @%s: %s", uname, exc)
                publish_stream(
                    STREAM_PIPELINE_EVENTS,
                    build_pipeline_event(
                        stage="error",
                        source_type="telegram",
                        is_synthetic=False,
                        scenario="real",
                        channel=uname,
                        verdict="ERROR",
                        status="ERROR",
                        error_type=f"scrape:{type(exc).__name__}",
                    ),
                )
                continue

            last_seen_num = _extract_tg_post_num(prev_last_post_id)
            channel_cutoff = ingest_since
            if ch_created_at is not None:
                ch_dt = ch_created_at.astimezone(timezone.utc) if ch_created_at.tzinfo else ch_created_at.replace(tzinfo=timezone.utc)
                if ch_dt > channel_cutoff:
                    channel_cutoff = ch_dt

            with db_session() as session:
                ch = session.get(TelegramChannel, ch_id)
                added_here = 0
                skipped_old = 0
                max_post_num = last_seen_num
                max_post_id = prev_last_post_id

                for post in scraped:
                    p_num = _extract_tg_post_num(post.external_post_id)
                    if p_num > max_post_num:
                        max_post_num = p_num
                        max_post_id = post.external_post_id

                    # Strict watermark + cutoff: never parse historical posts published before cutoff or last_post_id
                    if last_seen_num > 0 and p_num > 0 and p_num <= last_seen_num:
                        continue
                    if post.published_at < channel_cutoff:
                        skipped_old += 1
                        continue

                    exists = session.scalar(
                        select(RawPost.id).where(RawPost.external_post_id == post.external_post_id)
                    )
                    if exists:
                        continue

                    publish_stream(
                        STREAM_PIPELINE_EVENTS,
                        build_pipeline_event(
                            stage="ingested",
                            source_type="telegram",
                            is_synthetic=False,
                            scenario="real",
                            channel=uname,
                            verdict="PENDING",
                            status="RAW",
                        ),
                    )

                    skip_reason = is_likely_ad_or_noise(post.raw_text)
                    dup_hash = session.scalar(
                        select(RawPost.id).where(RawPost.content_hash == post.content_hash)
                    )
                    if not skip_reason and dup_hash:
                        skip_reason = "duplicate_content_hash"

                    rp = RawPost(
                        channel_id=ch_id,
                        channel_username=uname,
                        external_post_id=post.external_post_id,
                        post_url=post.post_url,
                        raw_text=post.raw_text,
                        content_hash=post.content_hash,
                        views_count=post.views_count,
                        published_at=post.published_at,
                        is_synthetic=False,
                        processed=bool(skip_reason),
                        skip_reason=skip_reason,
                    )
                    session.add(rp)
                    session.flush()
                    added_here += 1
                    if not skip_reason:
                        new_post_ids.append(rp.id)
                        publish_stream(
                            STREAM_PIPELINE_EVENTS,
                            build_pipeline_event(
                                stage="deduplicated",
                                source_type="telegram",
                                is_synthetic=False,
                                scenario="real",
                                channel=uname,
                                verdict="PENDING",
                                status="QUEUED",
                            ),
                        )

                if ch:
                    ch.last_scraped_at = datetime.now(timezone.utc)
                    if max_post_id:
                        ch.last_post_id = max_post_id
                    ch.posts_count = (ch.posts_count or 0) + added_here
                if skipped_old:
                    logger.info("@%s: skipped %d old posts before %s (watermark=%s)", uname, skipped_old, channel_cutoff.isoformat(), max_post_id)

        # Process up to max_per_cycle freshest unprocessed posts published >= ingest_since
        with db_session() as session:
            ingest_since = get_ingest_since(session)
            unprocessed = session.scalars(
                select(RawPost)
                .where(
                    RawPost.processed.is_(False),
                    RawPost.is_synthetic.is_(False),
                    RawPost.published_at >= ingest_since,
                )
                .order_by(RawPost.published_at.desc())
                .limit(max_per_cycle * 3)
            ).all()

            selected: list[RawPost] = []
            seen_channels: set[str] = set()
            for rp in unprocessed:
                if rp.channel_username not in seen_channels:
                    selected.append(rp)
                    seen_channels.add(rp.channel_username)
                if len(selected) >= max_per_cycle:
                    break
            if len(selected) < max_per_cycle:
                for rp in unprocessed:
                    if rp not in selected:
                        selected.append(rp)
                    if len(selected) >= max_per_cycle:
                        break
            target_ids = [rp.id for rp in selected]

        for rp_id in target_ids:
            try:
                with db_session() as session:
                    rp = session.get(RawPost, rp_id)
                    if rp is None or rp.processed:
                        continue
                    related = find_related_posts(session, rp)
                    article = run_verification_pipeline(
                        session,
                        raw_text=rp.raw_text,
                        channel_username=rp.channel_username,
                        source_urls=[rp.post_url] if rp.post_url else [],
                        source_published_at=rp.published_at,
                        related_posts=related,
                        merged_post_ids=[rp.external_post_id],
                        trigger="auto",
                    )
                    rp.processed = True
                    for rel in related:
                        if not rel.processed:
                            rel.processed = True
                            rel.skip_reason = f"merged_into_article:{article.id}"
                    logger.info(
                        "Processed post %s -> Article #%s [%s / %s]",
                        rp.external_post_id,
                        article.id,
                        article.verdict,
                        article.status,
                    )
            except Exception as exc:
                logger.exception("Error processing RawPost #%s: %s", rp_id, exc)
    finally:
        _scrape_lock.release()


def handle_reverify_article(article_id: int, raw_text_override: str | None = None, trigger: str = "manual_recheck") -> None:
    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            logger.warning("Article #%s not found for reverify", article_id)
            return
        raw_text = raw_text_override or f"{article.title}\n\n{article.body_markdown}"
        src_time = article.source_published_at or article.created_at or datetime.now(timezone.utc)
        run_verification_pipeline(
            session,
            raw_text=raw_text,
            channel_username=article.source_channel,
            source_urls=article.source_urls or [],
            source_published_at=src_time,
            existing_article=article,
            merged_post_ids=article.merged_post_ids or [],
            trigger=trigger,
        )
        logger.info("Re-verified Article #%s -> [%s / %s]", article.id, article.verdict, article.status)


def collector_loop() -> None:
    """Reliable Redis Streams consumer group -> batches -> Vector -> ClickHouse."""
    ensure_consumer_group(STREAM_PIPELINE_EVENTS, GROUP_COLLECTOR)
    ensure_consumer_group(STREAM_READER_EVENTS, GROUP_COLLECTOR)
    last_claim = 0.0
    last_metrics = 0.0

    while True:
        try:
            # 1. Pipeline events batch
            pipe_msgs = read_group_messages(STREAM_PIPELINE_EVENTS, GROUP_COLLECTOR, CONSUMER_ID, count=50, block_ms=1000)
            if pipe_msgs:
                events = [p for _, p in pipe_msgs]
                try:
                    emit_pipeline_events(events)
                    for mid, _ in pipe_msgs:
                        ack_message(STREAM_PIPELINE_EVENTS, GROUP_COLLECTOR, mid)
                except Exception as exc:
                    logger.warning("Pipeline batch flush error: %s", exc)
                    for mid, payload in pipe_msgs:
                        push_dlq(STREAM_PIPELINE_EVENTS, mid, payload, str(exc))
                        ack_message(STREAM_PIPELINE_EVENTS, GROUP_COLLECTOR, mid)

            # 2. Reader events batch
            reader_msgs = read_group_messages(STREAM_READER_EVENTS, GROUP_COLLECTOR, CONSUMER_ID, count=50, block_ms=300)
            if reader_msgs:
                r_events = [p for _, p in reader_msgs]
                try:
                    emit_reader_events(r_events)
                    for mid, _ in reader_msgs:
                        ack_message(STREAM_READER_EVENTS, GROUP_COLLECTOR, mid)
                except Exception as exc:
                    logger.warning("Reader batch flush error: %s", exc)
                    for mid, payload in reader_msgs:
                        push_dlq(STREAM_READER_EVENTS, mid, payload, str(exc))
                        ack_message(STREAM_READER_EVENTS, GROUP_COLLECTOR, mid)

            now = time.time()
            # Periodic stale pending message recovery (XAUTOCLAIM)
            if now - last_claim > 45:
                last_claim = now
                for stream_name, emitter in (
                    (STREAM_PIPELINE_EVENTS, emit_pipeline_events),
                    (STREAM_READER_EVENTS, emit_reader_events),
                ):
                    stale = claim_stale_messages(stream_name, GROUP_COLLECTOR, CONSUMER_ID, min_idle_ms=60000, count=20)
                    if stale:
                        try:
                            emitter([p for _, p in stale])
                            for mid, _ in stale:
                                ack_message(stream_name, GROUP_COLLECTOR, mid)
                        except Exception as exc:
                            for mid, payload in stale:
                                push_dlq(stream_name, mid, payload, f"retry_failed:{exc}")
                                ack_message(stream_name, GROUP_COLLECTOR, mid)

            # Update Prometheus queue depth gauges
            if now - last_metrics > 15:
                last_metrics = now
                for sname, info in get_stream_stats().items():
                    QUEUE_DEPTH_GAUGE.labels(stream=sname).set(info["length"])
        except Exception as exc:
            logger.exception("Collector loop error: %s", exc)
            time.sleep(2)


def commands_loop() -> None:
    """Handles instant Admin Panel triggers (scrape_now, reverify_article)."""
    ensure_consumer_group(STREAM_COMMANDS, GROUP_COMMANDS)
    while True:
        try:
            msgs = read_group_messages(STREAM_COMMANDS, GROUP_COMMANDS, CONSUMER_ID, count=5, block_ms=2000)
            for mid, payload in msgs:
                try:
                    cmd = payload.get("command")
                    if cmd == "scrape_now":
                        run_scrape_and_verify_cycle(only_channel=payload.get("channel_username"))
                    elif cmd == "reverify_article":
                        handle_reverify_article(
                            article_id=int(payload["article_id"]),
                            raw_text_override=payload.get("raw_text"),
                            trigger=str(payload.get("trigger") or "manual_recheck"),
                        )
                    ack_message(STREAM_COMMANDS, GROUP_COMMANDS, mid)
                except Exception as exc:
                    logger.exception("Command %s failed: %s", payload, exc)
                    push_dlq(STREAM_COMMANDS, mid, payload, str(exc))
                    ack_message(STREAM_COMMANDS, GROUP_COMMANDS, mid)
        except Exception as exc:
            logger.exception("Commands loop error: %s", exc)
            time.sleep(2)


def scheduler_loop() -> None:
    """Periodic live Telegram channel scraper + agent verifier."""
    time.sleep(10)  # Let backend finish seeding initial channels
    while True:
        try:
            logger.info("Starting scheduled Telegram scrape & verification cycle")
            run_scrape_and_verify_cycle()
        except Exception as exc:
            logger.exception("Scheduled scrape cycle failed: %s", exc)
        time.sleep(max(60, settings.scrape_interval_seconds))


def main() -> None:
    init_db()
    ensure_clickhouse_schema()
    start_http_server(9101)
    logger.info("Worker Prometheus metrics listening on :9101")
    emit_service_log("worker", "INFO", "CodeFact Worker started (collector + commands + tg_scraper)")

    t_collector = threading.Thread(target=collector_loop, name="collector", daemon=True)
    t_commands = threading.Thread(target=commands_loop, name="commands", daemon=True)
    t_collector.start()
    t_commands.start()

    scheduler_loop()


if __name__ == "__main__":
    main()
