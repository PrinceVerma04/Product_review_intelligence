"""Product identification (name / brand / model) and product-to-evidence assignment.

Candidates come from brand-anchored spans ("Samsung Galaxy S24 Ultra", "iPhone 16 Pro Max") and,
for brands we do not know, from title-like patterns: a capitalised word followed by a model token
containing a digit or an inner capital ("Zenvo X5 Pro", "Orbix AirBook 14"). Candidates are scored
by where they appear (title > description > tags > transcript > comments), merged when one is
contained in another, and split into several products for "A vs B" titles.

The result carries a confidence; below ``product.confirm_below_confidence`` the UI asks the user to
confirm or correct the product instead of silently assuming it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from app.ml.text import tokenize

RESOURCE = Path(__file__).resolve().parent / "resources" / "brands.yaml"

WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9+\-']*\+?")
VS_RE = re.compile(r"\s+(?:vs\.?|versus|v/s|v\.s\.|aur|or)\s+", re.I)
SEP_RE = re.compile(r"\s[|•–—]\s|\s-\s|:\s|\?|!|\(|\)|\[|\]|#")

# Variant words that identify a model ("Pro", "Ultra", "5G") ...
MODEL_WORDS = {
    "pro", "max", "ultra", "plus", "lite", "mini", "neo", "prime", "fe", "se", "fold", "flip", "gt", "turbo", "5g",
    "4g", "xl", "evo", "duo", "ii", "iii", "iv", "+",
}
# ... versus generic words that may sit inside a product name but do not make one by themselves.
SPAN_WORDS = {
    "air", "edge", "note", "nord", "power", "play", "go", "gen", "series", "x", "s", "a", "m", "f", "z", "classic",
    "sport", "studio", "elite", "active", "buds", "book", "tab", "pad", "watch", "phone", "ear", "smart", "core",
    "slim", "mark",
}
UNIT_AFTER_NUMBER = {"kg", "gb", "tb", "inch", "l", "litre", "liter", "ton", "star", "mm", "w", "hz"}
TITLE_STOP = set("""
review reviews unboxing hindi english vs versus after before months month days weeks years year long term full
honest detailed quick first impressions impression test tests tested camera comparison compared best top worst my
the a an this that is it its worth buying buy should you why how what which who new latest vlog video watch part
price india launch launched leaks leak specs specifications features hands on hands-on under budget gaming tips
tricks tutorial setup guide problems problem issues issue truth reality real secret story ultimate complete
official explained edition update updated finally don't dont do not ki ka ke hai aur mein with without for from
in on at to of and or but by vs. live stream unbox look closer deep dive bad good great amazing
android ios windows phone phones smartphone laptop earbuds tablet smartwatch tv
""".split())


@lru_cache(maxsize=1)
def _brand_index() -> tuple[dict[str, str], dict[tuple[str, ...], str]]:
    data = yaml.safe_load(RESOURCE.read_text(encoding="utf-8"))["brands"]
    brand_names: dict[str, str] = {}
    lines: dict[tuple[str, ...], str] = {}
    for brand, product_lines in data.items():
        brand_names[brand.lower()] = brand
        for line in product_lines:
            lines[tuple(tokenize(line))] = brand
        lines.setdefault(tuple(tokenize(brand)), brand)
    return brand_names, lines


@dataclass
class ProductCandidate:
    name: str
    tokens: tuple[str, ...]
    brand: str | None
    model: str | None
    scores: dict[str, float] = field(default_factory=dict)
    in_title: bool = False

    @property
    def total(self) -> float:
        return sum(self.scores.values())


@dataclass
class DetectedProduct:
    key: str
    name: str
    brand: str | None
    model: str | None
    confidence: float
    aliases: list[tuple[str, ...]]
    source_scores: dict[str, float]
    source: str = "detected"


@dataclass
class ProductDetection:
    products: list[DetectedProduct]
    is_comparison: bool
    needs_confirmation: bool
    candidates: list[dict]


def _is_model_token(word: str, prev: str | None) -> bool:
    low = word.lower().rstrip("+")
    if not low:
        return word == "+"
    if any(ch.isdigit() for ch in low):
        return True
    if low in MODEL_WORDS:
        return True
    if prev and prev.isdigit() and low in UNIT_AFTER_NUMBER:
        return True
    if re.match(r"^[A-Z][a-z]+[A-Z][A-Za-z]*$", word):  # CamelCase: AirBook, SmartWash
        return True
    return False


def _looks_like_unknown_brand(word: str) -> bool:
    return (word[:1].isupper() and word.lower() not in TITLE_STOP and len(word) >= 3 and word.isalpha()
            and not word.isupper() or (word.isupper() and 2 <= len(word) <= 5 and word.lower() not in TITLE_STOP))


def extract_candidates(segment: str) -> list[ProductCandidate]:
    brand_names, lines = _brand_index()
    words = WORD_RE.findall(segment)
    out: list[ProductCandidate] = []
    i = 0
    while i < len(words):
        w = words[i]
        low = w.lower()
        brand: str | None = None
        start = i
        line_len = 0
        for length in (3, 2, 1):
            key = tuple(tokenize(" ".join(words[i:i + length])))
            if key and key in lines:
                brand = lines[key]
                line_len = length
                break
        if brand is None and low in brand_names:
            brand = brand_names[low]
            line_len = 1
        if brand is None and not _looks_like_unknown_brand(w):
            i += 1
            continue
        j = i + max(1, line_len)
        has_model = False
        while j < len(words) and j - start < 7:
            nxt = words[j]
            if nxt.lower() in TITLE_STOP and not any(ch.isdigit() for ch in nxt):
                break
            prev = words[j - 1] if j > 0 else None
            nxt_key = tuple(tokenize(nxt))
            if brand is not None and nxt_key in lines and lines[nxt_key] == brand:
                j += 1  # brand followed by its own product line: "Samsung Galaxy ..."
                continue
            if _is_model_token(nxt, prev):
                has_model = True
                j += 1
                continue
            if nxt.lower() in SPAN_WORDS or (nxt.isupper() and len(nxt) <= 3 and nxt.isalpha()):
                j += 1  # generic name parts ("Air", "Watch") and short series codes ("CE", "GT")
                continue
            if brand is None and nxt[:1].isupper() and nxt.lower() not in TITLE_STOP and j - start < 3:
                j += 1  # multi-word unknown brand / series name ("Auralis Buds")
                continue
            break
        span = words[start:j]
        # unknown brands need a real model token; known product lines alone are allowed
        # ("iPhone" on one side of a "vs") but get a lower score later.
        if brand is None and not has_model:
            i += 1
            continue
        while span and span[-1].lower() in TITLE_STOP:
            span = span[:-1]
        if not span:
            i += 1
            continue
        name = " ".join(span)
        tokens = tuple(tokenize(name))
        if not tokens:
            i += 1
            continue
        if brand is None:
            brand = span[0]
            model = " ".join(span[1:]) or None
        else:
            brand_tokens = tuple(tokenize(brand))
            model = " ".join(span[1:]) if tokens[:len(brand_tokens)] == brand_tokens else name
        cand = ProductCandidate(name=name, tokens=tokens, brand=brand, model=model or None)
        cand.scores["has_model"] = 0.5 if has_model else 0.0
        out.append(cand)
        i = max(j, i + 1)
    return out


def _count_mentions(token_lists: list[list[str]], alias: tuple[str, ...]) -> int:
    n = len(alias)
    count = 0
    for toks in token_lists:
        for k in range(len(toks) - n + 1):
            if tuple(toks[k:k + n]) == alias:
                count += 1
                break
    return count


def aliases_for(name_tokens: tuple[str, ...], brand: str | None, model: str | None) -> list[tuple[str, ...]]:
    aliases = [name_tokens]
    if model:
        mt = tuple(tokenize(model))
        if mt and (len(mt) >= 2 or any(ch.isdigit() for ch in "".join(mt)) and any(ch.isalpha() for ch in "".join(mt))):
            aliases.append(mt)
    if brand:
        bt = tuple(tokenize(brand))
        if bt and bt != name_tokens and model:
            mt = tuple(tokenize(model))
            if mt and bt + mt not in aliases:
                aliases.append(bt + mt)
    return list(dict.fromkeys(a for a in aliases if a))


def _merge(cands: list[ProductCandidate]) -> list[ProductCandidate]:
    by_key: dict[tuple[str, ...], ProductCandidate] = {}
    for c in cands:
        if c.tokens in by_key:
            existing = by_key[c.tokens]
            for k, v in c.scores.items():
                existing.scores[k] = max(existing.scores.get(k, 0.0), v)
            existing.in_title |= c.in_title
        else:
            by_key[c.tokens] = c
    items = sorted(by_key.values(), key=lambda c: len(c.tokens), reverse=True)
    # a bare brand ("Samsung") folds into a modelled candidate of the same brand
    modelled_brands = {c.brand for c in items if c.scores.get("has_model")}
    for c in list(items):
        if not c.scores.get("has_model") and c.brand in modelled_brands:
            host = next(h for h in items if h.brand == c.brand and h.scores.get("has_model"))
            for k, v in c.scores.items():
                host.scores[k] = max(host.scores.get(k, 0.0), v)
            host.in_title |= c.in_title
            items.remove(c)
    kept: list[ProductCandidate] = []
    for c in items:
        host = next((k for k in kept if _contains(k.tokens, c.tokens)), None)
        if host is not None:
            for k, v in c.scores.items():
                host.scores[k] = max(host.scores.get(k, 0.0), v)
            host.in_title |= c.in_title
        else:
            kept.append(c)
    return kept


def _contains(big: tuple[str, ...], small: tuple[str, ...]) -> bool:
    n = len(small)
    return n < len(big) and any(big[i:i + n] == small for i in range(len(big) - n + 1))


def _segments(title: str) -> list[str]:
    return [s.strip() for s in SEP_RE.split(title or "") if s and s.strip()]


def detect_products(title: str, description: str = "", tags: list[str] | None = None,
                    transcript_texts: list[str] | None = None, comment_texts: list[str] | None = None,
                    confirm_below: float = 0.6, product_hint: str | None = None) -> ProductDetection:
    if product_hint and product_hint.strip():
        return _from_hint(product_hint.strip())

    title = title or ""
    vs_parts = VS_RE.split(title) if VS_RE.search(title) else []
    title_cands: list[ProductCandidate] = []
    side_best: list[ProductCandidate] = []
    if len(vs_parts) >= 2:
        for part in vs_parts[:4]:
            cands = [c for seg in _segments(part) for c in extract_candidates(seg)]
            if cands:
                best = max(cands, key=lambda c: (c.scores.get("has_model", 0), len(c.tokens)))
                side_best.append(best)
            title_cands.extend(cands)
    else:
        for seg in _segments(title):
            title_cands.extend(extract_candidates(seg))
    for c in title_cands:
        c.in_title = True
        c.scores["title"] = 3.0

    desc_lines = [ln for ln in (description or "").splitlines() if ln.strip()][:25]
    desc_cands = [c for ln in desc_lines for seg in _segments(ln) for c in extract_candidates(seg)]
    for c in desc_cands:
        c.scores["description"] = 1.5
    tag_cands = [c for tag in (tags or [])[:30] for c in extract_candidates(tag.title())]
    for c in tag_cands:
        c.scores["tags"] = 1.0

    candidates = _merge(title_cands + desc_cands + tag_cands)
    transcript_tokens = [tokenize(t) for t in (transcript_texts or [])[:400]]
    comment_tokens = [tokenize(t) for t in (comment_texts or [])[:1500]]
    for c in candidates:
        als = aliases_for(c.tokens, c.brand, c.model)
        t_hits = max((_count_mentions(transcript_tokens, a) for a in als), default=0)
        c_hits = max((_count_mentions(comment_tokens, a) for a in als), default=0)
        # the tags often repeat the product name verbatim; count them as a mention source
        tag_hits = sum(1 for tag in tags or [] if any(_contains(tuple(tokenize(tag)) + ("_",), a) or
                                                    tuple(tokenize(tag)) == a for a in als))
        if tag_hits:
            c.scores["tags"] = max(c.scores.get("tags", 0.0), 1.0)
        if t_hits:
            c.scores["transcript"] = 0.5 + min(t_hits, 10) / 10
        if c_hits:
            c.scores["comments"] = 0.2 + 0.5 * min(c_hits, 30) / 30

    candidates.sort(key=lambda c: c.total, reverse=True)
    cand_dump = [{"name": c.name, "brand": c.brand, "score": round(c.total, 2), "scores": c.scores}
                 for c in candidates[:8]]

    chosen: list[ProductCandidate] = []
    is_comparison = False
    if len(side_best) >= 2:
        resolved = []
        for side in side_best:
            match = next((c for c in candidates if c.tokens == side.tokens or _contains(c.tokens, side.tokens)), side)
            if all(match.tokens != r.tokens for r in resolved):
                resolved.append(match)
        if len(resolved) >= 2:
            chosen, is_comparison = resolved, True
    if not chosen and candidates:
        chosen = [candidates[0]]

    if not chosen:
        fallback = _segments(title)[0] if _segments(title) else (title or "Unknown product")
        prod = DetectedProduct("A", fallback[:120], None, None, 0.2, aliases_for(tuple(tokenize(fallback)), None, None),
                               {"fallback_title": 1.0})
        return ProductDetection([prod], False, True, cand_dump)

    products: list[DetectedProduct] = []
    for idx, c in enumerate(chosen):
        others = [o.total for o in candidates if o is not c and o not in chosen]
        runner_up = max(others, default=0.0)
        margin = c.total / (c.total + runner_up + 1e-9)
        conf = 0.15 + 0.35 * margin
        conf += 0.25 if c.in_title else 0.0
        conf += 0.1 if ("description" in c.scores or "tags" in c.scores) else 0.0
        conf += 0.1 if "transcript" in c.scores else 0.0
        conf += 0.05 if "comments" in c.scores else 0.0
        conf += 0.05 if c.scores.get("has_model") else -0.1
        conf = round(max(0.05, min(0.99, conf)), 3)
        products.append(DetectedProduct(chr(ord("A") + idx), c.name, c.brand, c.model, conf,
                                        aliases_for(c.tokens, c.brand, c.model), dict(c.scores)))
    # brand/line alone is a usable alias only when it is unambiguous among the products
    brand_counts: dict[str, int] = {}
    for p in products:
        if p.brand:
            brand_counts[p.brand.lower()] = brand_counts.get(p.brand.lower(), 0) + 1
    for p in products:
        if p.brand and brand_counts.get(p.brand.lower()) == 1 and len(products) > 1:
            bt = tuple(tokenize(p.brand))
            if bt and bt not in p.aliases:
                p.aliases.append(bt)
    needs_confirmation = min(p.confidence for p in products) < confirm_below
    return ProductDetection(products, is_comparison, needs_confirmation, cand_dump)


def _from_hint(hint: str) -> ProductDetection:
    parts = [p.strip() for p in VS_RE.split(hint) if p.strip()] if VS_RE.search(hint) else [hint]
    brand_names, lines = _brand_index()
    products = []
    for idx, part in enumerate(parts[:4]):
        tokens = tuple(tokenize(part))
        brand = None
        for length in (3, 2, 1):
            if tokens[:length] in lines:
                brand = lines[tokens[:length]]
                break
        words = part.split()
        if brand is None and words:
            brand = brand_names.get(words[0].lower(), words[0])
        model = " ".join(words[1:]) or None
        products.append(DetectedProduct(chr(ord("A") + idx), part[:120], brand, model, 1.0,
                                        aliases_for(tokens, brand, model), {"user": 1.0}, source="user"))
    return ProductDetection(products, len(products) > 1, False, [])


def verify_name_in_sources(name: str, sources: list[str]) -> bool:
    """Guard for LLM-proposed names: every model-ish token must appear in the source text."""
    toks = [t for t in tokenize(name) if any(ch.isdigit() for ch in t) or len(t) > 2]
    if not toks:
        return False
    blob = " ".join(" ".join(tokenize(s)) for s in sources)
    return all(t in blob.split() for t in toks)


def assign_products(tokens: list[str], products: list[DetectedProduct]) -> list[str]:
    """Product keys explicitly mentioned in a token list."""
    if len(products) == 1:
        return [products[0].key]
    keys = []
    for p in products:
        if any(_count_mentions([tokens], a) for a in p.aliases):
            keys.append(p.key)
    return keys
