"""Relational schema.

Raw data (``videos``, ``transcript_segments``, ``comments``) is stored once per video and never
modified by analysis. Every analysis run writes its own processed rows (``comment_analyses``,
``aspects``, ``aspect_mentions``, ``comment_clusters``, ``evidence``, ``conflicts``,
``summaries``) keyed by ``analysis_id``, so re-running with different settings never destroys
earlier results or the original comments.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow


def _ts(nullable: bool = True) -> Any:
    return mapped_column(DateTime(timezone=True), nullable=nullable)


# --------------------------------------------------------------------------------------------
# Raw source data
# --------------------------------------------------------------------------------------------


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    title: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    channel_id: Mapped[str | None] = mapped_column(String(64))
    channel_title: Mapped[str | None] = mapped_column(String(255))
    published_at: Mapped[datetime | None] = _ts()
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    view_count: Mapped[int | None] = mapped_column(BigInteger)
    like_count: Mapped[int | None] = mapped_column(BigInteger)
    comment_count: Mapped[int | None] = mapped_column(BigInteger)
    default_language: Mapped[str | None] = mapped_column(String(16))
    default_audio_language: Mapped[str | None] = mapped_column(String(16))
    tags: Mapped[list[Any]] = mapped_column(default=list)
    category_id: Mapped[str | None] = mapped_column(String(8))
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    has_paid_product_placement: Mapped[bool | None] = mapped_column(Boolean)
    metadata_fetched_at: Mapped[datetime | None] = _ts()

    comments_status: Mapped[str] = mapped_column(String(32), default="not_fetched")
    comments_fetched_at: Mapped[datetime | None] = _ts()
    comments_total_fetched: Mapped[int] = mapped_column(Integer, default=0)
    comments_note: Mapped[str | None] = mapped_column(Text)

    transcript_status: Mapped[str] = mapped_column(String(32), default="not_fetched")
    transcript_fetched_at: Mapped[datetime | None] = _ts()
    transcript_provider: Mapped[str | None] = mapped_column(String(32))
    transcript_language: Mapped[str | None] = mapped_column(String(16))
    transcript_is_generated: Mapped[bool | None] = mapped_column(Boolean)
    transcript_note: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="TranscriptSegment.segment_index")


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (UniqueConstraint("video_id", "segment_index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    segment_index: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[float] = mapped_column(Float)
    end_time: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(16))
    is_generated: Mapped[bool | None] = mapped_column(Boolean)
    provider: Mapped[str | None] = mapped_column(String(32))

    video: Mapped[Video] = relationship(back_populates="segments")


class Comment(Base):
    """A raw YouTube comment or reply. Author display names are never stored; the channel id is
    salted and hashed so repeated authors can be detected without keeping an identifier."""

    __tablename__ = "comments"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[str | None] = mapped_column(String(128), index=True)
    text: Mapped[str] = mapped_column(Text)
    author_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    like_count: Mapped[int] = mapped_column(Integer, default=0)
    reply_count: Mapped[int] = mapped_column(Integer, default=0)
    published_at: Mapped[datetime | None] = _ts()
    updated_at_yt: Mapped[datetime | None] = _ts()
    is_reply: Mapped[bool] = mapped_column(Boolean, default=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --------------------------------------------------------------------------------------------
# Jobs and analyses
# --------------------------------------------------------------------------------------------


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    config_hash: Mapped[str] = mapped_column(String(32), index=True)
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(default=dict)
    product_hint: Mapped[str | None] = mapped_column(String(255))
    needs_product_confirmation: Mapped[bool] = mapped_column(Boolean, default=False)
    stats: Mapped[dict[str, Any]] = mapped_column(default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(default=dict)
    limitations: Mapped[list[Any]] = mapped_column(default=list)
    content_language: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = _ts()


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(16), index=True)
    analysis_id: Mapped[str | None] = mapped_column(ForeignKey("analyses.id", ondelete="SET NULL"))
    job_type: Mapped[str] = mapped_column(String(16), default="analyze")
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    stage: Mapped[str | None] = mapped_column(String(64))
    stage_index: Mapped[int] = mapped_column(Integer, default=0)
    stage_total: Mapped[int] = mapped_column(Integer, default=0)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list[Any]] = mapped_column(default=list)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = _ts()
    finished_at: Mapped[datetime | None] = _ts()
    heartbeat_at: Mapped[datetime | None] = _ts()


# --------------------------------------------------------------------------------------------
# Processed analysis output (one set per analysis run)
# --------------------------------------------------------------------------------------------


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(255))
    brand: Mapped[str | None] = mapped_column(String(128))
    model: Mapped[str | None] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(32), default="generic")
    category_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True)
    aliases: Mapped[list[Any]] = mapped_column(default=list)
    source: Mapped[str] = mapped_column(String(16), default="detected")
    source_scores: Mapped[dict[str, Any]] = mapped_column(default=dict)


class CommentAnalysis(Base):
    __tablename__ = "comment_analyses"
    __table_args__ = (UniqueConstraint("analysis_id", "comment_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id", ondelete="CASCADE"), index=True)
    language: Mapped[str] = mapped_column(String(16))
    normalized_text: Mapped[str] = mapped_column(Text, default="")
    translated_text: Mapped[str | None] = mapped_column(Text)
    spam_score: Mapped[float] = mapped_column(Float, default=0.0)
    is_spam: Mapped[bool] = mapped_column(Boolean, default=False)
    injection_suspected: Mapped[bool] = mapped_column(Boolean, default=False)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of: Mapped[str | None] = mapped_column(String(128))
    duplicate_similarity: Mapped[float] = mapped_column(Float, default=0.0)
    comment_type: Mapped[str] = mapped_column(String(32), default="off_topic")
    type_labels: Mapped[list[Any]] = mapped_column(default=list)
    relevance: Mapped[float] = mapped_column(Float, default=0.0)
    information_density: Mapped[float] = mapped_column(Float, default=0.0)
    experience_score: Mapped[float] = mapped_column(Float, default=0.0)
    experience_label: Mapped[str] = mapped_column(String(32), default="none")
    usage_duration_days: Mapped[float | None] = mapped_column(Float)
    specificity: Mapped[float] = mapped_column(Float, default=0.0)
    popularity: Mapped[float] = mapped_column(Float, default=0.0)
    novelty: Mapped[float] = mapped_column(Float, default=0.0)
    final_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    rank: Mapped[int | None] = mapped_column(Integer)
    is_relevant: Mapped[bool] = mapped_column(Boolean, default=False)
    product_keys: Mapped[list[Any]] = mapped_column(default=list)
    overall_sentiment: Mapped[str] = mapped_column(String(16), default="neutral")
    authenticity_signals: Mapped[list[Any]] = mapped_column(default=list)
    features: Mapped[dict[str, Any]] = mapped_column(default=dict)


class CommentCluster(Base):
    __tablename__ = "comment_clusters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    cluster_key: Mapped[str] = mapped_column(String(64))
    product_key: Mapped[str | None] = mapped_column(String(8))
    aspect_name: Mapped[str] = mapped_column(String(64))
    sentiment: Mapped[str] = mapped_column(String(16))
    size: Mapped[int] = mapped_column(Integer, default=0)
    independent_count: Mapped[int] = mapped_column(Integer, default=0)
    representative_comment_id: Mapped[str | None] = mapped_column(String(128))
    representative_text: Mapped[str] = mapped_column(Text, default="")
    member_comment_ids: Mapped[list[Any]] = mapped_column(default=list)
    avg_score: Mapped[float] = mapped_column(Float, default=0.0)
    cohesion: Mapped[float] = mapped_column(Float, default=0.0)
    languages: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Aspect(Base):
    __tablename__ = "aspects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    product_key: Mapped[str | None] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(64))
    display_name: Mapped[str] = mapped_column(String(128))
    category: Mapped[str | None] = mapped_column(String(32))
    origin: Mapped[str] = mapped_column(String(16), default="ontology")
    synonyms: Mapped[list[Any]] = mapped_column(default=list)
    mention_count: Mapped[int] = mapped_column(Integer, default=0)
    community: Mapped[dict[str, Any]] = mapped_column(default=dict)
    community_sentiment: Mapped[str] = mapped_column(String(24), default="insufficient")
    reviewer: Mapped[dict[str, Any]] = mapped_column(default=dict)
    reviewer_stance: Mapped[str | None] = mapped_column(String(24))
    description_mentions: Mapped[int] = mapped_column(Integer, default=0)
    agreement: Mapped[str] = mapped_column(String(24), default="none")
    confidence_label: Mapped[str] = mapped_column(String(24), default="limited")
    confidence_basis: Mapped[dict[str, Any]] = mapped_column(default=dict)
    importance: Mapped[float] = mapped_column(Float, default=0.0)
    # {"positive": [C..], "negative": [...], "neutral": [...], "reviewer": [T..], "description": [D..]}
    evidence_keys: Mapped[dict[str, Any]] = mapped_column(default=dict)


class AspectMention(Base):
    __tablename__ = "aspect_mentions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    aspect_name: Mapped[str] = mapped_column(String(64), index=True)
    product_key: Mapped[str | None] = mapped_column(String(8))
    source: Mapped[str] = mapped_column(String(16))
    comment_id: Mapped[str | None] = mapped_column(String(128))
    evidence_key: Mapped[str | None] = mapped_column(String(16))
    clause_text: Mapped[str] = mapped_column(Text)
    sentiment: Mapped[str] = mapped_column(String(16))
    score: Mapped[float] = mapped_column(Float, default=0.0)
    opinion_terms: Mapped[list[Any]] = mapped_column(default=list)
    cluster_key: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str | None] = mapped_column(String(16))


class Evidence(Base):
    """An addressable unit of evidence the report and chat can cite (E1, E2, ...)."""

    __tablename__ = "evidence"
    __table_args__ = (UniqueConstraint("analysis_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16))  # transcript | description | comment
    comment_id: Mapped[str | None] = mapped_column(String(128))
    start_time: Mapped[float | None] = mapped_column(Float)
    end_time: Mapped[float | None] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    translated_text: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(16))
    url: Mapped[str | None] = mapped_column(Text)
    like_count: Mapped[int | None] = mapped_column(Integer)
    reply_count: Mapped[int | None] = mapped_column(Integer)
    product_keys: Mapped[list[Any]] = mapped_column(default=list)
    aspects: Mapped[list[Any]] = mapped_column(default=list)
    cluster_key: Mapped[str | None] = mapped_column(String(64))
    score: Mapped[float] = mapped_column(Float, default=0.0)
    flags: Mapped[dict[str, Any]] = mapped_column(default=dict)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)
    embedding_model: Mapped[str | None] = mapped_column(String(200))


class Conflict(Base):
    __tablename__ = "conflicts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    product_key: Mapped[str | None] = mapped_column(String(8))
    aspect_name: Mapped[str] = mapped_column(String(64))
    conflict_type: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text)
    side_a: Mapped[dict[str, Any]] = mapped_column(default=dict)
    side_b: Mapped[dict[str, Any]] = mapped_column(default=dict)
    severity: Mapped[float] = mapped_column(Float, default=0.0)


class Summary(Base):
    __tablename__ = "summaries"
    __table_args__ = (UniqueConstraint("analysis_id", "language"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    language: Mapped[str] = mapped_column(String(16))
    method: Mapped[str] = mapped_column(String(16))  # llm | extractive
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128))
    report: Mapped[dict[str, Any]] = mapped_column(default=dict)
    markdown: Mapped[str] = mapped_column(Text, default="")
    validation: Mapped[dict[str, Any]] = mapped_column(default=dict)
    generation_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(16))
    evidence_keys: Mapped[list[Any]] = mapped_column(default=list)
    method: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EmbeddingCache(Base):
    __tablename__ = "embedding_cache"
    __table_args__ = (UniqueConstraint("model", "text_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model: Mapped[str] = mapped_column(String(200))
    text_hash: Mapped[str] = mapped_column(String(64))
    dim: Mapped[int] = mapped_column(Integer)
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
