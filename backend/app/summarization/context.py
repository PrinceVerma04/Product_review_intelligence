"""Everything the report generators and chat need, loaded from the database for one analysis.

Summaries are always generated from this persisted context (never from in-memory pipeline state),
so a summary in another language or a chat answer can be produced later without re-analysing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.ml.lexicon import load_ontology
from app.models import Analysis, Aspect, CommentCluster, Conflict, Evidence, Product, Video
from app.services.youtube.url import format_timestamp, watch_url


@dataclass
class EvidenceView:
    key: str
    source: str
    text: str
    language: str | None
    url: str | None
    start_time: float | None = None
    end_time: float | None = None
    like_count: int | None = None
    reply_count: int | None = None
    product_keys: list[str] = field(default_factory=list)
    aspects: list[dict] = field(default_factory=list)
    cluster_key: str | None = None
    score: float = 0.0
    flags: dict = field(default_factory=dict)
    comment_id: str | None = None
    translated_text: str | None = None

    @property
    def timestamp(self) -> str | None:
        return format_timestamp(self.start_time) if self.start_time is not None and self.source == "transcript" else None

    def to_public(self) -> dict[str, Any]:
        """Shape exposed to the frontend (no author data, no embeddings)."""
        return {
            "key": self.key, "source": self.source, "text": self.text, "translated_text": self.translated_text,
            "language": self.language, "url": self.url, "start_time": self.start_time, "end_time": self.end_time,
            "timestamp": self.timestamp, "like_count": self.like_count, "reply_count": self.reply_count,
            "product_keys": self.product_keys, "aspects": self.aspects, "cluster_key": self.cluster_key,
            "flags": {k: v for k, v in self.flags.items() if k != "injection_suspected"},
        }


@dataclass
class AspectView:
    product_key: str | None
    name: str
    display: str
    display_hi: str
    origin: str
    community: dict
    community_sentiment: str
    reviewer: dict
    reviewer_stance: str | None
    description_mentions: int
    agreement: str
    confidence_label: str
    confidence_basis: dict
    importance: float
    evidence_keys: dict


@dataclass
class ConflictView:
    product_key: str | None
    aspect: str
    conflict_type: str
    description: str
    side_a: dict
    side_b: dict
    severity: float


@dataclass
class ClusterView:
    key: str
    product_key: str | None
    aspect: str
    sentiment: str
    size: int
    independent_count: int
    representative_key: str | None
    representative_text: str
    member_keys: list[str]
    languages: dict
    cohesion: float


@dataclass
class ProductView:
    key: str
    name: str
    brand: str | None
    model: str | None
    category: str
    confidence: float
    is_primary: bool
    source: str


@dataclass
class ReportContext:
    analysis_id: str
    video: dict
    products: list[ProductView]
    category: str
    aspects: list[AspectView]
    conflicts: list[ConflictView]
    clusters: list[ClusterView]
    evidence: dict[str, EvidenceView]
    useful_comment_keys: list[str]
    transcript_moment_keys: list[str]
    description: dict
    stats: dict
    limitations: list[dict]
    content_language: str
    needs_product_confirmation: bool

    def aspect_display(self, name: str, language: str = "en") -> str:
        for a in self.aspects:
            if a.name == name:
                return a.display_hi if language == "hi" else a.display
        aspects, _, _ = load_ontology()
        adef = aspects.get(name)
        if adef:
            return adef.display_hi if language == "hi" else adef.display
        return name.replace("_", " ").title()

    def product_name(self, key: str | None) -> str:
        for p in self.products:
            if p.key == key:
                return p.name
        return self.products[0].name if self.products else "the product"

    @property
    def is_comparison(self) -> bool:
        return len(self.products) > 1


def _iso_utc(dt) -> str | None:
    """SQLite returns naive datetimes; everything is stored in UTC, so normalise the output."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def load_context(session: Session, analysis_id: str) -> ReportContext:
    analysis = session.get(Analysis, analysis_id)
    if analysis is None:
        raise NotFoundError("Analysis not found.")
    video = session.get(Video, analysis.video_id)
    products = list(session.scalars(select(Product).where(Product.analysis_id == analysis_id).order_by(Product.key)))
    aspects_all, _, _ = load_ontology()
    aspect_rows = list(session.scalars(select(Aspect).where(Aspect.analysis_id == analysis_id)
                                       .order_by(Aspect.importance.desc())))
    aspects = []
    for a in aspect_rows:
        adef = aspects_all.get(a.name)
        aspects.append(AspectView(a.product_key, a.name, a.display_name, adef.display_hi if adef else a.display_name,
                                  a.origin, a.community or {}, a.community_sentiment, a.reviewer or {}, a.reviewer_stance,
                                  a.description_mentions, a.agreement, a.confidence_label, a.confidence_basis or {},
                                  a.importance, a.evidence_keys or {}))
    conflicts = [ConflictView(c.product_key, c.aspect_name, c.conflict_type, c.description, c.side_a, c.side_b,
                              c.severity)
                 for c in session.scalars(select(Conflict).where(Conflict.analysis_id == analysis_id)
                                          .order_by(Conflict.severity.desc()))]
    evidence_rows = list(session.scalars(select(Evidence).where(Evidence.analysis_id == analysis_id)))
    evidence = {e.key: EvidenceView(e.key, e.source, e.text, e.language, e.url, e.start_time, e.end_time,
                                    e.like_count, e.reply_count, e.product_keys or [], e.aspects or [], e.cluster_key,
                                    e.score, e.flags or {}, e.comment_id, e.translated_text) for e in evidence_rows}
    key_by_comment = {e.comment_id: e.key for e in evidence.values() if e.comment_id}
    clusters = []
    for c in session.scalars(select(CommentCluster).where(CommentCluster.analysis_id == analysis_id)
                             .order_by(CommentCluster.independent_count.desc())):
        members = [key_by_comment[cid] for cid in (c.member_comment_ids or []) if cid in key_by_comment]
        clusters.append(ClusterView(c.cluster_key, c.product_key, c.aspect_name, c.sentiment, c.size,
                                    c.independent_count, key_by_comment.get(c.representative_comment_id),
                                    c.representative_text, members, c.languages or {}, c.cohesion))
    stats = analysis.stats or {}
    vid = {
        "id": video.id, "title": video.title, "channel": video.channel_title, "url": watch_url(video.id),
        "thumbnail_url": video.thumbnail_url, "duration_seconds": video.duration_seconds,
        "published_at": _iso_utc(video.published_at),
        "view_count": video.view_count, "like_count": video.like_count, "comment_count": video.comment_count,
        "has_paid_product_placement": video.has_paid_product_placement,
    }
    return ReportContext(
        analysis_id=analysis_id, video=vid,
        products=[ProductView(p.key, p.name, p.brand, p.model, p.category, p.confidence, p.is_primary, p.source)
                  for p in products],
        category=stats.get("category", products[0].category if products else "generic"),
        aspects=aspects, conflicts=conflicts, clusters=clusters, evidence=evidence,
        useful_comment_keys=stats.get("useful_comment_keys", []),
        transcript_moment_keys=stats.get("transcript_moment_keys", []),
        description=stats.get("description", {}), stats=stats, limitations=analysis.limitations or [],
        content_language=analysis.content_language or "en",
        needs_product_confirmation=analysis.needs_product_confirmation,
    )
