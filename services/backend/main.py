import hashlib
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, select

from backend.auth import create_access_token, verify_admin
from backend.seed import seed_initial_data
from shared.config import get_settings
from shared.db import (
    db_session,
    get_auto_approve_policy,
    get_deepseek_config,
    get_deepseek_spend,
    get_ingest_since,
    init_db,
    reset_ingest_since_now,
    set_setting,
)
from shared.models import AdminAuditLog, Article, RawPost, TelegramChannel, VerificationRun
from shared.streams import (
    STREAM_COMMANDS,
    STREAM_READER_EVENTS,
    get_generator_config,
    get_redis,
    get_stream_stats,
    publish_stream,
    set_generator_config,
)
from shared.telemetry import (
    build_pipeline_event,
    emit_pipeline_events,
    emit_reader_events,
    emit_service_log,
    fmt_ch_dt64,
    fmt_ch_hour,
    query_clickhouse_json,
)

settings = get_settings()
STATIC_DIR = Path("/app/static")


def _slugify(text: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9\u0400-\u04FF]+", "-", text.lower()).strip("-")
    base = clean[:80] if clean else "article"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _normalize_channel_username(raw: str) -> str:
    s = raw.strip()
    s = re.sub(r"^https?://(t\.me|telegram\.me)/(s/)?", "", s, flags=re.IGNORECASE)
    s = s.lstrip("@").split("/")[0].split("?")[0].strip()
    if not re.match(r"^[A-Za-z0-9_]{3,64}$", s):
        raise HTTPException(status_code=400, detail="Invalid Telegram channel username")
    return s.lower()


def _serialize_article(a: Article) -> dict[str, Any]:
    return {
        "id": a.id,
        "slug": a.slug,
        "title": a.title,
        "summary": a.summary,
        "body_markdown": a.body_markdown,
        "topic": a.topic,
        "tags": a.tags or [],
        "language": a.language,
        "source_channel": a.source_channel,
        "source_urls": a.source_urls or [],
        "merged_post_ids": a.merged_post_ids or [],
        "verdict": a.verdict,
        "status": a.status,
        "auto_approved": a.auto_approved,
        "auto_approve_reasons": a.auto_approve_reasons or [],
        "is_code_verifiable": a.is_code_verifiable,
        "claim_to_verify": a.claim_to_verify,
        "generated_code": a.generated_code,
        "code_language": a.code_language,
        "code_exit_code": a.code_exit_code,
        "code_stdout": a.code_stdout,
        "code_stderr": a.code_stderr,
        "code_exec_ms": a.code_exec_ms,
        "verdict_explanation": a.verdict_explanation,
        "fact_check_summary": a.fact_check_summary,
        "fact_check_sources": a.fact_check_sources or [],
        "factuality_score": round(float(a.factuality_score or 0.0), 3),
        "is_rumor": a.is_rumor,
        "freshness_hours": round(float(a.freshness_hours or 0.0), 2),
        "is_synthetic": a.is_synthetic,
        "views_count": a.views_count,
        "llm_tokens_used": a.llm_tokens_used,
        "llm_cost_usd": round(float(a.llm_cost_usd or 0.0), 6),
        "source_published_at": a.source_published_at.isoformat() if a.source_published_at else None,
        "published_at": a.published_at.isoformat() if a.published_at else None,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }


def _serialize_channel(ch: TelegramChannel) -> dict[str, Any]:
    return {
        "id": ch.id,
        "username": ch.username,
        "title": ch.title,
        "category": ch.category,
        "language": ch.language,
        "enabled": ch.enabled,
        "trust_weight": ch.trust_weight,
        "last_scraped_at": ch.last_scraped_at.isoformat() if ch.last_scraped_at else None,
        "last_post_id": ch.last_post_id,
        "posts_count": ch.posts_count,
        "created_at": ch.created_at.isoformat() if ch.created_at else None,
    }


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return f"{key[:4]}...{key[-4:]}"


