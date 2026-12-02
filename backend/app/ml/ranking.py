"""Comment usefulness ranking.

Each comment gets interpretable feature scores in [0, 1]:

* ``semantic_relevance``  - embedding similarity to a product/aspect query profile, percentile-
  normalised within the video, blended with lexical evidence (aspect or product mentions)
* ``information_density`` - content words, aspects and opinions covered, specifics
* ``experience``          - claimed-usage signal (see app/ml/experience.py)
* ``specificity``         - numbers with units, durations, named comparisons, technical terms
* ``popularity``          - log-scaled, age-adjusted likes + replies, normalised per video
* ``novelty``             - computed during selection (MMR): 1 - max similarity to already-picked

``final = sum(w_i * f_i) / sum(enabled w_i)`` then multiplied by ``(1 - spam)``, the comment-type
multiplier and a duplicate penalty. Weights live in configs/config.yaml and are engineering
defaults - tune them with the evaluation harness. Popularity has a small weight by design: a
popular "great video bro" must rank below an informative experience report.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np

from app.core.config import AblationCfg, ScoringCfg
from app.ml.text import tokenize

_SPEC_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s?(?:mah|wh|w|gb|tb|mb|ghz|hz|mp|nm|nits|inch|inches|mm|kg|g|fps|k|db|hrs?|hours?|"
    r"mins?|minutes?|days?|weeks?|months?|years?|%|l|litres?|rpm|°c|degrees?|kmpl|km|rs|inr|₹|\$|din|mahine|saal|"
    r"ghante|घंटे|दिन|महीने|साल)\b|₹\s?\d+|\$\s?\d+|\brs\.?\s?\d+", re.I)
_COMPARE_RE = re.compile(r"\b(than|vs|compared|better|worse|se better|se achha|se behtar|बेहतर)\b", re.I)
_TECH_RE = re.compile(r"\b(update|firmware|benchmark|antutu|geekbench|fps|throttl\w*|ois|eis|ufs|lpddr\w*|hdr|"
                      r"amoled|ltpo|pwm|bluetooth|codec|ldac|aac|anc|ip6\d|wifi|5g|snapdragon|dimensity|ryzen|"
                      r"intel|rtx|ssd|rpm|inverter)\b", re.I)


@dataclass
class CommentFeatures:
    semantic_relevance: float = 0.0
    lexical_relevance: float = 0.0
    relevance: float = 0.0
    information_density: float = 0.0
    experience: float = 0.0
    specificity: float = 0.0
    popularity: float = 0.0
    novelty: float = 1.0
    spam: float = 0.0
    type_multiplier: float = 1.0
    duplicate_similarity: float = 0.0
    is_duplicate: bool = False
    base_score: float = 0.0
    final_score: float = 0.0
    extras: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


def information_density(text: str, n_aspects: int, n_opinions: int, specificity: float) -> float:
    tokens = [t for t in tokenize(text) if len(t) > 1]
    n = len(tokens)
    if n == 0:
        return 0.0
    from app.ml.lexicon import STOPWORDS

    content = sum(1 for t in tokens if t not in STOPWORDS)
    length_part = min(1.0, content / 18.0)
    aspect_part = min(1.0, n_aspects / 3.0)
    opinion_part = min(1.0, n_opinions / 3.0)
    score = 0.35 * length_part + 0.3 * aspect_part + 0.2 * opinion_part + 0.15 * specificity
    if n <= 3:
        score *= 0.5
    return round(min(1.0, score), 4)


def specificity(text: str, mentions_other_product: bool = False) -> float:
    hits = len(_SPEC_RE.findall(text or ""))
    hits += 1 if (_COMPARE_RE.search(text or "") and mentions_other_product) else 0
    hits += min(2, len(_TECH_RE.findall(text or "")))
    return round(min(1.0, hits / 3.0), 4)


def popularity_scores(likes: list[int], replies: list[int], published: list[datetime | None],
                      cfg: ScoringCfg, now: datetime | None = None) -> list[float]:
    """Log-scaled, age-adjusted engagement, normalised to [0, 1] by the video's maximum."""
    now = now or datetime.now(timezone.utc)
    raw: list[float] = []
    for lk, rp, pub in zip(likes, replies, published):
        age_days = 30.0
        if pub is not None:
            pub = pub if pub.tzinfo else pub.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (now - pub).total_seconds() / 86400)
        age_factor = (1 + age_days / 30.0) ** cfg.popularity.age_exponent
        value = (math.log1p(max(0, lk)) + cfg.popularity.reply_weight * math.log1p(max(0, rp))) / age_factor
        raw.append(value)
    top = max(raw, default=0.0)
    if top <= 0:
        return [0.0 for _ in raw]
    return [round(v / top, 4) for v in raw]


def percentile_normalise(values: np.ndarray) -> np.ndarray:
    """Map raw similarities to [0, 1] using the video's own 10th/90th percentiles (model-agnostic)."""
    if values.size == 0:
        return values
    lo, hi = np.percentile(values, 10), np.percentile(values, 90)
    if hi - lo < 1e-6:
        return np.clip(values - lo + 0.5, 0, 1)
    return np.clip((values - lo) / (hi - lo), 0, 1)


def combine(features: CommentFeatures, cfg: ScoringCfg, ablation: AblationCfg) -> float:
    w = cfg.weights
    parts = [
        # relevance is always scored; the ablation switch removes its *semantic* part upstream
        (w.semantic_relevance, features.relevance, True),
        (w.information_density, features.information_density, ablation.use_information_density),
        (w.experience, features.experience, ablation.use_experience),
        (w.specificity, features.specificity, ablation.use_specificity),
        (w.popularity, features.popularity, ablation.use_popularity),
    ]
    num = sum(weight * value for weight, value, on in parts if on)
    den = sum(weight for weight, _value, on in parts if on)
    base = num / den if den > 0 else 0.0
    base *= (1.0 - features.spam) * features.type_multiplier
    if features.is_duplicate:
        base *= 1.0 - cfg.duplicate_penalty * features.duplicate_similarity
    return round(base, 5)


def mmr_select(candidates: list[int], base_scores: np.ndarray, embeddings: np.ndarray, k: int,
               novelty_weight: float, use_novelty: bool = True) -> tuple[list[int], dict[int, float]]:
    """Greedy maximal-marginal-relevance selection. Returns picked indices and their novelty."""
    picked: list[int] = []
    novelty: dict[int, float] = {}
    if not candidates:
        return picked, novelty
    remaining = list(candidates)
    max_sim = np.zeros(len(base_scores), dtype=np.float32)
    while remaining and len(picked) < k:
        if use_novelty and picked:
            scores = [(base_scores[i] * (1 - novelty_weight) + novelty_weight * (1 - max(0.0, float(max_sim[i]))) *
                       base_scores[i] ** 0.5, i) for i in remaining]
        else:
            scores = [(base_scores[i], i) for i in remaining]
        _, best = max(scores)
        novelty[best] = round(1 - max(0.0, float(max_sim[best])), 4) if picked else 1.0
        picked.append(best)
        remaining.remove(best)
        if embeddings.size:
            sims = embeddings @ embeddings[best]
            max_sim = np.maximum(max_sim, sims)
    return picked, novelty
