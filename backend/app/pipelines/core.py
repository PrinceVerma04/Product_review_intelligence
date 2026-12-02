"""The analysis core: raw video data in, structured analysis out.

Pure with respect to I/O (no DB, no network except the optional embedding model), so the worker,
the tests and the evaluation harness all run exactly the same code.

Stages (comment selection pipeline from the spec):
  raw comments -> language detection -> spam filtering -> duplicate detection -> product relevance
  -> information density -> experience detection -> popularity normalisation -> scoring
  -> aspect sentiment -> semantic clustering -> aggregation / conflicts -> evidence selection
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

import numpy as np

from app.core.config import PipelineConfig
from app.core.metrics import RunMetrics
from app.ml.aggregation import (AspectAggregate, CommunityVote, ConflictRecord, ReviewerVote, aggregate_aspect,
                                detect_conflicts)
from app.ml.aspects import AspectSet, CategoryResult, build_aspect_set, detect_category, discover_aspects
from app.ml.clustering import MentionItem, OpinionCluster, cluster_mentions, find_duplicates
from app.ml.comment_types import PRODUCT_TYPES, TypeResult, classify_comment
from app.ml.embeddings import Embedder
from app.ml.experience import ExperienceResult, authenticity_signals, detect_experience
from app.ml.language import detect_language, dominant_language, language_distribution
from app.ml.lexicon import load_ontology
from app.ml.product import ProductDetection, _brand_index, assign_products, detect_products
from app.ml.ranking import (CommentFeatures, combine, information_density, mmr_select, percentile_normalise,
                            popularity_scores, specificity)
from app.ml.sentiment import AspectSentimentAnalyzer, TextSentiment
from app.ml.spam import SpamResult, spam_score
from app.ml.text import content_hash_key, tokenize
from app.services.description import ParsedDescription, parse_description
from app.services.transcript.base import SegmentData, TranscriptChunk, chunk_segments
from app.services.youtube.url import comment_url, watch_url

SUPPORTED_LEXICON_LANGS = {"en", "hi", "hinglish", "mixed"}


# --------------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------------


@dataclass
class CommentInput:
    id: str
    text: str
    like_count: int = 0
    reply_count: int = 0
    published_at: datetime | None = None
    author_hash: str | None = None
    is_reply: bool = False
    parent_id: str | None = None


@dataclass
class VideoInput:
    video_id: str
    title: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    channel_title: str | None = None
    duration_seconds: int | None = None
    comment_count_reported: int | None = None
    has_paid_product_placement: bool | None = None
    transcript_status: str = "ok"
    transcript_provider: str | None = None
    transcript_language: str | None = None
    transcript_is_generated: bool | None = None
    comments_status: str = "ok"


# --------------------------------------------------------------------------------------------
# Outputs
# --------------------------------------------------------------------------------------------


@dataclass
class CommentResult:
    ref: int
    input: CommentInput
    language: str
    spam: SpamResult
    experience: ExperienceResult
    sentiment: TextSentiment
    product_keys: list[str]
    mentions_other_product: bool
    ctype: TypeResult
    features: CommentFeatures
    is_relevant: bool = False
    rank: int | None = None
    duplicate_of: int | None = None
    signals: list[str] = field(default_factory=list)


@dataclass
class ChunkResult:
    ref: int
    chunk: TranscriptChunk
    language: str
    sentiment: TextSentiment
    product_keys: list[str]
    product_inferred: bool
    importance: float = 0.0


@dataclass
class DescriptionUnit:
    ref: int
    text: str
    kind: str  # spec | content | chapter
    aspects: list[str]


@dataclass
class EvidenceUnit:
    key: str
    source: str  # transcript | description | comment
    ref: int
    text: str
    language: str | None
    url: str | None
    start_time: float | None = None
    end_time: float | None = None
    like_count: int | None = None
    reply_count: int | None = None
    comment_id: str | None = None
    product_keys: list[str] = field(default_factory=list)
    aspects: list[dict] = field(default_factory=list)
    cluster_key: str | None = None
    score: float = 0.0
    flags: dict = field(default_factory=dict)
    embedding: np.ndarray | None = None


@dataclass
class CoreResult:
    video: VideoInput
    products: ProductDetection
    category: CategoryResult
    aspect_set: AspectSet
    discovered: list[dict]
    comments: list[CommentResult]
    chunks: list[ChunkResult]
    description: ParsedDescription
    description_units: list[DescriptionUnit]
    mentions: list[MentionItem]
    clusters: list[OpinionCluster]
    aggregates: list[AspectAggregate]
    conflicts: list[ConflictRecord]
    evidence: list[EvidenceUnit]
    useful_comment_refs: list[int]
    transcript_moment_refs: list[int]
    stats: dict
    limitations: list[dict]
    content_language: str
    embedder_info: dict

    def evidence_key_for(self, source: str, ref: int) -> str | None:
        return self._index.get((source, ref)) if hasattr(self, "_index") else None


ProgressFn = Callable[[str], None]


def _noop(_stage: str) -> None:
    return None


# --------------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------------


def _other_brand_tokens(products: ProductDetection) -> set[tuple[str, ...]]:
    _, lines = _brand_index()
    own = {(p.brand or "").lower() for p in products.products}
    return {k for k, brand in lines.items() if brand.lower() not in own}


def _mentions_other(tokens: list[str], other: set[tuple[str, ...]]) -> bool:
    toks = tokens
    for n in (1, 2):
        for i in range(len(toks) - n + 1):
            if tuple(toks[i:i + n]) in other:
                return True
    return False


GENERIC_PRODUCT_NOUNS = {"product", "device", "phone", "mobile", "smartphone", "laptop", "machine", "earbuds", "buds",
                         "headphones", "headphone", "earphones", "tv", "watch", "unit", "model", "फोन", "मोबाइल"}


def _category_nouns(category: str) -> set[str]:
    _, categories, _ = load_ontology()
    cat = categories.get(category)
    nouns = set(GENERIC_PRODUCT_NOUNS)
    if cat:
        nouns |= {t[0] for t in cat.strong if len(t) == 1}
    return nouns


def _query_profile(products: ProductDetection, category: str, aspect_set: AspectSet) -> list[str]:
    queries = []
    for p in products.products:
        queries += [f"{p.name} review", f"{p.name} experience after using it", f"{p.name} kaisa hai",
                    f"{p.name} problems and issues", f"is {p.name} worth buying"]
    cat = category.replace("_", " ")
    queries += [f"{cat} quality and performance", f"my experience with this {cat}"]
    names = [a.display for a in list(aspect_set.aspects.values())[:12]]
    queries += [f"{n} of the {cat}" for n in names]
    return queries


# --------------------------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------------------------


def run_core_analysis(video: VideoInput, segments: list[SegmentData], comments: list[CommentInput],
                      cfg: PipelineConfig, embedder: Embedder, *, product_hint: str | None = None,
                      sentiment_transformer=None, metrics: RunMetrics | None = None,
                      progress: ProgressFn = _noop, embedding_fallback: str | None = None,
                      product_refiner: Callable[[ProductDetection, VideoInput], ProductDetection] | None = None,
                      ) -> CoreResult:
    metrics = metrics or RunMetrics(video_id=video.video_id)
    ab = cfg.ablation
    limits = cfg.limits
    profile = cfg.embedding_profile(embedder.provider)

    # ---------------- inputs & ablation switches ----------------
    if not ab.use_comments:
        comments = []
    if not ab.use_transcript:
        segments = []
    max_chars = limits.max_transcript_tokens * 4
    kept, total_chars = [], 0
    for seg in segments:
        total_chars += len(seg.text)
        if total_chars > max_chars:
            break
        kept.append(seg)
    transcript_truncated = len(kept) < len(segments)
    chunks = chunk_segments(kept, cfg.transcript.chunk_seconds)
    description_text = video.description if ab.use_description else ""
    parsed_desc = parse_description(video.description)

    # ---------------- language detection ----------------
    progress("detect_language")
    with metrics.stage("detect_language") as info:
        texts = [c.text[:limits.max_comment_chars] for c in comments]
        langs = [detect_language(t).language for t in texts]
        chunk_langs = [detect_language(ch.text).language for ch in chunks]
        dist = language_distribution(langs)
        info.update(comments=len(texts), distribution=dist, transcript_chunks=len(chunks))
    content_language = dominant_language(langs + chunk_langs * 3)

    # ---------------- product identification ----------------
    progress("identify_product")
    with metrics.stage("identify_product") as info:
        by_likes = sorted(range(len(comments)), key=lambda i: comments[i].like_count, reverse=True)
        products = detect_products(video.title, description_text, video.tags, [c.text for c in chunks],
                                   [texts[i] for i in by_likes[:1500]],
                                   confirm_below=cfg.product.confirm_below_confidence, product_hint=product_hint)
        if products.needs_confirmation and product_refiner is not None and not product_hint:
            products = product_refiner(products, video)
        category = detect_category({
            "title": video.title, "tags": " ".join(video.tags), "description": description_text,
            "transcript": [c.text for c in chunks[:60]], "comments": [texts[i] for i in by_likes[:300]],
        })
        info.update(products=[p.name for p in products.products], category=category.category,
                    confidence=[p.confidence for p in products.products], comparison=products.is_comparison)

    # ---------------- aspects (ontology + discovery) ----------------
    base_set = build_aspect_set(category.category)
    product_tokens = {t for p in products.products for a in p.aliases for t in a}
    pre_spam = [spam_score(t).score < cfg.relevance.spam_threshold for t in texts]
    discovery_texts = [c.text for c in chunks] + [t for t, ok in zip(texts, pre_spam) if ok]
    discovered_defs = []
    discovery_info: list[dict] = []
    if cfg.aspects.discovery:
        disc = discover_aspects(discovery_texts, base_set, exclude_tokens=product_tokens,
                                min_mentions=cfg.aspects.min_mentions, max_new=cfg.aspects.max_new_aspects,
                                embedder=embedder if embedder.provider != "hashing" else None)
        discovered_defs = disc.new_aspects
        discovery_info = [{"name": a.name, "display": a.display, "origin": a.origin} for a in disc.new_aspects]
        if disc.merged:
            discovery_info.append({"merged_into_existing": disc.merged})
    aspect_set = build_aspect_set(category.category, discovered_defs)
    analyzer = AspectSentimentAnalyzer(aspect_set, transformer=sentiment_transformer,
                                       transformer_min_confidence=cfg.sentiment.transformer_min_confidence)

    # ---------------- per-comment signals ----------------
    progress("find_relevant_comments")
    with metrics.stage("find_relevant_comments") as info:
        author_counts = Counter(c.author_hash for c in comments if c.author_hash)
        exact_counts = Counter(content_hash_key(t) for t in texts)
        other_brands = _other_brand_tokens(products)
        multi = len(products.products) > 1
        category_nouns = _category_nouns(category.category)
        by_id = {c.id: i for i, c in enumerate(comments)}

        results: list[CommentResult] = []
        for i, (c, text, lang) in enumerate(zip(comments, texts, langs)):
            key = content_hash_key(text)
            sp = spam_score(text, author_counts.get(c.author_hash, 1) if c.author_hash else 1,
                            exact_counts.get(key, 1) if len(key) >= 4 else 1)
            exp = detect_experience(text)
            sent = analyzer.analyze(text)
            tokens = tokenize(text)
            pkeys = assign_products(tokens, products.products)
            other = _mentions_other(tokens, other_brands)
            spec = specificity(text, other or multi)
            n_opinions = sum(len(cl.opinions) for cl in sent.clauses)
            dens = information_density(text, len(sent.aspects), n_opinions, spec)
            if multi:
                mentions_product = bool(pkeys)
            else:
                mentions_product = (any(any(tuple(tokens[k:k + len(a)]) == a for k in range(len(tokens) - len(a) + 1))
                                        for p in products.products for a in p.aliases)
                                    or bool(category_nouns & set(tokens)) or exp.label == "claimed_strong")
            ctype = classify_comment(
                text, spam_score=sp.score, is_promotional=sp.is_promotional, injection=sp.injection_suspected,
                aspects={a: s.label for a, s in sent.aspects.items()}, overall_sentiment=sent.overall_label,
                experience_label=exp.label, mentions_product=mentions_product,
                mentions_other_product=other, spam_threshold=cfg.relevance.spam_threshold)
            feats = CommentFeatures(information_density=dens, experience=exp.score, specificity=spec,
                                    spam=sp.score, type_multiplier=cfg.scoring.type_multipliers.get(ctype.primary, 0.5))
            feats.extras = {"has_aspects": bool(sent.aspects), "mentions_product": mentions_product,
                            "n_opinions": n_opinions}
            results.append(CommentResult(i, c, lang, sp, exp, sent, pkeys, other, ctype, feats))

        # replies inherit the parent's product target in comparison videos
        if multi:
            for r in results:
                if not r.product_keys and r.input.parent_id and r.input.parent_id in by_id:
                    r.product_keys = list(results[by_id[r.input.parent_id]].product_keys)
        else:
            for r in results:
                r.product_keys = [products.products[0].key]

        # embeddings + semantic relevance
        with metrics.stage("embed_comments") as einfo:
            emb = embedder.embed([t or "." for t in texts]) if texts else np.zeros((0, embedder.dim), np.float32)
            einfo.update(n=len(texts), model=embedder.model_id)
        if texts:
            queries = _query_profile(products, category.category, aspect_set)
            qv = embedder.embed(queries, kind="query")
            raw_sim = (emb @ qv.T).max(axis=1)
            sem = percentile_normalise(raw_sim)
        else:
            raw_sim = sem = np.zeros(0, np.float32)
        pops = popularity_scores([c.like_count for c in comments], [c.reply_count for c in comments],
                                 [c.published_at for c in comments], cfg.scoring)
        for r in results:
            ex = r.features.extras
            lexical = min(1.0, 0.55 * ex["has_aspects"] + 0.35 * ex["mentions_product"] + 0.15 * min(1, ex["n_opinions"]))
            r.features.lexical_relevance = round(lexical, 4)
            r.features.semantic_relevance = round(float(sem[r.ref]), 4) if texts else 0.0
            r.features.extras["raw_similarity"] = round(float(raw_sim[r.ref]), 4) if texts else 0.0
            r.features.relevance = round(0.5 * r.features.semantic_relevance + 0.5 * lexical, 4) \
                if ab.use_semantic_relevance else lexical
            r.features.popularity = pops[r.ref] if pops else 0.0

        # preliminary score -> duplicates -> final score
        for r in results:
            r.features.base_score = combine(r.features, cfg.scoring, ab)
        order = sorted(range(len(results)), key=lambda i: results[i].features.base_score, reverse=True)
        dups = find_duplicates(texts, order, emb if emb.size else None, profile.near_duplicate)
        for r in results:
            if r.ref in dups.canonical:
                r.features.is_duplicate = True
                r.duplicate_of = dups.canonical[r.ref]
                r.features.duplicate_similarity = dups.similarity.get(r.ref, 0.0)
            r.features.final_score = combine(r.features, cfg.scoring, ab)
            r.is_relevant = (r.spam.score < cfg.relevance.spam_threshold and not r.spam.injection_suspected
                             and (r.ctype.primary in PRODUCT_TYPES
                                  or (bool(r.sentiment.aspects) and r.features.relevance >= cfg.relevance.threshold)))
            r.signals = authenticity_signals(r.experience, r.features.specificity, r.features.information_density,
                                             dups.exact_group_sizes.get(r.ref, 1), r.spam.is_promotional,
                                             author_counts.get(r.input.author_hash, 1) if r.input.author_hash else 1)
        ranked = sorted(results, key=lambda r: r.features.final_score, reverse=True)
        for pos, r in enumerate(ranked, start=1):
            r.rank = pos
        relevant = [r for r in ranked if r.is_relevant][:limits.relevant_comments_cap]
        picks, novelty = mmr_select([r.ref for r in relevant if not r.features.is_duplicate],
                                    np.array([r.features.final_score for r in results], dtype=np.float32),
                                    emb, limits.top_k_comments, cfg.scoring.weights.novelty, ab.use_novelty)
        for ref, nov in novelty.items():
            results[ref].features.novelty = nov
        info.update(total=len(results), relevant=len(relevant),
                    spam=sum(1 for r in results if r.spam.score >= cfg.relevance.spam_threshold),
                    duplicates=sum(1 for r in results if r.features.is_duplicate),
                    injection_flagged=sum(1 for r in results if r.spam.injection_suspected))

    # ---------------- transcript sentiment ----------------
    progress("extract_aspects")
    with metrics.stage("extract_aspects") as info:
        chunk_results: list[ChunkResult] = []
        last_keys: list[str] = []
        last_seen = -10
        for k, (ch, lang) in enumerate(zip(chunks, chunk_langs)):
            sent = analyzer.analyze(ch.text)
            keys = assign_products(tokenize(ch.text), products.products)
            inferred = False
            if multi:
                if keys:
                    last_keys, last_seen = keys, k
                elif last_keys and k - last_seen <= 2:
                    keys, inferred = list(last_keys), True
            importance = sum(abs(a.score) for a in sent.aspects.values()) + 0.2 * len(sent.aspects)
            chunk_results.append(ChunkResult(k, ch, lang, sent, keys, inferred, round(importance, 3)))

        # description units
        desc_units: list[DescriptionUnit] = []
        if ab.use_description:
            seen_lines: set[str] = set()
            for spec_line in parsed_desc.specs:
                if spec_line.text not in seen_lines:
                    seen_lines.add(spec_line.text)
                    asp = sorted({m.aspect for m in aspect_set.match(tokenize(spec_line.text))})
                    desc_units.append(DescriptionUnit(len(desc_units), spec_line.text, "spec", asp))
            for line in parsed_desc.content_lines[:40]:
                if line in seen_lines or len(line) < 12:
                    continue
                asp = sorted({m.aspect for m in aspect_set.match(tokenize(line))})
                if asp:
                    seen_lines.add(line)
                    desc_units.append(DescriptionUnit(len(desc_units), line, "content", asp))
        info.update(aspects_active=len(aspect_set.aspects), discovered=[d.get("name") for d in discovery_info
                                                                        if "name" in d],
                    transcript_chunks=len(chunk_results), description_units=len(desc_units))

    # ---------------- opinion mentions + clustering ----------------
    progress("cluster_opinions")
    with metrics.stage("cluster_opinions") as info:
        mentions: list[MentionItem] = []
        for r in results:
            if not r.is_relevant:
                continue
            for aspect, s in r.sentiment.aspects.items():
                if s.label == "neutral":
                    continue
                clause = s.clauses[0] if s.clauses else r.input.text
                for pk in (r.product_keys or [None]):
                    mentions.append(MentionItem(r.ref, pk, aspect, s.label, clause, r.features.final_score,
                                                r.input.author_hash, r.features.is_duplicate, r.language))
        m_emb = embedder.embed([m.text for m in mentions]) if mentions else np.zeros((0, embedder.dim), np.float32)
        if ab.use_clustering:
            clusters = cluster_mentions(mentions, m_emb, profile.cluster, use_semantic=True)
        else:
            clusters = []
            for i, m in enumerate(mentions):
                clusters.append(OpinionCluster(f"{m.product_key or '-'}:{m.aspect}:{m.sentiment}:{i}", m.product_key,
                                               m.aspect, m.sentiment, [i], i, 1.0,
                                               0 if m.is_duplicate else 1, {m.language or "und": 1}))
        cluster_of: dict[int, str] = {}
        for c in clusters:
            for i in c.members:
                cluster_of[i] = c.key
        info.update(mentions=len(mentions), clusters=len(clusters),
                    multi_member=sum(1 for c in clusters if len(c.members) > 1))

    # ---------------- aggregation + conflicts ----------------
    progress("detect_conflicts")
    with metrics.stage("detect_conflicts") as info:
        community: dict[tuple, list[CommunityVote]] = defaultdict(list)
        mention_clusters: dict[tuple, set[str]] = defaultdict(set)
        for i, m in enumerate(mentions):
            mention_clusters[(m.product_key, m.aspect)].add(cluster_of.get(i, ""))
        for r in results:
            if not r.is_relevant:
                continue
            for aspect, s in r.sentiment.aspects.items():
                for pk in r.product_keys:
                    community[(pk, aspect)].append(CommunityVote(r.ref, s.label, r.input.author_hash,
                                                                 r.features.is_duplicate, r.features.final_score))
        reviewer: dict[tuple, list[ReviewerVote]] = defaultdict(list)
        for chr_ in chunk_results:
            for aspect, s in chr_.sentiment.aspects.items():
                keys = chr_.product_keys or ([products.products[0].key] if not multi else [])
                for pk in keys:
                    reviewer[(pk, aspect)].append(ReviewerVote(chr_.ref, s.label, s.score))
        desc_counts: Counter = Counter()
        for du in desc_units:
            for a in du.aspects:
                desc_counts[a] += 1
        aggregates: list[AspectAggregate] = []
        keys = set(community) | set(reviewer)
        for p in products.products:
            for a in desc_counts:
                keys.add((p.key, a))
        for (pk, aspect) in keys:
            if pk is None or aspect not in aspect_set.aspects:
                continue
            adef = aspect_set.aspects[aspect]
            agg = aggregate_aspect(pk, aspect, adef.display, adef.origin, community.get((pk, aspect), []),
                                   reviewer.get((pk, aspect), []), desc_counts.get(aspect, 0) if not multi else 0,
                                   sorted(k for k in mention_clusters.get((pk, aspect), set()) if k), cfg.confidence)
            if agg.community.get("opinionated", 0) == 0 and not agg.reviewer.get("mentions") and \
                    agg.community.get("neutral", 0) < 2:
                continue
            aggregates.append(agg)
        aggregates.sort(key=lambda a: a.importance, reverse=True)
        conflicts = detect_conflicts(aggregates, cfg.conflicts)
        info.update(aspects=len(aggregates), conflicts=len(conflicts))

    # ---------------- evidence units ----------------
    evidence: list[EvidenceUnit] = []
    index: dict[tuple[str, int], str] = {}
    comment_cluster: dict[int, str] = {}
    for i, m in enumerate(mentions):
        comment_cluster.setdefault(m.ref, cluster_of.get(i, ""))
    for chr_ in chunk_results:
        key = f"T{len([e for e in evidence if e.source == 'transcript']) + 1}"
        index[("transcript", chr_.ref)] = key
        evidence.append(EvidenceUnit(
            key, "transcript", chr_.ref, chr_.chunk.text, chr_.language, watch_url(video.video_id, chr_.chunk.start),
            start_time=chr_.chunk.start, end_time=chr_.chunk.end, product_keys=chr_.product_keys,
            aspects=[{"aspect": a, "sentiment": s.label} for a, s in chr_.sentiment.aspects.items()],
            score=chr_.importance, flags={"product_inferred": chr_.product_inferred,
                                          "auto_generated_captions": bool(video.transcript_is_generated)}))
    for du in desc_units:
        key = f"D{len([e for e in evidence if e.source == 'description']) + 1}"
        index[("description", du.ref)] = key
        evidence.append(EvidenceUnit(
            key, "description", du.ref, du.text, None, watch_url(video.video_id),
            product_keys=[p.key for p in products.products] if not multi else [],
            aspects=[{"aspect": a, "sentiment": "claim"} for a in du.aspects], score=0.5,
            flags={"description_fact": True, "kind": du.kind, "sponsored_video": parsed_desc.is_sponsored,
                   "has_affiliate_links": parsed_desc.has_affiliate_links}))
    # comments: relevant ones (cap) + every comment referenced by an aggregate / cluster / pick
    referenced: set[int] = set(picks)
    for agg in aggregates:
        referenced.update(agg.top_positive + agg.top_negative + agg.top_neutral + agg.top_mixed)
    for c in clusters:
        referenced.add(mentions[c.representative].ref)
        referenced.update(mentions[i].ref for i in c.members[:20])
    for conf_ in conflicts:
        for side in (conf_.side_a, conf_.side_b):
            referenced.update(side.get("comment_refs", []))
    pool = [r for r in ranked if r.is_relevant][:limits.representative_comments]
    pool_refs = {r.ref for r in pool} | referenced
    for r in sorted((results[i] for i in pool_refs), key=lambda r: r.rank or 0):
        key = f"C{len([e for e in evidence if e.source == 'comment']) + 1}"
        index[("comment", r.ref)] = key
        evidence.append(EvidenceUnit(
            key, "comment", r.ref, r.input.text, r.language, comment_url(video.video_id, r.input.id),
            like_count=r.input.like_count, reply_count=r.input.reply_count, comment_id=r.input.id,
            product_keys=r.product_keys,
            aspects=[{"aspect": a, "sentiment": s.label} for a, s in r.sentiment.aspects.items()],
            cluster_key=comment_cluster.get(r.ref) or None, score=r.features.final_score,
            flags={"claimed_experience": r.experience.label in ("claimed_strong", "claimed"),
                   "usage_days": r.experience.usage_duration_days, "is_reply": r.input.is_reply,
                   "duplicate": r.features.is_duplicate, "comment_type": r.ctype.primary,
                   "injection_suspected": r.spam.injection_suspected},
            embedding=emb[r.ref] if emb.size else None))
    # embed transcript + description evidence (comments reuse their vectors)
    need = [e for e in evidence if e.embedding is None]
    if need:
        vecs = embedder.embed([e.text for e in need])
        for e, v in zip(need, vecs):
            e.embedding = v

    moments = sorted(chunk_results, key=lambda c: c.importance, reverse=True)
    moment_refs = sorted([c.ref for c in moments[:8] if c.importance > 0], key=lambda r: chunk_results[r].chunk.start)

    # ---------------- stats & limitations ----------------
    relevant_langs = language_distribution([r.language for r in results if r.is_relevant])
    stats = {
        "comments_fetched": len(comments),
        "top_level_comments": sum(1 for c in comments if not c.is_reply),
        "replies": sum(1 for c in comments if c.is_reply),
        "comments_reported_by_youtube": video.comment_count_reported,
        "relevant_comments": sum(1 for r in results if r.is_relevant),
        "spam_filtered": sum(1 for r in results if r.spam.score >= cfg.relevance.spam_threshold),
        "duplicates": sum(1 for r in results if r.features.is_duplicate),
        "injection_flagged": sum(1 for r in results if r.spam.injection_suspected),
        "claimed_experience_comments": sum(1 for r in results if r.is_relevant and
                                           r.experience.label in ("claimed_strong", "claimed")),
        "languages": dist,
        "relevant_languages": relevant_langs,
        "comment_types": dict(Counter(r.ctype.primary for r in results).most_common()),
        "transcript_available": bool(chunks),
        "transcript_chunks": len(chunks),
        "transcript_provider": video.transcript_provider,
        "transcript_language": video.transcript_language,
        "transcript_auto_generated": video.transcript_is_generated,
        "transcript_truncated": transcript_truncated,
        "description": parsed_desc.summary(),
        "clusters": len(clusters),
        "aspects": len(aggregates),
        "discovered_aspects": discovery_info,
        "category": category.category,
        "category_confidence": category.confidence,
        "category_scores": dict(list(category.scores.items())[:5]),
        "unassigned_comments": sum(1 for r in results if r.is_relevant and not r.product_keys) if multi else 0,
        "content_language": content_language,
        "product_candidates": products.candidates,
    }
    limitations = build_limitations(video, stats, cfg, embedder, embedding_fallback, multi)
    embedder_info = {"provider": embedder.provider, "model": embedder.model_id, "fallback_reason": embedding_fallback}

    result = CoreResult(video, products, category, aspect_set, discovery_info, results, chunk_results, parsed_desc,
                        desc_units, mentions, clusters, aggregates, conflicts, evidence, picks, moment_refs, stats,
                        limitations, content_language, embedder_info)
    result._index = index  # type: ignore[attr-defined]
    return result


def build_limitations(video: VideoInput, stats: dict, cfg: PipelineConfig, embedder: Embedder,
                      embedding_fallback: str | None, multi: bool) -> list[dict]:
    lim: list[dict] = []
    fetched = stats["comments_fetched"]
    reported = stats.get("comments_reported_by_youtube")
    msg = f"{fetched} comments and replies were analysed"
    if reported:
        msg += f" out of about {reported} reported by YouTube"
    if fetched >= cfg.limits.max_comments:
        msg += f" (capped at {cfg.limits.max_comments}; YouTube returns comments in relevance order)"
    lim.append({"code": "sample_size", "message": msg + "."})
    if video.comments_status == "disabled":
        lim.append({"code": "comments_disabled", "message": "Comments are disabled, so no community evidence exists."})
    if not stats["transcript_available"]:
        lim.append({"code": "transcript_unavailable",
                    "message": "Transcript unavailable: the reviewer's perspective could not be analysed."})
    elif stats.get("transcript_auto_generated"):
        lim.append({"code": "auto_captions", "message": "The transcript comes from auto-generated captions, "
                                                        "which can contain recognition errors."})
    if stats.get("transcript_truncated"):
        lim.append({"code": "transcript_truncated", "message": "The transcript was longer than the processing "
                                                               "limit; later parts were not analysed."})
    other = {k: v for k, v in stats["languages"].items() if k not in SUPPORTED_LEXICON_LANGS and k != "und"}
    if other:
        n = sum(other.values())
        lim.append({"code": "language_coverage", "message": f"{n} comment(s) are in languages with limited support "
                                                            f"({', '.join(sorted(other))}); aspect sentiment for them "
                                                            "may be missed."})
    lim.append({"code": "code_mixing", "message": "Hinglish and code-mixed text is handled with lexicons and "
                                                  "multilingual embeddings; sarcasm and slang can be misread."})
    if stats["duplicates"] or stats["injection_flagged"]:
        lim.append({"code": "manipulation", "message": f"{stats['duplicates']} duplicate/near-duplicate comment(s) "
                                                       f"were counted once and {stats['injection_flagged']} "
                                                       "instruction-like comment(s) were excluded. Coordinated or "
                                                       "bot activity cannot be ruled out."})
    lim.append({"code": "selection_bias", "message": "YouTube commenters are a self-selected audience (fans, "
                                                     "critics, people with problems) and do not represent all "
                                                     "buyers. Counts describe the available comments only."})
    if stats["description"].get("is_sponsored") or video.has_paid_product_placement:
        lim.append({"code": "sponsored", "message": "The video discloses sponsorship or paid promotion; the "
                                                    "reviewer's perspective may be influenced."})
    if stats["description"].get("has_affiliate_links"):
        lim.append({"code": "affiliate", "message": "The description contains affiliate links; they are not "
                                                    "treated as evidence for any product claim."})
    if embedding_fallback:
        lim.append({"code": "embedding_fallback", "message": "The multilingual embedding model was unavailable, "
                                                             "so a character n-gram fallback was used; "
                                                             "cross-language matching is weaker."})
    if multi and stats.get("unassigned_comments"):
        lim.append({"code": "product_assignment", "message": f"{stats['unassigned_comments']} relevant comment(s) "
                                                             "did not name a specific product and were not "
                                                             "assigned to either product."})
    lim.append({"code": "api", "message": "Data comes from the YouTube Data API (public comments only); deleted, "
                                          "held-for-review and very new comments are not included."})
    return lim
