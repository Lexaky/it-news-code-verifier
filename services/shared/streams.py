import json
import time
from typing import Any

import redis

from shared.config import get_settings

STREAM_RAW_NEWS = "stream:raw_news"
STREAM_PIPELINE_EVENTS = "stream:pipeline_events"
STREAM_READER_EVENTS = "stream:reader_events"
STREAM_COMMANDS = "stream:commands"
STREAM_DLQ = "stream:dlq"

GENERATOR_STATE_KEY = "codefact:generator:config"

_redis_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=10,
            retry_on_timeout=True,
        )
    return _redis_client


def publish_stream(stream_name: str, payload: dict[str, Any], maxlen: int = 10000) -> str:
    r = get_redis()
    data = {"payload": json.dumps(payload, ensure_ascii=False, default=str), "ts": str(time.time())}
    return r.xadd(stream_name, data, maxlen=maxlen, approximate=True)


def ensure_consumer_group(stream_name: str, group_name: str) -> None:
    r = get_redis()
    try:
        r.xgroup_create(stream_name, group_name, id="0", mkstream=True)
    except redis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def read_group_messages(
    stream_name: str,
    group_name: str,
    consumer_name: str,
    count: int = 20,
    block_ms: int = 2000,
) -> list[tuple[str, dict[str, Any]]]:
    r = get_redis()
    resp = r.xreadgroup(
        groupname=group_name,
        consumername=consumer_name,
        streams={stream_name: ">"},
        count=count,
        block=block_ms,
    )
    items: list[tuple[str, dict[str, Any]]] = []
    if not resp:
        return items
    for _stream, entries in resp:
        for msg_id, fields in entries:
            raw = fields.get("payload", "{}")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            items.append((msg_id, parsed))
    return items


def ack_message(stream_name: str, group_name: str, msg_id: str) -> None:
    get_redis().xack(stream_name, group_name, msg_id)


def claim_stale_messages(
    stream_name: str,
    group_name: str,
    consumer_name: str,
    min_idle_ms: int = 60000,
    count: int = 10,
) -> list[tuple[str, dict[str, Any]]]:
    r = get_redis()
    try:
        res = r.xautoclaim(stream_name, group_name, consumer_name, min_idle_ms, start_id="0-0", count=count)
    except redis.ResponseError:
        return []
    claimed = res[1] if len(res) >= 2 else []
    items: list[tuple[str, dict[str, Any]]] = []
    for msg_id, fields in claimed:
        raw = fields.get("payload", "{}")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        items.append((msg_id, parsed))
    return items


def push_dlq(source_stream: str, msg_id: str, payload: dict[str, Any], error: str) -> None:
    publish_stream(
        STREAM_DLQ,
        {
            "source_stream": source_stream,
            "original_id": msg_id,
            "error": error[:1000],
            "payload": payload,
        },
        maxlen=2000,
    )


def get_stream_stats() -> dict[str, Any]:
    r = get_redis()
    stats: dict[str, Any] = {}
    for name in (STREAM_RAW_NEWS, STREAM_PIPELINE_EVENTS, STREAM_READER_EVENTS, STREAM_COMMANDS, STREAM_DLQ):
        try:
            length = r.xlen(name)
        except Exception:
            length = 0
        stats[name] = {"length": length}
    return stats


def get_generator_config() -> dict[str, Any]:
    settings = get_settings()
    default = {
        "enabled": True,
        "scenario": settings.generator_default_scenario,
        "rate_per_min": settings.generator_base_rate_per_min,
        "anomaly_rate": 0.04,
        "burst_until": 0.0,
    }
    raw = get_redis().get(GENERATOR_STATE_KEY)
    if not raw:
        return default
    try:
        parsed = json.loads(raw)
        default.update(parsed)
    except Exception:
        pass
    return default


def set_generator_config(patch: dict[str, Any]) -> dict[str, Any]:
    cfg = get_generator_config()
    cfg.update(patch)
    get_redis().set(GENERATOR_STATE_KEY, json.dumps(cfg))
    return cfg
