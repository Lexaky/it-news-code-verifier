from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class TelegramChannel(Base):
    __tablename__ = "telegram_channels"

    id = Column(Integer, primary_key=True)
    username = Column(String(100), unique=True, nullable=False)
    title = Column(String(200), nullable=False)
    category = Column(String(64), nullable=False, default="general")
    language = Column(String(16), nullable=False, default="ru")
    enabled = Column(Boolean, nullable=False, default=True)
    trust_weight = Column(Float, nullable=False, default=0.80)
    last_scraped_at = Column(DateTime(timezone=True))
    last_post_id = Column(String(120))
    posts_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class RawPost(Base):
    __tablename__ = "raw_posts"

    id = Column(Integer, primary_key=True)
    channel_id = Column(Integer, ForeignKey("telegram_channels.id", ondelete="SET NULL"))
    channel_username = Column(String(100), nullable=False)
    external_post_id = Column(String(140), unique=True, nullable=False)
    post_url = Column(Text)
    raw_text = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False)
    views_count = Column(Integer, nullable=False, default=0)
    published_at = Column(DateTime(timezone=True), nullable=False)
    scraped_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    is_synthetic = Column(Boolean, nullable=False, default=False)
    cluster_id = Column(String(64))
    processed = Column(Boolean, nullable=False, default=False)
    skip_reason = Column(String(160))


class Article(Base):
    __tablename__ = "articles"

    id = Column(Integer, primary_key=True)
    slug = Column(String(240), unique=True, nullable=False)
    title = Column(String(400), nullable=False)
    summary = Column(Text, nullable=False)
    body_markdown = Column(Text, nullable=False)
    topic = Column(String(64), nullable=False, default="general")
    tags = Column(JSONB, nullable=False, default=list)
    language = Column(String(16), nullable=False, default="ru")
    source_channel = Column(String(100), nullable=False)
    source_urls = Column(JSONB, nullable=False, default=list)
    merged_post_ids = Column(JSONB, nullable=False, default=list)

    verdict = Column(String(32), nullable=False, default="NEWS_ONLY")
    status = Column(String(32), nullable=False, default="PENDING_REVIEW")
    auto_approved = Column(Boolean, nullable=False, default=False)
    auto_approve_reasons = Column(JSONB, nullable=False, default=list)

    is_code_verifiable = Column(Boolean, nullable=False, default=False)
    claim_to_verify = Column(Text)
    generated_code = Column(Text)
    code_language = Column(String(32), nullable=False, default="python")
    code_exit_code = Column(Integer)
    code_stdout = Column(Text)
    code_stderr = Column(Text)
    code_exec_ms = Column(Integer)
    verdict_explanation = Column(Text)

    fact_check_summary = Column(Text)
    fact_check_sources = Column(JSONB, nullable=False, default=list)
    factuality_score = Column(Float, nullable=False, default=0.0)
    is_rumor = Column(Boolean, nullable=False, default=False)
    freshness_hours = Column(Float, nullable=False, default=0.0)

    is_synthetic = Column(Boolean, nullable=False, default=False)
    views_count = Column(Integer, nullable=False, default=0)
    llm_tokens_used = Column(Integer, nullable=False, default=0)
    llm_cost_usd = Column(Float, nullable=False, default=0.0)

    source_published_at = Column(DateTime(timezone=True))
    published_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class VerificationRun(Base):
    __tablename__ = "verification_runs"

    id = Column(Integer, primary_key=True)
    article_id = Column(Integer, ForeignKey("articles.id", ondelete="CASCADE"))
    trigger = Column(String(32), nullable=False, default="auto")
    verdict = Column(String(32))
    factuality_score = Column(Float)
    is_rumor = Column(Boolean)
    code_executed = Column(Boolean, nullable=False, default=False)
    code_exit_code = Column(Integer)
    code_exec_ms = Column(Integer)
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    cost_usd = Column(Float, nullable=False, default=0.0)
    duration_ms = Column(Integer, nullable=False, default=0)
    used_mock = Column(Boolean, nullable=False, default=False)
    error_message = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String(100), primary_key=True)
    value = Column(JSONB, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id = Column(Integer, primary_key=True)
    actor = Column(String(64), nullable=False)
    action = Column(String(64), nullable=False)
    target_type = Column(String(64))
    target_id = Column(String(64))
    details = Column(JSONB, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
