"""Claimed user-experience detection.

A comment saying "I have been using it for 3 months" is labelled *claimed* experience - we never
verify ownership. Output also includes weak authenticity signals (duration, specificity,
repetition, promotional language) which are explicitly *signals*, not a fake/genuine classifier.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

_NUM = r"(?:\d+(?:\.\d+)?|a|an|one|two|three|four|five|six|seven|eight|nine|ten|few|couple of|several|ek|do|teen|char|chaar|paanch|panch|che|chhe|saat|aath|nau|das)"
_UNIT_EN = r"(?:days?|weeks?|months?|years?|yrs?|mos?|hours?|hrs?)"
_UNIT_HI = r"(?:din|dino|hafte|hafton|mahine|mahina|mahino|saal|sal|ghante|दिन|दिनों|हफ्ते|महीने|महीना|महीनों|साल|घंटे)"

STRONG_PATTERNS = [
    r"\bi(?:'ve| have)? (?:bought|purchased|ordered|got|received) (?:it|this|one|mine|the|my|a)\b",
    r"\bi(?:'ve| have)? been using (?:it|this|the|my|mine)\b", r"\b(?:been )?using (?:it|this|mine) (?:for|since)\b",
    rf"\bafter (?:using (?:it )?(?:for )?)?{_NUM} {_UNIT_EN}\b", rf"\b{_NUM} {_UNIT_EN} (?:of use|of usage|in|later|now)\b",
    r"\bi own (?:it|this|one|the)\b", r"\bi (?:have|got) (?:this|the|one) (?:phone|laptop|unit|device|model|machine|pair|one)\b",
    r"\bmine (?:has|is|got|started|came|also|too|lasts|heats|drains)\b",
    r"\bmy (?:unit|device|phone|laptop|piece|one|pair|buds|machine|set|copy) (?:has|is|started|got|came|also|lasts|heats|drains|gets|does|stopped)\b",
    r"\bi (?:tested|tried) (?:it|this|the|my)\b", r"\bi(?:'ve| have) used (?:it|this|the)\b", r"\bi used (?:it|this) for\b",
    r"\bin my (?:experience|usage|use)\b", r"\bmy experience\b", r"\bdaily driver\b", r"\bi(?:'m| am) using (?:it|this|the)\b",
    r"\bi returned (?:it|mine|the)\b", r"\bgot (?:it|mine) (?:for|at|on|in)\b",
    r"\bmaine(?:\s+\S+){0,3}?\s+(?:liya|li|le liya|kharida|kharidi|khareeda|order kiya|use kiya|purchase kiya)\b",
    r"\bmere paas (?:hai|ye|yeh|bhi|hai ye|is)\b", r"\bmera (?:wala|phone|laptop|unit|piece)\b",
    r"\buse kar (?:raha|rahi|rahe) (?:hu|hun|hoon|hai|hain)\b", rf"\b{_NUM} {_UNIT_HI} se use\b",
    rf"\b{_NUM} {_UNIT_HI} (?:ho gaye|ho gaya|hogaye|se|ke baad|baad)\b", r"\ble liya\b", r"\bliya tha\b",
    r"मैंने(?:\s+\S+){0,3}?\s+(?:खरीदा|खरीदी|लिया|ली|ऑर्डर किया|इस्तेमाल किया)", r"मेरे पास (?:है|ये|यह|भी)",
    r"इस्तेमाल कर (?:रहा|रही|रहे)", r"यूज़? कर (?:रहा|रही|रहे)", rf"{_NUM} {_UNIT_HI} से",
    # possessive / first-person usage: the commenter talks about *their* unit
    rf"\b{_NUM} {_UNIT_EN} update\b", r"\bmine\b", r"\b(?:on|in|with) my (?:unit|phone|device|one|copy|piece|set|pair)\b",
    r"\bmy (?:unit|copy|piece|set|pair)\b", r"\b(?:switched|upgraded|moved) (?:from|to)\b",
    r"\b(?:took|take) it (?:to|on|for)\b",
    r"\bmer[aei] (?:phone|wala|wali|wale|unit|device|set|laptop|machine)\b", r"\bmere (?:phone|laptop|ghar) (?:me|mein)\b",
    r"मेर[ाेी] (?:फ़?ोन|phone|मोबाइल|लैपटॉप|मशीन)", r"(?:हफ़?्ते|महीने|दिन|साल) से इस्तेमाल",
    r"मैं .{0,30}इस्तेमाल कर (?:रहा|रही)",
]
MEDIUM_PATTERNS = [
    r"\bi have it\b", r"\bi got it\b", r"\bi am using\b", r"\bi'm using\b", r"\bmy (?:phone|laptop|device)\b",
    r"\bi (?:charge|unplug|play|game|carry|dropped|noticed|counted|tested|tried|returned|replaced)\b",
    r"\bi'?m (?:usually|getting|good for)\b", r"\btook me\b", r"\bmujhe (?:mila|aaya|aayi)\b",
    r"\bmera bhi\b", r"\bmere wale\b", r"\bmeri wali\b", r"\bmere me\b", r"\bmere mein\b",
]
SECONDHAND_PATTERNS = [
    r"\bmy (?:friend|brother|sister|dad|father|mom|mother|wife|husband|cousin|colleague|uncle)(?:'s)? (?:has|have|uses|bought|got|is using)\b",
    r"\bmere (?:dost|bhai|papa|bhaiya|friend)\b.{0,20}\b(?:paas|liya|use)\b",
]
INTENT_PATTERNS = [
    r"\bplanning to buy\b", r"\bwill buy\b", r"\bgoing to buy\b", r"\bshould i buy\b", r"\bwaiting for\b",
    r"\bthinking of (?:buying|getting)\b", r"\blena (?:chahiye|chahta|chahti)\b", r"\blu ya\b", r"\bloon ya\b",
    r"\bkharidna\b", r"\bkharidu\b", r"लेना चाहिए", r"खरीदूं",
]
WEAK_PATTERNS = [r"\blooks (?:good|great|nice)\b", r"\bi think\b", r"\bseems\b", r"\bprobably\b", r"\blagta hai\b"]

_STRONG = [re.compile(p, re.I) for p in STRONG_PATTERNS]
_MEDIUM = [re.compile(p, re.I) for p in MEDIUM_PATTERNS]
_SECOND = [re.compile(p, re.I) for p in SECONDHAND_PATTERNS]
_INTENT = [re.compile(p, re.I) for p in INTENT_PATTERNS]
_WEAK = [re.compile(p, re.I) for p in WEAK_PATTERNS]

_WORD_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "few": 3, "couple of": 2, "several": 4, "ek": 1, "do": 2, "teen": 3, "char": 4,
             "chaar": 4, "paanch": 5, "panch": 5, "che": 6, "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10}
_UNIT_DAYS = {"day": 1, "din": 1, "दिन": 1, "week": 7, "hafte": 7, "हफ्ते": 7, "month": 30, "mo": 30, "mahin": 30,
              "महीन": 30, "year": 365, "yr": 365, "saal": 365, "sal": 365, "साल": 365, "hour": 1 / 24, "hr": 1 / 24,
              "ghante": 1 / 24, "घंटे": 1 / 24}
_DURATION_RE = re.compile(rf"({_NUM})\s*({_UNIT_EN}|{_UNIT_HI})", re.I)


@dataclass
class ExperienceResult:
    score: float
    label: str  # claimed_strong | claimed | secondhand | purchase_intent | none
    usage_duration_days: float | None = None
    matched: list[str] = field(default_factory=list)


def _duration_days(text: str) -> float | None:
    best = None
    for num, unit in _DURATION_RE.findall(text):
        n = _WORD_NUM.get(num.lower())
        if n is None:
            try:
                n = float(num)
            except ValueError:
                continue
        unit_l = unit.lower()
        factor = next((v for k, v in _UNIT_DAYS.items() if unit_l.startswith(k)), None)
        if factor is None:
            continue
        days = n * factor
        if days >= 1 and (best is None or days > best):
            best = days
    return best


def detect_experience(text: str) -> ExperienceResult:
    text = unicodedata.normalize("NFKC", text or "")
    strong = [m.group(0) for p in _STRONG if (m := p.search(text))]
    if strong:
        duration = _duration_days(text)
        score = 1.0 if (duration or len(strong) > 1) else 0.85
        return ExperienceResult(score, "claimed_strong", duration, strong[:3])
    medium = [m.group(0) for p in _MEDIUM if (m := p.search(text))]
    if medium:
        return ExperienceResult(0.55, "claimed", _duration_days(text), medium[:3])
    second = [m.group(0) for p in _SECOND if (m := p.search(text))]
    if second:
        return ExperienceResult(0.35, "secondhand", _duration_days(text), second[:2])
    intent = [m.group(0) for p in _INTENT if (m := p.search(text))]
    if intent:
        return ExperienceResult(0.05, "purchase_intent", None, intent[:2])
    weak = [m.group(0) for p in _WEAK if (m := p.search(text))]
    return ExperienceResult(0.1 if weak else 0.0, "none", None, weak[:2])


def authenticity_signals(experience: ExperienceResult, specificity: float, info_density: float,
                         duplicate_count: int, is_promotional: bool, author_comment_count: int) -> list[str]:
    """Weak, human-readable signals. Never a fake/genuine verdict."""
    signals: list[str] = []
    if experience.label.startswith("claimed"):
        signals.append("claims_ownership_or_use")
    if experience.usage_duration_days:
        signals.append(f"claimed_usage_{int(experience.usage_duration_days)}_days")
    if specificity >= 0.5:
        signals.append("specific_details")
    if info_density >= 0.6:
        signals.append("detailed_description")
    if duplicate_count >= 2:
        signals.append("repeated_text_seen_elsewhere")
    if is_promotional:
        signals.append("promotional_language")
    if author_comment_count >= 6:
        signals.append("author_posted_many_comments")
    return signals
