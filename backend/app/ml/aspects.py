"""Aspect matching, product-category detection and dynamic aspect discovery.

Aspects are not a fixed list. For each video:

1. the product category is detected (title/tags/description/transcript/comments vote),
2. the category's ontology aspects plus generic aspects become the active set,
3. ``discover_aspects`` mines further aspect candidates from the evidence: noun-like tokens and
   bigrams that co-occur with opinion words across several independent texts and are not already
   covered. Candidates that match another category's vocabulary reuse that ontology aspect;
   the rest become new ``discovered`` aspects (optionally merged into an existing aspect when a
   multilingual embedding says they mean the same thing).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable

import numpy as np

from app.ml.lexicon import STOPWORDS, AspectDef, OpinionLexicon, load_ontology, load_opinion_lexicon
from app.ml.text import tokenize

SOURCE_WEIGHTS = {"title": 3.0, "tags": 1.5, "description": 1.0, "transcript": 1.0, "comments": 0.3}


@dataclass(frozen=True)
class AspectMatch:
    aspect: str
    start: int
    end: int  # exclusive
    kind: str  # term | implicit | problem
    term: tuple[str, ...]


@dataclass
class AspectSet:
    aspects: dict[str, AspectDef]
    index: dict[tuple[str, ...], tuple[str, str]] = field(default_factory=dict)
    max_len: int = 1

    @classmethod
    def build(cls, aspect_defs: Iterable[AspectDef]) -> "AspectSet":
        aspects: dict[str, AspectDef] = {}
        index: dict[tuple[str, ...], tuple[str, str]] = {}
        for adef in aspect_defs:
            if adef.name in aspects:
                continue
            aspects[adef.name] = adef
            problems = set(adef.problems)
            for kind, terms in (("implicit", adef.implicit), ("term", adef.terms), ("problem", adef.problems)):
                for term in terms:
                    if term in index:
                        continue
                    index[term] = (adef.name, "problem" if term in problems else kind)
        max_len = max([len(t) for t in index] + [1])
        return cls(aspects, index, max_len)

    def match(self, tokens: list[str]) -> list[AspectMatch]:
        """Greedy longest-match, left to right; never crosses a ',' marker."""
        out: list[AspectMatch] = []
        i, n = 0, len(tokens)
        while i < n:
            if tokens[i] == ",":
                i += 1
                continue
            found = None
            for length in range(min(self.max_len, n - i), 0, -1):
                window = tuple(tokens[i:i + length])
                if "," in window:
                    continue
                hit = self.index.get(window)
                if hit:
                    found = AspectMatch(hit[0], i, i + length, hit[1], window)
                    break
            if found:
                out.append(found)
                i = found.end
            else:
                i += 1
        return out

    def names(self) -> list[str]:
        return list(self.aspects)


def ontology_aspects(category: str) -> list[AspectDef]:
    aspects, categories, generic = load_ontology()
    cat = categories.get(category) or categories["generic"]
    names = list(cat.aspects) + [g for g in generic if g not in cat.aspects]
    return [aspects[n] for n in names]


def build_aspect_set(category: str, extra: Iterable[AspectDef] = ()) -> AspectSet:
    return AspectSet.build(list(ontology_aspects(category)) + list(extra))


@lru_cache(maxsize=1)
def _all_terms_index() -> dict[tuple[str, ...], str]:
    aspects, _, _ = load_ontology()
    index: dict[tuple[str, ...], str] = {}
    for adef in aspects.values():
        for term in adef.terms + adef.implicit + adef.problems:
            index.setdefault(term, adef.name)
    return index


# --------------------------------------------------------------------------------------------
# Category detection
# --------------------------------------------------------------------------------------------


def _ngram_counts(tokens: list[str], max_n: int = 3) -> Counter:
    counts: Counter = Counter()
    for n in range(1, max_n + 1):
        for i in range(len(tokens) - n + 1):
            counts[tuple(tokens[i:i + n])] += 1
    return counts


@dataclass
class CategoryResult:
    category: str
    confidence: float
    scores: dict[str, float]


def detect_category(sources: dict[str, str | list[str]]) -> CategoryResult:
    """``sources`` maps source name (title/tags/description/transcript/comments) to text(s)."""
    _, categories, _ = load_ontology()
    aspects, _, _ = load_ontology()
    scores: dict[str, float] = defaultdict(float)
    for source, value in sources.items():
        texts = value if isinstance(value, list) else [value]
        weight = SOURCE_WEIGHTS.get(source, 0.5)
        counts: Counter = Counter()
        for text in texts:
            counts.update(_ngram_counts(tokenize(text or "")))
        for name, cat in categories.items():
            if name == "generic":
                continue
            strong = sum(min(counts.get(t, 0), 5) for t in cat.strong)
            weak = sum(min(counts.get(t, 0), 5) for t in cat.weak)
            # category-specific aspect vocabulary (not shared generic aspects) adds a small vote
            vocab = 0
            for aname in cat.aspects:
                for term in aspects[aname].terms:
                    vocab += min(counts.get(term, 0), 3)
            cap = 5.0 if source in ("comments", "transcript") else 3.0
            scores[name] += weight * (2.0 * strong + 0.5 * weak + 0.1 * min(vocab, 30) / cap)
    if not scores or max(scores.values()) < 1.0:
        return CategoryResult("generic", 0.3, dict(scores))
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_name, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = (top - second) / top if top > 0 else 0.0
    confidence = round(min(1.0, 0.5 * margin + 0.5 * min(1.0, top / 8.0)), 3)
    return CategoryResult(top_name, confidence, {k: round(v, 2) for k, v in ranked})


# --------------------------------------------------------------------------------------------
# Dynamic aspect discovery
# --------------------------------------------------------------------------------------------

_SLUG_RE = re.compile(r"[^a-z0-9ऀ-ॿ]+")


def slugify(text: str) -> str:
    return _SLUG_RE.sub("_", text.lower()).strip("_")[:40] or "aspect"


@dataclass
class DiscoveryResult:
    new_aspects: list[AspectDef]
    candidates: list[tuple[str, int]]
    merged: dict[str, str]


def discover_aspects(texts: list[str], active: AspectSet, *, exclude_tokens: set[str] | None = None,
                     min_mentions: int = 3, max_new: int = 8, embedder=None,
                     merge_threshold: float = 0.6, lexicon: OpinionLexicon | None = None) -> DiscoveryResult:
    """Mine aspect candidates that sit near opinion words in at least ``min_mentions`` texts."""
    lex = lexicon or load_opinion_lexicon()
    exclude = set(exclude_tokens or set())
    blocked = (STOPWORDS | set(lex.words) | set(lex.contextual) | set(lex.intensifiers) | lex.negators_pre
               | lex.question_words | lex.pronouns | lex.coordinators | exclude)
    df_uni: Counter = Counter()
    df_bi: Counter = Counter()
    for text in texts:
        tokens = tokenize(text)
        if not tokens:
            continue
        covered = set()
        for m in active.match(tokens):
            covered.update(range(m.start, m.end))
        opinion_pos = [i for i, t in enumerate(tokens) if t in lex.words or t in lex.contextual]
        if not opinion_pos:
            continue
        seen_u: set[str] = set()
        seen_b: set[tuple[str, str]] = set()
        for p in opinion_pos:
            for i in range(max(0, p - 3), min(len(tokens), p + 4)):
                tok = tokens[i]
                if (i in covered or i == p or tok in blocked or len(tok) < 3 or not tok.isalpha()
                        or (tok.endswith("ly") and len(tok) > 4) or tok.endswith("ing")):
                    continue
                seen_u.add(tok)
                if i + 1 < len(tokens):
                    nxt = tokens[i + 1]
                    if (i + 1) not in covered and nxt not in blocked and len(nxt) >= 3 and nxt.isalpha():
                        seen_b.add((tok, nxt))
        df_uni.update(seen_u)
        df_bi.update(seen_b)

    all_terms = _all_terms_index()
    aspects, _, _ = load_ontology()
    candidates: list[tuple[tuple[str, ...], int]] = []
    for bigram, count in df_bi.items():
        if count >= min_mentions:
            candidates.append((bigram, count))
    used_in_bigrams = {tok for bg, c in candidates for tok in bg}
    for tok, count in df_uni.items():
        if count >= min_mentions and not (tok in used_in_bigrams and count < 1.6 * max(
                c for bg, c in candidates if tok in bg)):
            candidates.append(((tok,), count))
    candidates.sort(key=lambda kv: kv[1], reverse=True)

    new_aspects: dict[str, AspectDef] = {}
    merged: dict[str, str] = {}
    active_names = list(active.aspects)
    label_vecs = None
    if embedder is not None and active_names:
        labels = [active.aspects[n].display for n in active_names]
        label_vecs = embedder.embed(labels)
    for term, count in candidates:
        if len(new_aspects) >= max_new:
            break
        phrase = " ".join(term)
        cross = all_terms.get(term)
        if cross and cross not in active.aspects:
            base = aspects[cross]
            new_aspects.setdefault(cross, AspectDef(base.name, base.display, base.display_hi, base.terms,
                                                    base.implicit, base.problems, origin="ontology_cross"))
            continue
        if cross:
            continue
        if label_vecs is not None:
            vec = embedder.embed([phrase])[0]
            sims = label_vecs @ vec
            best = int(np.argmax(sims))
            if float(sims[best]) >= merge_threshold:
                merged[phrase] = active_names[best]
                continue
        name = slugify(phrase)
        if name in active.aspects or name in new_aspects:
            continue
        new_aspects[name] = AspectDef(name=name, display=phrase.title(), display_hi=phrase, terms=(term,),
                                      origin="discovered")
    return DiscoveryResult(list(new_aspects.values()),
                           [(" ".join(t), c) for t, c in candidates[:30]], merged)
