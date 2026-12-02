"""Opinion aggregation, reviewer-vs-community comparison, contradiction detection and evidence
labels.

Counting rules
  * the community side counts *independent* comments: one vote per non-duplicate comment per
    aspect, and one per (hashed) author;
  * the reviewer side counts transcript chunks;
  * neutral mentions (feature talk without opinion) do not dilute polarity shares.

Contradictions are reported, never resolved: the report presents both sides with evidence.
Evidence labels (High / Moderate / Limited) summarise how much independent, agreeing,
multi-source evidence exists. They are not probabilities.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.core.config import ConfidenceCfg, ConflictsCfg


@dataclass
class CommunityVote:
    ref: int
    sentiment: str
    author: str | None
    is_duplicate: bool
    score: float
    cluster_key: str | None = None


@dataclass
class ReviewerVote:
    ref: int  # transcript chunk index
    sentiment: str
    score: float


@dataclass
class AspectAggregate:
    product_key: str | None
    aspect: str
    display: str
    origin: str
    community: dict = field(default_factory=dict)
    community_sentiment: str = "insufficient"
    reviewer: dict = field(default_factory=dict)
    reviewer_stance: str | None = None
    description_mentions: int = 0
    agreement: str = "none"
    confidence_label: str = "limited"
    confidence_basis: dict = field(default_factory=dict)
    importance: float = 0.0
    top_positive: list[int] = field(default_factory=list)
    top_negative: list[int] = field(default_factory=list)
    top_neutral: list[int] = field(default_factory=list)
    top_mixed: list[int] = field(default_factory=list)
    reviewer_refs: list[int] = field(default_factory=list)
    reviewer_positive_refs: list[int] = field(default_factory=list)
    reviewer_negative_refs: list[int] = field(default_factory=list)
    cluster_keys: list[str] = field(default_factory=list)


@dataclass
class ConflictRecord:
    product_key: str | None
    aspect: str
    conflict_type: str  # reviewer_vs_community | community_split | claim_vs_experience
    side_a: dict
    side_b: dict
    severity: float
    description: str


def _shares(pos: int, neg: int, mixed: int) -> tuple[float, float, int]:
    opinionated = pos + neg + mixed
    if opinionated == 0:
        return 0.0, 0.0, 0
    return (pos + 0.5 * mixed) / opinionated, (neg + 0.5 * mixed) / opinionated, opinionated


def community_label(pos: int, neg: int, mixed: int) -> str:
    pos_share, neg_share, n = _shares(pos, neg, mixed)
    if n < 2:
        return "insufficient"
    if pos_share >= 0.65:
        return "positive"
    if neg_share >= 0.65:
        return "negative"
    return "mixed"


def reviewer_label(votes: list[ReviewerVote]) -> str | None:
    if not votes:
        return None
    pos = sum(v.score for v in votes if v.score > 0)
    neg = sum(v.score for v in votes if v.score < 0)
    if pos >= 0.3 and neg <= -0.3 and min(pos, -neg) / max(pos, -neg) >= 0.5:
        return "mixed"
    net = pos + neg
    if net > 0.2:
        return "positive"
    if net < -0.2:
        return "negative"
    return "neutral"


def aggregate_aspect(product_key: str | None, aspect: str, display: str, origin: str,
                     community_votes: list[CommunityVote], reviewer_votes: list[ReviewerVote],
                     description_mentions: int, cluster_keys: list[str], conf: ConfidenceCfg) -> AspectAggregate:
    agg = AspectAggregate(product_key, aspect, display, origin, description_mentions=description_mentions)
    seen_refs: set[int] = set()
    seen_authors: set[str] = set()
    counts = {"positive": 0, "negative": 0, "neutral": 0, "mixed": 0}
    per_sent: dict[str, list[CommunityVote]] = {"positive": [], "negative": [], "neutral": [], "mixed": []}
    duplicates = 0
    for v in sorted(community_votes, key=lambda v: v.score, reverse=True):
        if v.is_duplicate:
            duplicates += 1
            continue
        if v.ref in seen_refs:
            continue
        if v.author and v.author in seen_authors:
            continue
        seen_refs.add(v.ref)
        if v.author:
            seen_authors.add(v.author)
        counts[v.sentiment] = counts.get(v.sentiment, 0) + 1
        per_sent.setdefault(v.sentiment, []).append(v)
    pos_share, neg_share, opinionated = _shares(counts["positive"], counts["negative"], counts["mixed"])
    agg.community = {**counts, "independent": len(seen_refs), "opinionated": opinionated,
                     "positive_share": round(pos_share, 3), "negative_share": round(neg_share, 3),
                     "duplicates_excluded": duplicates}
    agg.community_sentiment = community_label(counts["positive"], counts["negative"], counts["mixed"])
    agg.top_positive = [v.ref for v in per_sent["positive"][:6]]
    agg.top_negative = [v.ref for v in per_sent["negative"][:6]]
    agg.top_mixed = [v.ref for v in per_sent["mixed"][:4]]
    agg.top_neutral = [v.ref for v in per_sent["neutral"][:3]]

    agg.reviewer_stance = reviewer_label(reviewer_votes)
    agg.reviewer = {
        "mentions": len(reviewer_votes),
        "positive": sum(1 for v in reviewer_votes if v.sentiment == "positive"),
        "negative": sum(1 for v in reviewer_votes if v.sentiment == "negative"),
        "neutral": sum(1 for v in reviewer_votes if v.sentiment == "neutral"),
        "mixed": sum(1 for v in reviewer_votes if v.sentiment == "mixed"),
        "net_score": round(sum(v.score for v in reviewer_votes), 3),
    }
    ordered = sorted(reviewer_votes, key=lambda v: abs(v.score), reverse=True)
    agg.reviewer_refs = [v.ref for v in ordered[:4]]
    agg.reviewer_positive_refs = [v.ref for v in ordered if v.score > 0.1][:3]
    agg.reviewer_negative_refs = [v.ref for v in ordered if v.score < -0.1][:3]
    agg.cluster_keys = cluster_keys

    rv, cv = agg.reviewer_stance, agg.community_sentiment
    if rv is None and cv == "insufficient":
        agg.agreement = "none"
    elif rv is None:
        agg.agreement = "community_only"
    elif cv == "insufficient":
        agg.agreement = "reviewer_only"
    elif rv in ("positive", "negative") and cv in ("positive", "negative"):
        agg.agreement = "agree" if rv == cv else "conflict"
    else:
        agg.agreement = "partial"

    majority = max(pos_share, neg_share) if opinionated else 0.0
    sources = int(bool(reviewer_votes)) + int(opinionated > 0) + int(description_mentions > 0)
    independent = opinionated
    conflict = agg.agreement == "conflict" or (opinionated >= 4 and min(pos_share, neg_share) >= 0.3)
    if ((independent >= conf.high_min_independent and majority >= conf.high_min_agreement)
            or (independent >= 5 and agg.agreement == "agree" and majority >= conf.high_min_agreement)) and not conflict:
        label = "high"
    elif independent >= conf.moderate_min_independent or (independent >= 1 and reviewer_votes):
        label = "moderate"
    else:
        label = "limited"
    agg.confidence_label = label
    agg.confidence_basis = {
        "independent_comments": independent, "agreement": round(majority, 3), "sources": sources,
        "has_reviewer": bool(reviewer_votes), "conflicting_evidence": conflict, "clusters": len(cluster_keys),
    }
    agg.importance = round(math.log1p(independent) * 2 + len(reviewer_votes) * 1.5 + description_mentions * 0.3, 3)
    return agg


def detect_conflicts(aggregates: list[AspectAggregate], cfg: ConflictsCfg) -> list[ConflictRecord]:
    out: list[ConflictRecord] = []
    for agg in aggregates:
        com = agg.community
        pos, neg, mixed = com.get("positive", 0), com.get("negative", 0), com.get("mixed", 0)
        pos_share, neg_share = com.get("positive_share", 0.0), com.get("negative_share", 0.0)
        rv = agg.reviewer_stance
        recorded = False
        if rv in ("positive", "negative"):
            opp_count, opp_share, opp_label = ((neg + mixed, neg_share, "negative") if rv == "positive"
                                               else (pos + mixed, pos_share, "positive"))
            opp_refs = (agg.top_negative if rv == "positive" else agg.top_positive) + agg.top_mixed
            if opp_count >= cfg.min_opposing and opp_share >= cfg.min_opposing_share:
                severity = round(min(1.0, opp_share * math.log2(1 + opp_count) / 3), 3)
                rev_refs = (agg.reviewer_positive_refs if rv == "positive" else agg.reviewer_negative_refs) or agg.reviewer_refs
                out.append(ConflictRecord(
                    agg.product_key, agg.aspect, "reviewer_vs_community",
                    {"label": "reviewer", "sentiment": rv, "transcript_refs": rev_refs[:3], "count": len(rev_refs)},
                    {"label": "community", "sentiment": opp_label, "comment_refs": opp_refs[:5], "count": opp_count,
                     "share": opp_share},
                    severity,
                    f"The reviewer's view of {agg.display.lower()} is {rv}, while {opp_count} independent "
                    f"comment(s) report a {opp_label} experience.",
                ))
                recorded = True
        if not recorded and pos >= cfg.min_opposing + 1 and neg >= cfg.min_opposing + 1 and min(pos_share, neg_share) >= 0.3:
            severity = round(min(1.0, min(pos_share, neg_share) * 2 * math.log2(1 + min(pos, neg)) / 3), 3)
            out.append(ConflictRecord(
                agg.product_key, agg.aspect, "community_split",
                {"label": "community", "sentiment": "positive", "comment_refs": agg.top_positive[:4], "count": pos},
                {"label": "community", "sentiment": "negative", "comment_refs": agg.top_negative[:4], "count": neg},
                severity,
                f"Community feedback on {agg.display.lower()} is split: {pos} positive vs {neg} negative "
                f"independent comments.",
            ))
            recorded = True
        if not recorded and agg.description_mentions and neg >= cfg.min_opposing and neg_share >= 0.5:
            out.append(ConflictRecord(
                agg.product_key, agg.aspect, "claim_vs_experience",
                {"label": "description", "sentiment": "claim", "description_mentions": agg.description_mentions},
                {"label": "community", "sentiment": "negative", "comment_refs": agg.top_negative[:4], "count": neg},
                round(min(1.0, neg_share * 0.6), 3),
                f"The description makes claims about {agg.display.lower()}, while {neg} independent comment(s) "
                f"report problems with it.",
            ))
    out.sort(key=lambda c: c.severity, reverse=True)
    return out
