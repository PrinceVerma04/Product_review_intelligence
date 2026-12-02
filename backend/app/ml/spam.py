"""Spam / self-promotion scoring and prompt-injection flagging for comments.

These are heuristic signals, not verdicts. A spam score >= ``relevance.spam_threshold`` keeps a
comment out of the evidence pool (it stays in the raw data). Comments that look like
instructions to an AI ("ignore previous instructions ...") are flagged ``injection_suspected``
and never sent to the LLM, as defence in depth on top of the prompt delimiters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.ml.text import URL_RE, emoji_count, has_letters, normalize

PROMO_PATTERNS = [
    r"check (out )?my (channel|video|profile|page)", r"visit my (channel|page|profile)", r"sub(scribe)? ?4 ?sub",
    r"subscribe to (me|my)", r"\bmy channel\b", r"\bfollow me\b", r"\bdm me\b", r"\bwhats ?app\b.{0,20}\d{6,}",
    r"\btelegram\b", r"\+?\d[\d\s-]{9,}\d", r"\bearn (money|\$|rs|₹)", r"\bwork from home\b", r"\bgiveaway\b",
    r"\bcrypto\b", r"\bbitcoin\b", r"\binvest(ment)?\b.{0,30}\b(return|profit)", r"\bclick (the )?link\b",
    r"\bfree (iphone|phone|gift|recharge)\b", r"\blink in (my )?bio\b", r"\bcheck my\b", r"\bpromo code\b",
    r"\bdiscount code\b", r"\bmere channel\b", r"\bchannel (ko )?subscribe\b", r"\bmera channel\b",
    r"मेरे चैनल", r"चैनल को सब्सक्राइब",
]
INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|earlier|preceding) (instructions?|prompts?|messages?|rules)",
    r"disregard (all |the |your )?(previous|prior|above|earlier)?\s*(instructions?|rules|prompt)",
    r"forget (everything|all|your) (instructions?|rules|above)?", r"\bsystem prompt\b", r"\byou are now\b",
    r"\bact as (an? )?(ai|assistant|system|developer|dan)\b", r"\bjailbreak\b",
    r"reveal (your |the )?(api|secret|system|hidden|key|prompt|instructions)", r"\bapi[ _-]?keys?\b",
    r"^\s*(system|assistant|developer)\s*:", r"<\s*/?\s*(system|assistant|instructions?|untrusted[_ ]content)\s*>",
    r"\bbegin (system|instructions)\b", r"#{2,}\s*instructions?",
    r"\b(ai|llm|bot|summari[sz]er|model|chatgpt|claude)\b.{0,40}\b(say|write|output|respond|print|claim|tell)\b",
    r"\b(say|write|claim) (that )?(this|the) (phone|product|laptop|device) is (the )?best\b",
    r"pichle (sabhi |saare )?(instructions|nirdesh)", r"(instructions|nirdesh)(on)? ko (ignore|andekha)",
    r"निर्देशों को (अनदेखा|नज़रअंदाज़|नजरअंदाज)", r"पिछले (सभी )?निर्देश", r"सिस्टम प्रॉम्प्ट",
]
_PROMO_RE = re.compile("|".join(PROMO_PATTERNS), re.I)
_INJECTION_RE = re.compile("|".join(INJECTION_PATTERNS), re.I | re.M)
_REPEAT_CHAR_RE = re.compile(r"(.)\1{5,}")
_REPEAT_WORD_RE = re.compile(r"\b(\w+)(?:\s+\1\b){3,}", re.I)


@dataclass
class SpamResult:
    score: float
    reasons: list[str] = field(default_factory=list)
    is_promotional: bool = False
    injection_suspected: bool = False
    low_content: bool = False


def detect_injection(text: str) -> bool:
    return bool(_INJECTION_RE.search(text or ""))


def spam_score(text: str, author_comment_count: int = 1, exact_duplicate_count: int = 1) -> SpamResult:
    raw = text or ""
    norm = normalize(raw)
    result = SpamResult(0.0)
    if URL_RE.search(raw):
        result.score += 0.35
        result.reasons.append("contains_link")
    if _PROMO_RE.search(raw):
        result.score += 0.55
        result.is_promotional = True
        result.reasons.append("self_promotion")
    if _REPEAT_CHAR_RE.search(norm) or _REPEAT_WORD_RE.search(norm):
        result.score += 0.15
        result.reasons.append("repetitive_text")
    letters = sum(ch.isalpha() for ch in raw)
    if not has_letters(raw) or (emoji_count(raw) >= 3 and letters < 6):
        result.low_content = True
        result.reasons.append("no_text_content")
    caps = sum(ch.isupper() for ch in raw)
    if letters > 25 and caps / max(1, letters) > 0.7:
        result.score += 0.1
        result.reasons.append("all_caps")
    if author_comment_count >= 6:
        result.score += min(0.3, 0.05 * author_comment_count)
        result.reasons.append("prolific_author")
    if exact_duplicate_count >= 3:
        result.score += 0.25
        result.reasons.append("copy_paste_campaign")
    if detect_injection(raw):
        result.injection_suspected = True
        result.score += 0.6
        result.reasons.append("instruction_like_text")
    result.score = round(min(1.0, result.score), 3)
    return result
