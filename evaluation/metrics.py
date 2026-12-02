"""Evaluation metrics (dependency-free so results are reproducible anywhere)."""

from __future__ import annotations

import math
import random
import re
from collections import Counter, defaultdict
from typing import Hashable, Iterable, Sequence


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4), "support": tp + fn}


def binary_prf(gold: Sequence[bool], pred: Sequence[bool]) -> dict[str, float]:
    tp = sum(1 for g, p in zip(gold, pred) if g and p)
    fp = sum(1 for g, p in zip(gold, pred) if not g and p)
    fn = sum(1 for g, p in zip(gold, pred) if g and not p)
    return prf(tp, fp, fn)


def set_prf(gold: Iterable[set], pred: Iterable[set]) -> dict[str, float]:
    tp = fp = fn = 0
    for g, p in zip(gold, pred):
        tp += len(g & p)
        fp += len(p - g)
        fn += len(g - p)
    return prf(tp, fp, fn)


def accuracy_macro_f1(gold: Sequence[Hashable], pred: Sequence[Hashable]) -> dict[str, float]:
    if not gold:
        return {"accuracy": 0.0, "macro_f1": 0.0, "n": 0}
    acc = sum(1 for g, p in zip(gold, pred) if g == p) / len(gold)
    labels = sorted(set(gold) | set(pred), key=str)
    f1s = []
    per_label = {}
    for lab in labels:
        tp = sum(1 for g, p in zip(gold, pred) if g == lab and p == lab)
        fp = sum(1 for g, p in zip(gold, pred) if g != lab and p == lab)
        fn = sum(1 for g, p in zip(gold, pred) if g == lab and p != lab)
        m = prf(tp, fp, fn)
        per_label[str(lab)] = m
        if lab in set(gold):
            f1s.append(m["f1"])
    return {"accuracy": round(acc, 4), "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0, "n": len(gold),
            "per_label": per_label}


def confusion(gold: Sequence[Hashable], pred: Sequence[Hashable]) -> dict[str, dict[str, int]]:
    table: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for g, p in zip(gold, pred):
        table[str(g)][str(p)] += 1
    return {g: dict(row) for g, row in table.items()}


# ------------------------------------------------------------------ ranking
def dcg(gains: Sequence[float]) -> float:
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(ranked_gains: Sequence[float], all_gains: Sequence[float], k: int) -> float:
    ideal = sorted(all_gains, reverse=True)[:k]
    denom = dcg(ideal)
    return dcg(list(ranked_gains)[:k]) / denom if denom > 0 else 0.0


def precision_at_k(ranked_relevant: Sequence[bool], k: int) -> float:
    top = list(ranked_relevant)[:k]
    return sum(top) / k if k else 0.0


def recall_at_k(ranked_relevant: Sequence[bool], total_relevant: int, k: int) -> float:
    return sum(list(ranked_relevant)[:k]) / total_relevant if total_relevant else 0.0


def reciprocal_rank(ranked_relevant: Sequence[bool]) -> float:
    for i, rel in enumerate(ranked_relevant):
        if rel:
            return 1.0 / (i + 1)
    return 0.0


# ------------------------------------------------------------------ clustering
def _comb2(n: int) -> int:
    return n * (n - 1) // 2


def adjusted_rand_index(gold: Sequence[Hashable], pred: Sequence[Hashable]) -> float:
    n = len(gold)
    if n < 2:
        return 0.0
    contingency = Counter(zip(gold, pred))
    a = Counter(gold)
    b = Counter(pred)
    sum_comb = sum(_comb2(v) for v in contingency.values())
    sum_a = sum(_comb2(v) for v in a.values())
    sum_b = sum(_comb2(v) for v in b.values())
    expected = sum_a * sum_b / _comb2(n)
    max_index = (sum_a + sum_b) / 2
    if max_index == expected:
        return 1.0 if sum_comb == expected else 0.0
    return (sum_comb - expected) / (max_index - expected)


def purity(gold: Sequence[Hashable], pred: Sequence[Hashable]) -> float:
    clusters: dict[Hashable, Counter] = defaultdict(Counter)
    for g, p in zip(gold, pred):
        clusters[p][g] += 1
    return sum(c.most_common(1)[0][1] for c in clusters.values()) / len(gold) if gold else 0.0


# ------------------------------------------------------------------ summaries
_TOK = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOK.findall(text or "")]


def rouge_n(reference: str, candidate: str, n: int = 1) -> dict[str, float]:
    def grams(tokens: list[str]) -> Counter:
        return Counter(tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1))

    ref, cand = grams(_tokens(reference)), grams(_tokens(candidate))
    overlap = sum((ref & cand).values())
    p = overlap / max(1, sum(cand.values()))
    r = overlap / max(1, sum(ref.values()))
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


def rouge_l(reference: str, candidate: str) -> dict[str, float]:
    a, b = _tokens(reference), _tokens(candidate)
    if not a or not b:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    lcs = prev[-1]
    p, r = lcs / len(b), lcs / len(a)
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


# ------------------------------------------------------------------ statistics
def bootstrap_diff(a: Sequence[float], b: Sequence[float], iterations: int = 5000, seed: int = 13) -> dict:
    """Paired bootstrap of mean(a - b): mean difference, 95% CI and the share of resamples <= 0."""
    diffs = [x - y for x, y in zip(a, b)]
    if not diffs:
        return {"mean_diff": 0.0, "ci95": [0.0, 0.0], "p_le_0": 1.0, "n": 0}
    rng = random.Random(seed)
    means = []
    for _ in range(iterations):
        sample = [diffs[rng.randrange(len(diffs))] for _ in diffs]
        means.append(sum(sample) / len(sample))
    means.sort()
    lo, hi = means[int(0.025 * iterations)], means[int(0.975 * iterations) - 1]
    return {"mean_diff": round(sum(diffs) / len(diffs), 4), "ci95": [round(lo, 4), round(hi, 4)],
            "p_le_0": round(sum(1 for m in means if m <= 0) / iterations, 4), "n": len(diffs)}


def mean(values: Iterable[float]) -> float:
    vals = list(values)
    return round(sum(vals) / len(vals), 4) if vals else 0.0