def _audit(session: Any, actor: str, action: str, target_type: str, target_id: str, details: dict[str, Any]) -> None:
    session.add(
        AdminAuditLog(
            actor=actor,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            details=details,
        )
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with db_session() as session:
        seed_initial_data(session)
    emit_service_log("backend", "INFO", "CodeFact Backend API started")
    yield


app = FastAPI(title="CodeFact News API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =========================================================================
# Request Schemas
# =========================================================================
class LoginRequest(BaseModel):
    username: str
    password: str


class ChannelCreate(BaseModel):
    username: str
    title: str | None = None
    category: str = "general"
    language: str = "ru"
    trust_weight: float = Field(default=0.80, ge=0.1, le=1.0)
    enabled: bool = True


class ChannelUpdate(BaseModel):
    title: str | None = None
    category: str | None = None
    language: str | None = None
    trust_weight: float | None = Field(default=None, ge=0.1, le=1.0)
    enabled: bool | None = None


class ArticleCreateRequest(BaseModel):
    title: str = Field(..., min_length=4, max_length=400)
    raw_text: str = Field(..., min_length=10)
    source_channel: str = "manual_editor"
    topic: str = "general"
    run_agent_pipeline: bool = True
    publish_immediately: bool = False


class ArticleUpdateRequest(BaseModel):
    title: str | None = None
    summary: str | None = None
    body_markdown: str | None = None
    topic: str | None = None
    tags: list[str] | None = None
    verdict: str | None = None
    status: str | None = None
    is_code_verifiable: bool | None = None
    claim_to_verify: str | None = None
    generated_code: str | None = None
    verdict_explanation: str | None = None
    fact_check_summary: str | None = None
    factuality_score: float | None = Field(default=None, ge=0.0, le=1.0)
    is_rumor: bool | None = None


class PolicyUpdateRequest(BaseModel):
    enabled: bool
    max_freshness_hours: float = Field(ge=1.0, le=720.0)
    min_factuality_score: float = Field(ge=0.0, le=1.0)
    reject_rumors: bool
    auto_publish_verified: bool
    auto_publish_refuted: bool
    auto_publish_news_only: bool
    require_code_execution_if_verifiable: bool
    enable_web_fact_check: bool
    max_real_articles_per_cycle: int = Field(ge=1, le=20)


class DeepSeekSettingsRequest(BaseModel):
    api_key: str | None = None
    clear_api_key: bool = False
    model: str | None = None
    daily_budget_usd: float | None = Field(default=None, ge=0.05, le=100.0)
    total_budget_usd: float | None = Field(default=None, ge=0.10, le=500.0)
    mock_mode: bool | None = None


class GeneratorControlRequest(BaseModel):
    enabled: bool | None = None
    scenario: str | None = None
    rate_per_min: float | None = Field(default=None, ge=1.0, le=300.0)
    anomaly_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    trigger_burst_seconds: int | None = Field(default=None, ge=10, le=600)


class ReaderTrackRequest(BaseModel):
    action: str = Field(default="view")
    dwell_seconds: int = Field(default=0, ge=0, le=3600)


class SandboxTestRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=25_000)
    language: str = "python"


# =========================================================================
# Health, Metrics & Public Config
# =========================================================================
@app.get("/metrics")
def prometheus_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    checks: dict[str, Any] = {}
    try:
        with db_session() as session:
            session.scalar(select(func.count(TelegramChannel.id)))
        checks["postgres"] = "ok"
    except Exception as exc:
        checks["postgres"] = f"error: {exc}"

    try:
        get_redis().ping()
        checks["redis"] = "ok"
    except Exception as exc:
        checks["redis"] = f"error: {exc}"

    try:
        with httpx.Client(timeout=3.0) as client:
            r = client.get(f"{settings.clickhouse_url}/ping")
            checks["clickhouse"] = "ok" if r.status_code == 200 else f"http {r.status_code}"
    except Exception as exc:
        checks["clickhouse"] = f"error: {exc}"

    try:
        with httpx.Client(timeout=3.0) as client:
            r = client.get(f"{settings.sandbox_url}/health")
            checks["code_sandbox"] = "ok" if r.status_code == 200 else f"http {r.status_code}"
    except Exception as exc:
        checks["code_sandbox"] = f"error: {exc}"

    overall = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": overall, "checks": checks}


@app.get("/api/config/public")
def public_config(request: Request) -> dict[str, Any]:
    host = request.url.hostname or "localhost"
    scheme = request.url.scheme or "http"
    with db_session() as session:
        ds = get_deepseek_config(session)
    gen = get_generator_config()
    return {
        "grafana_url": f"{scheme}://{host}:{settings.grafana_public_port}",
        "deepseek_configured": bool(ds["api_key"]) and not ds["mock_mode"],
        "generator_scenario": gen.get("scenario", "normal"),
        "generator_enabled": gen.get("enabled", True),
    }


# =========================================================================
# Public News Portal Endpoints
# =========================================================================
@app.get("/api/articles")
def list_public_articles(
    verdict: str | None = None,
    channel: str | None = None,
    topic: str | None = None,
    q: str | None = None,
    source_filter: str = Query(default="all", pattern="^(all|real|synthetic)$"),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    with db_session() as session:
        stmt = select(Article).where(Article.status == "PUBLISHED")
        if verdict and verdict != "ALL":
            stmt = stmt.where(Article.verdict == verdict.upper())
        if channel:
            stmt = stmt.where(Article.source_channel == channel.lower())
        if topic:
            stmt = stmt.where(Article.topic == topic.lower())
        if source_filter == "real":
            stmt = stmt.where(Article.is_synthetic.is_(False))
        elif source_filter == "synthetic":
            stmt = stmt.where(Article.is_synthetic.is_(True))
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Article.title.ilike(like),
                    Article.summary.ilike(like),
                    Article.body_markdown.ilike(like),
                )
            )
        total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = session.scalars(
            stmt.order_by(desc(Article.published_at), desc(Article.created_at)).offset(offset).limit(limit)
        ).all()
        return {"total": int(total), "items": [_serialize_article(r) for r in rows]}


