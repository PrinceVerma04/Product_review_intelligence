"""Aspect-level sentiment: Aspect -> Sentiment -> Evidence.

Lexicon backend (default, fully offline, multilingual):

* text is split into clauses on sentence punctuation and contrastive connectors
  (but / however / lekin / magar / लेकिन ...), so "camera is excellent but battery drains fast"
  yields camera=positive and battery=negative;
* opinion words/phrases are linked to the nearest aspect mention with an asymmetric cost
  (opinions usually follow the aspect in both English "camera is great" and Hindi "camera achha
  hai"; a preceding opinion must be adjacent: "great camera"); a ',' adds cost;
* coordinated aspects ("camera, battery and display are great") share the opinion;
* negation before (English "not good", "no heating") and after (Hindi "achha nahi", "heat nahi
  hota") flips polarity; intensifiers/diminishers scale it;
* "problem" aspects (heating, lag, noise ...) are intrinsically negative unless negated or
  quantified as low ("heating kam hai", "well controlled");
* questions are dampened ("is the battery good?" is not a positive opinion);
* aspect-dependent words (high, low, cheap, heavy, fast ...) are resolved per aspect.

Hybrid backend: adds a multilingual transformer (``cardiffnlp/twitter-xlm-roberta-base-sentiment``)
for clauses with a single target, averaged with the lexicon score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.ml.aspects import AspectMatch, AspectSet
from app.ml.lexicon import OpinionLexicon, load_opinion_lexicon
from app.ml.text import normalize, split_clauses_marked, tokenize_with_punct
from app.services.description import PRICE_RE

POS_T = 0.2
NEG_T = -0.2
MIXED_T = 0.3
FLIP = 0.75
PROBLEM_BASE = -0.6
MISSING_BASE = -0.45
MISSING_MARKERS = {"no", "without", "lacks", "lacking", "missing", "bina", "बिना"}
_TAG_PARTICLE_PREV = {"hai", "hain", "ho", "tha", "thi", "है", "हैं"}


@dataclass
class OpinionHit:
    start: int
    end: int
    term: str
    base: float
    score: float = 0.0
    negated: bool = False
    kind: str = "word"  # word | phrase | contextual | problem
    aspect: str | None = None


@dataclass
class ClauseAnalysis:
    text: str
    aspects: list[AspectMatch]
    opinions: list[OpinionHit]
    is_question: bool
    general_score: float = 0.0
    contributions: dict[str, list[float]] = field(default_factory=dict)


@dataclass
class AspectSentiment:
    aspect: str
    score: float
    label: str
    positive: float
    negative: float
    clauses: list[str]
    opinion_terms: list[str]
    mentions: int


@dataclass
class TextSentiment:
    aspects: dict[str, AspectSentiment]
    overall_score: float
    overall_label: str
    clauses: list[ClauseAnalysis]

    @property
    def has_opinion(self) -> bool:
        return any(c.opinions for c in self.clauses)


CONTRAST_WEIGHT = {"single": 1.0, "pre": 0.8, "post": 1.2}  # "but"-rule: the post-contrast clause dominates


def label_for(score: float, pos: float = 0.0, neg: float = 0.0) -> str:
    if pos >= MIXED_T and neg <= -MIXED_T and min(pos, -neg) / max(pos, -neg) >= 0.5:
        return "mixed"
    if score > POS_T:
        return "positive"
    if score < NEG_T:
        return "negative"
    return "neutral"


def _clip(x: float) -> float:
    return max(-1.0, min(1.0, x))


class AspectSentimentAnalyzer:
    def __init__(self, aspect_set: AspectSet, lexicon: OpinionLexicon | None = None, transformer: Any = None,
                 transformer_min_confidence: float = 0.75) -> None:
        self.aspects = aspect_set
        self.lex = lexicon or load_opinion_lexicon()
        self.transformer = transformer
        # hybrid mode: confidence the transformer needs to give polarity to an aspect the lexicon left neutral
        self.transformer_min_confidence = transformer_min_confidence

    # ------------------------------------------------------------------------------------
    def _find_opinions(self, tokens: list[str], matches: list[AspectMatch]) -> list[OpinionHit]:
        lex = self.lex
        problem_spans = {i for m in matches if m.kind == "problem" for i in range(m.start, m.end)}
        hits: list[OpinionHit] = []
        i, n = 0, len(tokens)
        while i < n:
            if tokens[i] == ",":
                i += 1
                continue
            matched = False
            for length in range(min(lex.max_phrase_len, n - i), 1, -1):
                window = tuple(tokens[i:i + length])
                if "," in window:
                    continue
                if window in lex.phrases:
                    hits.append(OpinionHit(i, i + length, " ".join(window), lex.phrases[window], kind="phrase"))
                    i += length
                    matched = True
                    break
            if matched:
                continue
            tok = tokens[i]
            if i not in problem_spans:
                if tok in lex.contextual:
                    hits.append(OpinionHit(i, i + 1, tok, lex.contextual[tok].get("default", 0.0), kind="contextual"))
                elif tok in lex.words and lex.words[tok] != 0.0:
                    hits.append(OpinionHit(i, i + 1, tok, lex.words[tok]))
            i += 1
        # a missing feature is a complaint: "no eSIM", "no charger in the box", "bina charger".
        # Problem aspects are excluded: "no heating" is a negated problem (positive), handled below.
        for m in matches:
            if m.kind == "problem" or m.start == 0 or tokens[m.start - 1] not in MISSING_MARKERS:
                continue
            if not any(h.start < m.end and m.start < h.end for h in hits):
                hits.append(OpinionHit(m.start - 1, m.end, f"no {' '.join(m.term)}", MISSING_BASE, kind="missing",
                                       aspect=m.aspect))
        # intrinsic polarity of problem mentions (heating, lag, noise ...)
        for m in matches:
            if m.kind == "problem":
                overlapping = any(h.start < m.end and m.start < h.end for h in hits)
                if not overlapping:
                    hits.append(OpinionHit(m.start, m.end, " ".join(m.term), PROBLEM_BASE, kind="problem",
                                           aspect=m.aspect))
        hits.sort(key=lambda h: h.start)
        return hits

    def _negated(self, tokens: list[str], hit: OpinionHit) -> bool:
        lex = self.lex
        pre = False
        for j in range(hit.start - 1, max(-1, hit.start - 4), -1):
            if tokens[j] == ",":
                break
            if tokens[j] in lex.negators_pre:
                pre = True
                break
        post = False
        for j in range(hit.end, min(len(tokens), hit.end + 3)):
            tok = tokens[j]
            if tok == ",":
                break
            if (tok,) in lex.negators_post or tok in ("nahi", "नहीं"):
                if tok in ("na", "ना", "न") and j > 0 and tokens[j - 1] in _TAG_PARTICLE_PREV:
                    continue
                post = True
                break
        return pre != post  # double negation cancels

    def _modifier(self, tokens: list[str], hit: OpinionHit) -> float:
        factor = 1.0
        for j in range(hit.start - 1, max(-1, hit.start - 3), -1):
            tok = tokens[j]
            if tok == ",":
                break
            if tok in self.lex.intensifiers:
                factor *= self.lex.intensifiers[tok]
                break
            if (tok,) in self.lex.diminishers:
                factor *= self.lex.diminishers[(tok,)]
                break
            if j >= 1 and (tokens[j - 1], tok) in self.lex.diminishers:
                factor *= self.lex.diminishers[(tokens[j - 1], tok)]
                break
        return factor

    def _problem_quantity(self, tokens: list[str], hit: OpinionHit) -> float:
        """For problem mentions: 'kam/low/controlled' -> positive, 'zyada/lot/severe' -> stronger."""
        lo, hi = max(0, hit.start - 3), min(len(tokens), hit.end + 3)
        window = tokens[lo:hi]
        joined = tuple(window)
        for phrase in self.lex.quantity_low:
            k = len(phrase)
            if any(joined[i:i + k] == phrase for i in range(len(joined) - k + 1)):
                return -0.85  # flips -0.6 into about +0.5
        if any(tok in self.lex.quantity_high for tok in window):
            return 1.3
        return 1.0

    # ------------------------------------------------------------------------------------
    def _assign(self, tokens: list[str], hit: OpinionHit, matches: list[AspectMatch]) -> list[str]:
        if hit.aspect:
            return [hit.aspect]
        if not matches:
            return []

        def commas_between(a: int, b: int) -> int:
            return sum(1 for t in tokens[min(a, b):max(a, b)] if t == ",")

        best: tuple[float, int] | None = None
        for idx, m in enumerate(matches):
            if m.start < hit.end and hit.start < m.end:
                cost = 0.0
            elif m.end <= hit.start:  # aspect precedes opinion: "battery is great"
                cost = (hit.start - m.end) + 1 + 3 * commas_between(m.end, hit.start)
            else:  # opinion precedes aspect: "great battery"
                gap = m.start - hit.end
                if gap > 3:
                    continue
                cost = gap + 2.5 + 3 * commas_between(hit.end, m.start)
            if best is None or cost < best[0]:
                best = (cost, idx)
        if best is None or best[0] > 9:
            return []
        chosen = best[1]
        assigned = [matches[chosen].aspect]
        coord = self.lex.coordinators
        # walk left/right over coordinated aspect lists: "camera, battery and display are great"
        for direction in (-1, 1):
            j = chosen
            while 0 <= j + direction < len(matches):
                a, b = (matches[j + direction], matches[j]) if direction < 0 else (matches[j], matches[j + direction])
                between = tokens[a.end:b.start]
                if all(t in coord for t in between) and len(between) <= 3:
                    nxt = matches[j + direction]
                    if nxt.aspect not in assigned:
                        assigned.append(nxt.aspect)
                    j += direction
                else:
                    break
        return assigned

    def _is_question(self, clause: str, tokens: list[str], hint: bool = False) -> tuple[bool, float]:
        words = [t for t in tokens if t != ","]
        if hint or clause.rstrip().endswith("?") or (words and words[0] in self.lex.question_words):
            if words and words[0] in ("why", "kyun", "क्यों"):
                return True, 0.8
            return True, 0.2
        return False, 1.0

    # ------------------------------------------------------------------------------------
    def analyze_clause(self, clause: str, previous_aspects: list[str] | None = None,
                       question: bool = False, position: str = "single",
                       previous_opinionated: list[str] | None = None) -> ClauseAnalysis:
        norm = normalize(clause)
        tokens = tokenize_with_punct(norm)
        matches = self.aspects.match(tokens)
        if "price" in self.aspects.aspects and not any(m.aspect == "price" for m in matches) and PRICE_RE.search(clause):
            pos = next((i for i, t in enumerate(tokens) if t[:1].isdigit()), max(0, len(tokens) - 1))
            matches.append(AspectMatch("price", pos, pos + 1, "term", ("<price>",)))
        matches.sort(key=lambda m: m.start)
        opinions = self._find_opinions(tokens, matches)
        is_q, q_factor = self._is_question(clause, tokens, question)
        analysis = ClauseAnalysis(clause, matches, opinions, is_q)
        first_word = next((t for t in tokens if t != ","), "")
        for hit in opinions:
            targets = self._assign(tokens, hit, matches)
            # anaphora: "Battery is great. It lasts all day." -> second clause is about battery
            if (not targets and not matches and previous_aspects and len(previous_aspects) == 1
                    and first_word in self.lex.pronouns):
                targets = list(previous_aspects)
            # contrast continuation: "it got slightly warm, but nothing I'd call uncomfortable"
            if (not targets and not matches and position == "post" and previous_opinionated
                    and len(previous_opinionated) == 1):
                targets = list(previous_opinionated)
            base = hit.base
            if hit.kind == "contextual":
                term = hit.term
                ctx = self.lex.contextual.get(term, {})
                base = ctx.get(targets[0], ctx.get("default", 0.0)) if targets else ctx.get("default", 0.0)
            score = base * self._modifier(tokens, hit)
            if hit.kind == "problem":
                score *= self._problem_quantity(tokens, hit)
            if hit.kind != "missing" and self._negated(tokens, hit):
                hit.negated = True
                score = -score * FLIP
            score *= q_factor * CONTRAST_WEIGHT.get(position, 1.0)
            hit.score = _clip(score)
            if targets:
                for target in targets:
                    analysis.contributions.setdefault(target, []).append(hit.score)
                hit.aspect = targets[0]
            else:
                analysis.general_score += hit.score
        self._merge_adjacent(analysis)
        for m in matches:
            analysis.contributions.setdefault(m.aspect, [])
        return analysis

    @staticmethod
    def _merge_adjacent(analysis: ClauseAnalysis) -> None:
        """Adjacent same-polarity opinion words on one target ("smeary mess", "really bad terrible")
        express one judgement: keep the strongest instead of summing them."""
        hits = sorted((h for h in analysis.opinions if h.kind != "problem"), key=lambda h: h.start)
        drop: set[int] = set()
        for a, b in zip(hits, hits[1:]):
            if (b.start - a.end <= 1 and a.aspect == b.aspect and a.score * b.score > 0):
                weaker = a if abs(a.score) < abs(b.score) else b
                drop.add(id(weaker))
        if not drop:
            return
        for h in hits:
            if id(h) not in drop:
                continue
            if h.aspect and h.score in analysis.contributions.get(h.aspect, []):
                analysis.contributions[h.aspect].remove(h.score)
            elif not h.aspect:
                analysis.general_score -= h.score
            h.score = 0.0

    def analyze(self, text: str) -> TextSentiment:
        clauses: list[ClauseAnalysis] = []
        prev: list[str] = []
        prev_opinionated: list[str] = []
        for clause, is_q, position in split_clauses_marked(text or ""):
            ca = self.analyze_clause(clause, prev, is_q, position, prev_opinionated)
            clauses.append(ca)
            if ca.aspects:
                prev = sorted({m.aspect for m in ca.aspects})
            prev_opinionated = sorted(a for a, scores in ca.contributions.items() if scores)
        if self.transformer is not None:
            self._blend_transformer(clauses)
        return self._aggregate(clauses)

    # ------------------------------------------------------------------------------------
    def _blend_transformer(self, clauses: list[ClauseAnalysis]) -> None:
        targets = [(i, c) for i, c in enumerate(clauses) if len(c.contributions) <= 1 and not c.is_question]
        if not targets:
            return
        preds = self.transformer.predict([c.text for _, c in targets])
        for (_, clause), (label, prob) in zip(targets, preds):
            signed = {"positive": 1.0, "negative": -1.0}.get(label, 0.0) * prob
            if not clause.contributions:
                clause.general_score = 0.5 * clause.general_score + 0.5 * signed * 0.8
                continue
            aspect = next(iter(clause.contributions))
            lex_scores = clause.contributions[aspect]
            lex_total = sum(lex_scores)
            blended = (0.5 * lex_total + 0.5 * signed * 0.8 if lex_scores
                       else (signed * 0.6 if prob >= self.transformer_min_confidence else 0.0))
            clause.contributions[aspect] = [blended] if (lex_scores or blended) else []

    def _aggregate(self, clauses: list[ClauseAnalysis]) -> TextSentiment:
        per: dict[str, dict[str, Any]] = {}
        general = 0.0
        g_pos = g_neg = 0.0
        for ca in clauses:
            general += ca.general_score
            if ca.general_score > 0:
                g_pos += ca.general_score
            else:
                g_neg += ca.general_score
            for aspect, scores in ca.contributions.items():
                slot = per.setdefault(aspect, {"score": 0.0, "pos": 0.0, "neg": 0.0, "clauses": [], "terms": [],
                                               "mentions": 0})
                slot["mentions"] += 1
                slot["clauses"].append(ca.text)
                for s in scores:
                    slot["score"] += s
                    if s > 0:
                        slot["pos"] += s
                    else:
                        slot["neg"] += s
                slot["terms"].extend(h.term for h in ca.opinions if h.aspect == aspect)
        aspects = {
            name: AspectSentiment(name, round(_clip(v["score"]), 3), label_for(v["score"], v["pos"], v["neg"]),
                                  round(v["pos"], 3), round(v["neg"], 3), v["clauses"][:4],
                                  list(dict.fromkeys(v["terms"]))[:8], v["mentions"])
            for name, v in per.items()
        }
        total = general + sum(a.score for a in aspects.values())
        pos = g_pos + sum(a.positive for a in aspects.values())
        neg = g_neg + sum(a.negative for a in aspects.values())
        return TextSentiment(aspects, round(_clip(total), 3), label_for(total, pos, neg), clauses)


# --------------------------------------------------------------------------------------------
# Optional transformer backend
# --------------------------------------------------------------------------------------------


class TransformerSentiment:
    """Thin wrapper over a HF text-classification pipeline (multilingual XLM-R sentiment)."""

    LABELS = {"label_0": "negative", "label_1": "neutral", "label_2": "positive"}

    def __init__(self, model_name: str, device: str = "auto", batch_size: int = 32) -> None:
        from transformers import pipeline

        dev: Any = -1
        if device in ("auto", "cuda"):
            try:
                import torch
                dev = 0 if torch.cuda.is_available() else -1
            except ImportError:  # pragma: no cover
                dev = -1
        self.pipe = pipeline("text-classification", model=model_name, tokenizer=model_name, device=dev,
                             truncation=True, max_length=256)
        self.batch_size = batch_size

    def predict(self, texts: list[str]) -> list[tuple[str, float]]:
        if not texts:
            return []
        out = self.pipe(texts, batch_size=self.batch_size)
        results = []
        for item in out:
            label = str(item["label"]).lower()
            label = self.LABELS.get(label, label)
            results.append((label, float(item["score"])))
        return results

