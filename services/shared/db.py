from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Generator

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from shared.config import get_settings
from shared.models import AppSetting, Base, VerificationRun

_settings = get_settings()

engine = create_engine(
    _settings.database_url,
    pool_pre_ping=True,
    pool_size=6,
    max_overflow=6,
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

DEFAULT_AUTO_APPROVE_POLICY: dict[str, Any] = {
    "enabled": True,
    "max_freshness_hours": 48.0,
    "min_factuality_score": 0.65,
    "reject_rumors": True,
    "auto_publish_verified": True,
    "auto_publish_refuted": True,
    "auto_publish_news_only": True,
    "require_code_execution_if_verifiable": True,
    "enable_web_fact_check": True,
    "max_real_articles_per_cycle": 4,
}


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


@contextmanager
def db_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_setting(session: Session, key: str, default: Any = None) -> Any:
    row = session.get(AppSetting, key)
    return row.value if row is not None else default


def set_setting(session: Session, key: str, value: Any) -> None:
    row = session.get(AppSetting, key)
    now = datetime.now(timezone.utc)
    if row is None:
        session.add(AppSetting(key=key, value=value, updated_at=now))
    else:
        row.value = value
        row.updated_at = now
    session.flush()


def get_auto_approve_policy(session: Session) -> dict[str, Any]:
    stored = get_setting(session, "auto_approve_policy", {}) or {}
    merged = dict(DEFAULT_AUTO_APPROVE_POLICY)
    merged.update(stored)
    return merged


def get_ingest_since(session: Session) -> datetime:
    """UTC timestamp cutoff: posts published before this moment are ignored (only new posts)."""
    stored = get_setting(session, "ingest_cutoff", None)
    if isinstance(stored, dict) and stored.get("since"):
        try:
            return datetime.fromisoformat(str(stored["since"]).replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            pass
    now = datetime.now(timezone.utc)
    set_setting(session, "ingest_cutoff", {"since": now.isoformat()})
    return now


def reset_ingest_since_now(session: Session) -> datetime:
    now = datetime.now(timezone.utc)
    set_setting(session, "ingest_cutoff", {"since": now.isoformat()})
    return now


def get_deepseek_config(session: Session) -> dict[str, Any]:
    stored = get_setting(session, "deepseek_config", {}) or {}
    api_key = (stored.get("api_key") or _settings.deepseek_api_key or "").strip()
    return {
        "api_key": api_key,
        "base_url": (stored.get("base_url") or _settings.deepseek_base_url).rstrip("/"),
        "model": stored.get("model") or _settings.deepseek_model,
        "daily_budget_usd": float(stored.get("daily_budget_usd", _settings.deepseek_daily_budget_usd)),
        "total_budget_usd": float(stored.get("total_budget_usd", _settings.deepseek_total_budget_usd)),
        "mock_mode": bool(stored.get("mock_mode", False)),
    }


def get_deepseek_spend(session: Session) -> dict[str, Any]:
    since_24h = datetime.now(timezone.utc) - timedelta(hours=24)
    total_cost = session.scalar(
        select(func.coalesce(func.sum(VerificationRun.cost_usd), 0.0)).where(VerificationRun.used_mock.is_(False))
    )
    daily_cost = session.scalar(
        select(func.coalesce(func.sum(VerificationRun.cost_usd), 0.0)).where(
            VerificationRun.used_mock.is_(False),
            VerificationRun.created_at >= since_24h,
        )
    )
    total_tokens = session.scalar(
        select(
            func.coalesce(func.sum(VerificationRun.prompt_tokens + VerificationRun.completion_tokens), 0)
        ).where(VerificationRun.used_mock.is_(False))
    )
    total_runs = session.scalar(
        select(func.count(VerificationRun.id)).where(VerificationRun.used_mock.is_(False))
    )
    return {
        "daily_cost_usd": round(float(daily_cost or 0.0), 6),
        "total_cost_usd": round(float(total_cost or 0.0), 6),
        "total_tokens": int(total_tokens or 0),
        "total_llm_runs": int(total_runs or 0),
    }