@app.get("/api/articles/{article_ref}")
def get_public_article(article_ref: str) -> dict[str, Any]:
    with db_session() as session:
        if article_ref.isdigit():
            article = session.get(Article, int(article_ref))
        else:
            article = session.scalar(select(Article).where(Article.slug == article_ref))
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        article.views_count = (article.views_count or 0) + 1
        session.flush()
        data = _serialize_article(article)

        cohort_dt = article.published_at or article.created_at or datetime.now(timezone.utc)
        ev = {
            "event_id": str(uuid.uuid4()),
            "event_time": fmt_ch_dt64(),
            "article_id": article.id,
            "channel": article.source_channel,
            "topic": article.topic,
            "verdict": article.verdict,
            "action": "view",
            "is_synthetic": 0,
            "cohort_hour": fmt_ch_hour(cohort_dt),
            "dwell_seconds": 0,
        }
        try:
            publish_stream(STREAM_READER_EVENTS, ev)
        except Exception:
            emit_reader_events([ev])
        return data


@app.post("/api/articles/{article_id}/track")
def track_reader_interaction(article_id: int, req: ReaderTrackRequest) -> dict[str, str]:
    if req.action not in {"view", "code_expand", "source_click", "dwell"}:
        raise HTTPException(status_code=400, detail="Unsupported action")
    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        cohort_dt = article.published_at or article.created_at or datetime.now(timezone.utc)
        ev = {
            "event_id": str(uuid.uuid4()),
            "event_time": fmt_ch_dt64(),
            "article_id": article.id,
            "channel": article.source_channel,
            "topic": article.topic,
            "verdict": article.verdict,
            "action": req.action,
            "is_synthetic": 0,
            "cohort_hour": fmt_ch_hour(cohort_dt),
            "dwell_seconds": req.dwell_seconds,
        }
    try:
        publish_stream(STREAM_READER_EVENTS, ev)
    except Exception:
        emit_reader_events([ev])
    return {"status": "tracked"}


