"""Duplicate detection and opinion clustering.

Duplicates
  * exact: aggressive text normalisation (case, punctuation, emoji) -> identical key
  * near: cosine similarity >= the embedding profile's ``near_duplicate`` threshold
  The highest-ranked member is canonical; the others are kept but marked ``is_duplicate`` so a
  copy-paste campaign counts once as independent evidence.

Opinion clusters
  Mentions are grouped by (product, aspect, polarity) first - "battery is amazing" and "battery is
  terrible" are never merged however similar their embeddings - and then split semantically with
  a deterministic centroid-threshold algorithm (single pass in rank order + centroid merge pass),
  which is O(n * k) and needs no cluster count. Each cluster reports its size, the number of
  independent (distinct, non-duplicate) comments, a representative (best-ranked member), and
  cohesion (mean similarity to the centroid).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from app.ml.text import content_hash_key


@dataclass
class DuplicateInfo:
    canonical: dict[int, int]          # index -> canonical index (only for duplicates)
    similarity: dict[int, float]       # index -> similarity to canonical
    exact_group_sizes: dict[int, int]  # index -> size of its exact-duplicate group


def find_duplicates(texts: list[str], order: list[int], embeddings: np.ndarray | None,
                    near_threshold: float, block: int = 2048) -> DuplicateInfo:
    """``order`` lists indices from best to worst; earlier items become canonical."""
    canonical: dict[int, int] = {}
    similarity: dict[int, float] = {}
    groups: dict[str, list[int]] = defaultdict(list)
    for idx in order:
        key = content_hash_key(texts[idx])
        if len(key) >= 4:
            groups[key].append(idx)
    sizes: dict[int, int] = {}
    for members in groups.values():
        for m in members:
            sizes[m] = len(members)
        head = members[0]
        for m in members[1:]:
            canonical[m] = head
            similarity[m] = 1.0
    if embeddings is not None and embeddings.size and len(order) > 1:
        kept: list[int] = []
        for idx in order:
            if idx in canonical:
                continue
            if kept:
                kept_arr = np.asarray(kept)
                best_sim, best_idx = -1.0, -1
                for start in range(0, len(kept_arr), block):
                    chunk = kept_arr[start:start + block]
                    sims = embeddings[chunk] @ embeddings[idx]
                    j = int(np.argmax(sims))
                    if sims[j] > best_sim:
                        best_sim, best_idx = float(sims[j]), int(chunk[j])
                if best_sim >= near_threshold and len(content_hash_key(texts[idx])) >= 8:
                    canonical[idx] = best_idx
                    similarity[idx] = round(best_sim, 4)
                    continue
            kept.append(idx)
    return DuplicateInfo(canonical, similarity, sizes)


@dataclass
class MentionItem:
    """One aspect opinion inside one comment (or transcript chunk)."""

    ref: int                # index of the comment in the analysis list
    product_key: str | None
    aspect: str
    sentiment: str
    text: str               # clause text used for embedding
    score: float            # usefulness score of the parent comment
    author: str | None = None
    is_duplicate: bool = False
    language: str | None = None


@dataclass
class OpinionCluster:
    key: str
    product_key: str | None
    aspect: str
    sentiment: str
    members: list[int] = field(default_factory=list)  # indices into the mention list
    representative: int = -1
    cohesion: float = 0.0
    independent_count: int = 0
    languages: dict[str, int] = field(default_factory=dict)


def cluster_mentions(mentions: list[MentionItem], embeddings: np.ndarray, threshold: float,
                     use_semantic: bool = True) -> list[OpinionCluster]:
    groups: dict[tuple, list[int]] = defaultdict(list)
    for i, m in enumerate(mentions):
        polarity = m.sentiment if m.sentiment in ("positive", "negative") else ("mixed" if m.sentiment == "mixed"
                                                                                else "neutral")
        groups[(m.product_key, m.aspect, polarity)].append(i)

    clusters: list[OpinionCluster] = []
    for (product_key, aspect, polarity), idxs in groups.items():
        idxs = sorted(idxs, key=lambda i: mentions[i].score, reverse=True)
        if not use_semantic or embeddings.size == 0:
            parts = [idxs]
        else:
            parts = _centroid_threshold(idxs, embeddings, threshold)
        for n, members in enumerate(parts):
            c = OpinionCluster(key=f"{product_key or '-'}:{aspect}:{polarity}:{n}", product_key=product_key,
                               aspect=aspect, sentiment=polarity, members=members)
            c.representative = members[0]
            if embeddings.size and len(members) > 1:
                vecs = embeddings[members]
                centroid = vecs.mean(axis=0)
                norm = np.linalg.norm(centroid)
                if norm > 0:
                    centroid /= norm
                c.cohesion = round(float(np.mean(vecs @ centroid)), 4)
            else:
                c.cohesion = 1.0
            refs: set[int] = set()
            authors: set[str] = set()
            for i in members:
                m = mentions[i]
                if m.is_duplicate:
                    continue
                if m.author and m.author in authors:
                    continue
                refs.add(m.ref)
                if m.author:
                    authors.add(m.author)
                if m.language:
                    c.languages[m.language] = c.languages.get(m.language, 0) + 1
            c.independent_count = len(refs)
            clusters.append(c)
    clusters.sort(key=lambda c: (c.independent_count, len(c.members)), reverse=True)
    return clusters


def _centroid_threshold(idxs: list[int], embeddings: np.ndarray, threshold: float) -> list[list[int]]:
    members: list[list[int]] = []
    centroids: list[np.ndarray] = []
    sums: list[np.ndarray] = []
    for i in idxs:
        vec = embeddings[i]
        if centroids:
            sims = np.array([c @ vec for c in centroids])
            j = int(np.argmax(sims))
            if sims[j] >= threshold:
                members[j].append(i)
                sums[j] = sums[j] + vec
                norm = np.linalg.norm(sums[j])
                centroids[j] = sums[j] / norm if norm > 0 else sums[j]
                continue
        members.append([i])
        sums.append(vec.copy())
        centroids.append(vec / (np.linalg.norm(vec) or 1.0))
    # merge pass: clusters whose centroids are themselves similar
    merged = True
    while merged and len(members) > 1:
        merged = False
        for a in range(len(members)):
            for b in range(a + 1, len(members)):
                if float(centroids[a] @ centroids[b]) >= threshold:
                    members[a].extend(members[b])
                    sums[a] = sums[a] + sums[b]
                    norm = np.linalg.norm(sums[a])
                    centroids[a] = sums[a] / norm if norm > 0 else sums[a]
                    del members[b], sums[b], centroids[b]
                    merged = True
                    break
            if merged:
                break
    return members


def silhouette(embeddings: np.ndarray, labels: list[int]) -> float | None:
    """Cosine silhouette score (for evaluation); None when undefined."""
    labels_arr = np.asarray(labels)
    uniq = np.unique(labels_arr)
    if len(uniq) < 2 or len(labels_arr) < 3:
        return None
    dist = 1.0 - embeddings @ embeddings.T
    scores = []
    for i in range(len(labels_arr)):
        same = labels_arr == labels_arr[i]
        same[i] = False
        if not same.any():
            scores.append(0.0)
            continue
        a = dist[i, same].mean()
        b = min(dist[i, labels_arr == other].mean() for other in uniq if other != labels_arr[i])
        scores.append((b - a) / max(a, b) if max(a, b) > 0 else 0.0)
    return float(np.mean(scores))