@app.get("/api/stats/summary")
def get_public_stats() -> dict[str, Any]:
    with db_session() as session:
        pub_total = session.scalar(select(func.count(Article.id)).where(Article.status == "PUBLISHED")) or 0
        verified = session.scalar(
            select(func.count(Article.id)).where(Article.status == "PUBLISHED", Article.verdict == "VERIFIED")
        ) or 0
        refuted = session.scalar(
            select(func.count(Article.id)).where(Article.status == "PUBLISHED", Article.verdict == "REFUTED")
        ) or 0
        news_only = session.scalar(
            select(func.count(Article.id)).where(Article.status == "PUBLISHED", Article.verdict == "NEWS_ONLY")
        ) or 0
        pending = session.scalar(select(func.count(Article.id)).where(Article.status == "PENDING_REVIEW")) or 0
        channels_active = session.scalar(
            select(func.count(TelegramChannel.id)).where(TelegramChannel.enabled.is_(True))
        ) or 0
        real_published = session.scalar(
            select(func.count(Article.id)).where(Article.status == "PUBLISHED", Article.is_synthetic.is_(False))
        ) or 0
        channels_list = session.scalars(select(TelegramChannel).order_by(TelegramChannel.username)).all()

    ch_stats: dict[str, Any] = {
        "pipeline_events_24h": 0,
        "reader_events_24h": 0,
        "funnel": [],
        "top_channels": [],
        "z_score": 0.0,
    }
    try:
        rows = query_clickhouse_json(
            "SELECT count() AS cnt FROM codefact_analytics.pipeline_events WHERE event_time >= now() - INTERVAL 24 HOUR"
        )
        if rows:
            ch_stats["pipeline_events_24h"] = int(rows[0].get("cnt", 0))
        r_rows = query_clickhouse_json(
            "SELECT count() AS cnt FROM codefact_analytics.reader_events WHERE event_time >= now() - INTERVAL 24 HOUR"
        )
        if r_rows:
            ch_stats["reader_events_24h"] = int(r_rows[0].get("cnt", 0))
        ch_stats["funnel"] = query_clickhouse_json(
            "SELECT stage, count() AS cnt FROM codefact_analytics.pipeline_events "
            "WHERE event_time >= now() - INTERVAL 24 HOUR "
            "AND stage IN ('ingested','deduplicated','fact_checked','code_tested','published') "
            "GROUP BY stage"
        )
        ch_stats["top_channels"] = query_clickhouse_json(
            "SELECT channel, countIf(stage='ingested') AS ingested, countIf(stage='published') AS published, "
            "round(avgIf(factuality_score, factuality_score > 0), 2) AS avg_factuality "
            "FROM codefact_analytics.pipeline_events WHERE event_time >= now() - INTERVAL 24 HOUR "
            "GROUP BY channel ORDER BY ingested DESC LIMIT 8"
        )
        z_rows = query_clickhouse_json(
            "WITH per_min AS (SELECT toStartOfMinute(event_time) AS m, count() AS cnt "
            "FROM codefact_analytics.pipeline_events WHERE event_time >= now() - INTERVAL 60 MINUTE GROUP BY m), "
            "stats AS (SELECT avg(cnt) AS mu, stddevPop(cnt) AS sigma FROM per_min), "
            "latest AS (SELECT avg(cnt) AS cur FROM per_min WHERE m >= now() - INTERVAL 5 MINUTE) "
            "SELECT round((latest.cur - stats.mu) / greatest(stats.sigma, 1.0), 2) AS z_score FROM latest CROSS JOIN stats"
        )
        if z_rows and z_rows[0].get("z_score") is not None:
            ch_stats["z_score"] = float(z_rows[0]["z_score"])
    except Exception:
        pass

    return {
        "articles": {
            "published": int(pub_total),
            "real_published": int(real_published),
            "verified": int(verified),
            "refuted": int(refuted),
            "news_only": int(news_only),
            "pending_review": int(pending),
        },
        "channels_active": int(channels_active),
        "channels": [_serialize_channel(c) for c in channels_list],
        "streams": get_stream_stats(),
        "generator": get_generator_config(),
        "clickhouse": ch_stats,
    }


# =========================================================================
# Admin Auth
# =========================================================================
@app.post("/api/admin/login")
def admin_login(req: LoginRequest) -> dict[str, Any]:
    if req.username != settings.admin_username or req.password != settings.admin_password:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    token = create_access_token(req.username)
    return {"access_token": token, "token_type": "bearer", "username": req.username}


@app.get("/api/admin/me")
def admin_me(admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    return {"username": admin["sub"], "role": admin["role"]}


# =========================================================================
# Admin: Articles Management & Editor
# =========================================================================
@app.get("/api/admin/articles")
def admin_list_articles(
    status_filter: str | None = Query(default=None, alias="status"),
    verdict: str | None = None,
    source_filter: str = Query(default="all", pattern="^(all|real|synthetic)$"),
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: dict[str, Any] = Depends(verify_admin),
) -> dict[str, Any]:
    with db_session() as session:
        stmt = select(Article)
        if status_filter and status_filter != "ALL":
            stmt = stmt.where(Article.status == status_filter.upper())
        if verdict and verdict != "ALL":
            stmt = stmt.where(Article.verdict == verdict.upper())
        if source_filter == "real":
            stmt = stmt.where(Article.is_synthetic.is_(False))
        elif source_filter == "synthetic":
            stmt = stmt.where(Article.is_synthetic.is_(True))
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(Article.title.ilike(like), Article.summary.ilike(like)))
        total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = session.scalars(stmt.order_by(desc(Article.created_at)).offset(offset).limit(limit)).all()
        return {"total": int(total), "items": [_serialize_article(r) for r in rows]}


@app.post("/api/admin/articles")
def admin_create_article(req: ArticleCreateRequest, admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    with db_session() as session:
        article = Article(
            slug=_slugify(req.title),
            title=req.title.strip(),
            summary=req.raw_text[:280].strip(),
            body_markdown=req.raw_text.strip(),
            topic=req.topic.lower(),
            tags=[req.topic.lower(), "manual"],
            source_channel=req.source_channel.lower(),
            source_urls=[],
            verdict="NEWS_ONLY",
            status="PUBLISHED" if req.publish_immediately and not req.run_agent_pipeline else "PENDING_REVIEW",
            auto_approved=False,
            is_synthetic=False,
            source_published_at=now,
            published_at=now if (req.publish_immediately and not req.run_agent_pipeline) else None,
        )
        session.add(article)
        session.flush()
        _audit(session, admin["sub"], "create_article", "article", str(article.id), {"run_agent": req.run_agent_pipeline})
        aid = article.id
        data = _serialize_article(article)

    if req.run_agent_pipeline:
        publish_stream(
            STREAM_COMMANDS,
            {"command": "reverify_article", "article_id": aid, "raw_text": req.raw_text, "trigger": "manual_create"},
        )
    return data


@app.patch("/api/admin/articles/{article_id}")
def admin_update_article(
    article_id: int,
    req: ArticleUpdateRequest,
    admin: dict[str, Any] = Depends(verify_admin),
) -> dict[str, Any]:
    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")

        updates = req.model_dump(exclude_unset=True)
        for field, value in updates.items():
            if field in {"verdict", "status"} and isinstance(value, str):
                value = value.upper()
            setattr(article, field, value)
        if updates.get("status", "").upper() == "PUBLISHED" and article.published_at is None:
            article.published_at = datetime.now(timezone.utc)
        article.updated_at = datetime.now(timezone.utc)
        session.flush()
        _audit(session, admin["sub"], "edit_article", "article", str(article.id), {"fields": list(updates.keys())})
        return _serialize_article(article)


@app.post("/api/admin/articles/{article_id}/approve")
def admin_approve_article(article_id: int, admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        article.status = "PUBLISHED"
        if article.published_at is None:
            article.published_at = datetime.now(timezone.utc)
        article.updated_at = datetime.now(timezone.utc)
        session.flush()
        _audit(session, admin["sub"], "approve_article", "article", str(article.id), {"verdict": article.verdict})
        ev = build_pipeline_event(
            stage="published",
            source_type="manual" if article.source_channel == "manual_editor" else "telegram",
            is_synthetic=article.is_synthetic,
            scenario="real" if not article.is_synthetic else "normal",
            channel=article.source_channel,
            topic=article.topic,
            verdict=article.verdict,
            status="PUBLISHED",
            is_code_verifiable=article.is_code_verifiable,
            code_exit_code=article.code_exit_code or 0,
            code_exec_ms=article.code_exec_ms or 0,
            factuality_score=article.factuality_score,
            is_rumor=article.is_rumor,
            freshness_hours=article.freshness_hours,
            article_id=article.id,
        )
        data = _serialize_article(article)
    emit_pipeline_events([ev])
    return data


@app.post("/api/admin/articles/{article_id}/reject")
def admin_reject_article(article_id: int, admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        article.status = "REJECTED"
        article.updated_at = datetime.now(timezone.utc)
        session.flush()
        _audit(session, admin["sub"], "reject_article", "article", str(article.id), {})
        return _serialize_article(article)


@app.post("/api/admin/articles/{article_id}/run-code")
def admin_run_article_code(
    article_id: int,
    req: SandboxTestRequest | None = None,
    admin: dict[str, Any] = Depends(verify_admin),
) -> dict[str, Any]:
    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        code = (req.code if req and req.code else article.generated_code) or ""
        if not code.strip():
            raise HTTPException(status_code=400, detail="No verification code provided")
        lang = (req.language if req else article.code_language) or "python"

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{settings.sandbox_url}/execute",
                json={"code": code, "language": lang, "timeout_seconds": 8.0},
            )
            resp.raise_for_status()
            res = resp.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sandbox execution failed: {exc}")

    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        article.generated_code = code
        article.code_language = lang
        article.is_code_verifiable = True
        article.code_exit_code = res["exit_code"]
        article.code_stdout = res["stdout"]
        article.code_stderr = res["stderr"]
        article.code_exec_ms = res["exec_ms"]
        article.updated_at = datetime.now(timezone.utc)
        session.flush()
        _audit(session, admin["sub"], "run_sandbox_code", "article", str(article.id), {"exit_code": res["exit_code"]})
        return {"sandbox": res, "article": _serialize_article(article)}


@app.post("/api/admin/articles/{article_id}/reverify")
def admin_reverify_article(article_id: int, admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        _audit(session, admin["sub"], "reverify_article", "article", str(article.id), {})
    msg_id = publish_stream(
        STREAM_COMMANDS,
        {"command": "reverify_article", "article_id": article_id, "trigger": "manual_recheck"},
    )
    return {"status": "queued", "article_id": article_id, "command_id": msg_id}


@app.delete("/api/admin/articles/{article_id}")
def admin_delete_article(article_id: int, admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, str]:
    with db_session() as session:
        article = session.get(Article, article_id)
        if article is None:
            raise HTTPException(status_code=404, detail="Article not found")
        session.delete(article)
        _audit(session, admin["sub"], "delete_article", "article", str(article_id), {})
    return {"status": "deleted"}


# =========================================================================
# Admin: Telegram Channels Management
# =========================================================================
@app.get("/api/admin/channels")
def admin_list_channels(_admin: dict[str, Any] = Depends(verify_admin)) -> list[dict[str, Any]]:
    with db_session() as session:
        rows = session.scalars(select(TelegramChannel).order_by(TelegramChannel.id)).all()
        return [_serialize_channel(r) for r in rows]


@app.post("/api/admin/channels")
def admin_add_channel(req: ChannelCreate, admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    username = _normalize_channel_username(req.username)
    with db_session() as session:
        existing = session.scalar(select(TelegramChannel).where(TelegramChannel.username == username))
        if existing:
            raise HTTPException(status_code=409, detail=f"Channel @{username} already exists")
        ch = TelegramChannel(
            username=username,
            title=(req.title or f"@{username}").strip(),
            category=req.category.lower(),
            language=req.language.lower(),
            trust_weight=req.trust_weight,
            enabled=req.enabled,
        )
        session.add(ch)
        session.flush()
        _audit(session, admin["sub"], "add_channel", "channel", str(ch.id), {"username": username})
        return _serialize_channel(ch)


@app.patch("/api/admin/channels/{channel_id}")
def admin_update_channel(
    channel_id: int,
    req: ChannelUpdate,
    admin: dict[str, Any] = Depends(verify_admin),
) -> dict[str, Any]:
    with db_session() as session:
        ch = session.get(TelegramChannel, channel_id)
        if ch is None:
            raise HTTPException(status_code=404, detail="Channel not found")
        for field, value in req.model_dump(exclude_unset=True).items():
            setattr(ch, field, value)
        session.flush()
        _audit(session, admin["sub"], "update_channel", "channel", str(ch.id), req.model_dump(exclude_unset=True))
        return _serialize_channel(ch)


@app.delete("/api/admin/channels/{channel_id}")
def admin_delete_channel(channel_id: int, admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, str]:
    with db_session() as session:
        ch = session.get(TelegramChannel, channel_id)
        if ch is None:
            raise HTTPException(status_code=404, detail="Channel not found")
        uname = ch.username
        session.delete(ch)
        _audit(session, admin["sub"], "delete_channel", "channel", str(channel_id), {"username": uname})
    return {"status": "deleted"}


@app.post("/api/admin/channels/scrape-now")
def admin_scrape_now(
    channel_username: str | None = None,
    admin: dict[str, Any] = Depends(verify_admin),
) -> dict[str, Any]:
    cmd: dict[str, Any] = {"command": "scrape_now"}
    if channel_username:
        cmd["channel_username"] = _normalize_channel_username(channel_username)
    msg_id = publish_stream(STREAM_COMMANDS, cmd)
    with db_session() as session:
        _audit(session, admin["sub"], "trigger_scrape", "channel", channel_username or "all", {})
    return {"status": "queued", "command_id": msg_id}


# =========================================================================
# Admin: Settings (Auto-Approve Policy, DeepSeek API & Budget, Data Generator)
# =========================================================================
@app.get("/api/admin/settings")
def admin_get_settings(_admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    with db_session() as session:
        policy = get_auto_approve_policy(session)
        ds = get_deepseek_config(session)
        spend = get_deepseek_spend(session)
        ingest_since = get_ingest_since(session)
    return {
        "policy": policy,
        "ingest_since": ingest_since.isoformat(),
        "deepseek": {
            "has_api_key": bool(ds["api_key"]),
            "api_key_masked": _mask_key(ds["api_key"]),
            "base_url": ds["base_url"],
            "model": ds["model"],
            "daily_budget_usd": ds["daily_budget_usd"],
            "total_budget_usd": ds["total_budget_usd"],
            "mock_mode": ds["mock_mode"],
            "spend": spend,
        },
        "generator": get_generator_config(),
    }


@app.post("/api/admin/settings/reset-cutoff")
def admin_reset_ingest_cutoff(admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    with db_session() as session:
        new_since = reset_ingest_since_now(session)
        stale = session.scalars(
            select(RawPost).where(RawPost.processed.is_(False), RawPost.is_synthetic.is_(False))
        ).all()
        for rp in stale:
            rp.processed = True
            rp.skip_reason = "skipped_by_cutoff_reset"
        _audit(
            session,
            admin["sub"],
            "reset_ingest_cutoff",
            "settings",
            "ingest_cutoff",
            {"since": new_since.isoformat(), "skipped_backlog": len(stale)},
        )
    return {"status": "updated", "ingest_since": new_since.isoformat(), "skipped_backlog": len(stale)}


@app.put("/api/admin/settings/policy")
def admin_update_policy(req: PolicyUpdateRequest, admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    data = req.model_dump()
    with db_session() as session:
        set_setting(session, "auto_approve_policy", data)
        _audit(session, admin["sub"], "update_policy", "settings", "auto_approve_policy", data)
    return {"status": "updated", "policy": data}


@app.put("/api/admin/settings/deepseek")
def admin_update_deepseek(
    req: DeepSeekSettingsRequest,
    admin: dict[str, Any] = Depends(verify_admin),
) -> dict[str, Any]:
    with db_session() as session:
        cur = get_deepseek_config(session)
        if req.clear_api_key:
            cur["api_key"] = ""
        elif req.api_key is not None and req.api_key.strip():
            cur["api_key"] = req.api_key.strip()
        if req.model is not None and req.model.strip():
            cur["model"] = req.model.strip()
        if req.daily_budget_usd is not None:
            cur["daily_budget_usd"] = req.daily_budget_usd
        if req.total_budget_usd is not None:
            cur["total_budget_usd"] = req.total_budget_usd
        if req.mock_mode is not None:
            cur["mock_mode"] = req.mock_mode
        set_setting(session, "deepseek_config", cur)
        _audit(
            session,
            admin["sub"],
            "update_deepseek_settings",
            "settings",
            "deepseek_config",
            {"model": cur["model"], "mock_mode": cur["mock_mode"], "key_updated": bool(req.api_key or req.clear_api_key)},
        )
        spend = get_deepseek_spend(session)
    return {
        "status": "updated",
        "deepseek": {
            "has_api_key": bool(cur["api_key"]),
            "api_key_masked": _mask_key(cur["api_key"]),
            "model": cur["model"],
            "daily_budget_usd": cur["daily_budget_usd"],
            "total_budget_usd": cur["total_budget_usd"],
            "mock_mode": cur["mock_mode"],
            "spend": spend,
        },
    }


@app.put("/api/admin/generator")
def admin_control_generator(
    req: GeneratorControlRequest,
    admin: dict[str, Any] = Depends(verify_admin),
) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    if req.enabled is not None:
        patch["enabled"] = req.enabled
    if req.scenario is not None:
        if req.scenario not in {"normal", "peak", "anomaly"}:
            raise HTTPException(status_code=400, detail="Scenario must be normal, peak, or anomaly")
        patch["scenario"] = req.scenario
    if req.rate_per_min is not None:
        patch["rate_per_min"] = req.rate_per_min
    if req.anomaly_rate is not None:
        patch["anomaly_rate"] = req.anomaly_rate
    if req.trigger_burst_seconds is not None:
        patch["burst_until"] = time.time() + req.trigger_burst_seconds
        patch["scenario"] = "anomaly"
    updated = set_generator_config(patch)
    with db_session() as session:
        _audit(session, admin["sub"], "update_generator", "generator", "state", patch)
    return {"status": "updated", "generator": updated}


@app.get("/api/admin/pipeline/status")
def admin_pipeline_status(_admin: dict[str, Any] = Depends(verify_admin)) -> dict[str, Any]:
    with db_session() as session:
        recent_runs = session.scalars(
            select(VerificationRun).order_by(desc(VerificationRun.created_at)).limit(20)
        ).all()
        recent_audits = session.scalars(
            select(AdminAuditLog).order_by(desc(AdminAuditLog.created_at)).limit(20)
        ).all()
        raw_total = session.scalar(select(func.count(RawPost.id))) or 0
        raw_unprocessed = session.scalar(select(func.count(RawPost.id)).where(RawPost.processed.is_(False))) or 0

    ch_tables: dict[str, int] = {}
    for tbl in ("pipeline_events", "reader_events", "service_logs"):
        try:
            r = query_clickhouse_json(f"SELECT count() AS cnt FROM codefact_analytics.{tbl}")
            ch_tables[tbl] = int(r[0]["cnt"]) if r else 0
        except Exception:
            ch_tables[tbl] = -1

    return {
        "streams": get_stream_stats(),
        "generator": get_generator_config(),
        "raw_posts": {"total": int(raw_total), "unprocessed": int(raw_unprocessed)},
        "clickhouse_rows": ch_tables,
        "recent_runs": [
            {
                "id": r.id,
                "article_id": r.article_id,
                "trigger": r.trigger,
                "verdict": r.verdict,
                "factuality_score": r.factuality_score,
                "is_rumor": r.is_rumor,
                "code_executed": r.code_executed,
                "code_exit_code": r.code_exit_code,
                "code_exec_ms": r.code_exec_ms,
                "tokens": (r.prompt_tokens or 0) + (r.completion_tokens or 0),
                "cost_usd": round(float(r.cost_usd or 0.0), 6),
                "duration_ms": r.duration_ms,
                "used_mock": r.used_mock,
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in recent_runs
        ],
        "audit_logs": [
            {
                "id": a.id,
                "actor": a.actor,
                "action": a.action,
                "target_type": a.target_type,
                "target_id": a.target_id,
                "details": a.details,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in recent_audits
        ],
    }


# =========================================================================
# Static SPA Hosting (React + Vite build in /app/static)
# =========================================================================
if STATIC_DIR.exists() and (STATIC_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(STATIC_DIR / "assets")), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str) -> Response:
    if full_path.startswith("api/") or full_path == "metrics":
        raise HTTPException(status_code=404, detail="Not found")
    if STATIC_DIR.exists():
        candidate = STATIC_DIR / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        index_file = STATIC_DIR / "index.html"
        if index_file.is_file():
            return FileResponse(str(index_file))
    return Response(content="CodeFact News API is running. Frontend assets not built yet.", media_type="text/plain")
