"""Video description parsing.

Extracts links (classified as affiliate / store / social / shortener / other), chapters,
specification-like lines, prices and sponsorship disclosures. Description content is evidence of
type ``description_fact``: it states what the creator published, it is not user experience and an
affiliate link is never treated as support for a product claim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
CHAPTER_RE = re.compile(r"^\s*[\(\[]?((?:\d{1,2}:)?\d{1,2}:\d{2})[\)\]]?\s*[-–—:|•]?\s*(.{2,120})$")
HASHTAG_RE = re.compile(r"#([\wऀ-ॿ]{2,40})")

UNIT_PATTERN = (r"(?:mAh|Wh|kWh|W|watt|GB|TB|MB|GHz|MHz|Hz|MP|nm|nits|inch(?:es)?|\"|mm|cm|kg|g|grams?|fps|K|dB|"
                r"hrs?|hours?|L|litres?|liters?|rpm|°C|Mbps|Gbps|cores?|bit)")
SPEC_VALUE_RE = re.compile(rf"\b\d+(?:[.,]\d+)?\s?{UNIT_PATTERN}(?![A-Za-z])", re.I)
PRICE_RE = re.compile(r"(?:₹|rs\.?|inr|\$|usd|€|eur|£|gbp)\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:rupees|/-)", re.I)
SPEC_KEYS = (
    "display", "screen", "processor", "chipset", "soc", "cpu", "gpu", "ram", "memory", "storage", "battery",
    "charging", "camera", "rear camera", "front camera", "os", "software", "weight", "dimensions", "price",
    "capacity", "motor", "warranty", "connectivity", "bluetooth", "driver", "anc", "refresh rate", "resolution",
    "ports", "keyboard", "water", "energy rating", "rpm", "program", "audio", "speakers", "ip rating",
)
SPEC_LINE_RE = re.compile(rf"^\s*[-•*▪►✅🔹]?\s*({'|'.join(re.escape(k) for k in SPEC_KEYS)})\s*[:\-–=]\s*(.+)$", re.I)

AFFILIATE_DOMAINS = (
    "amzn.to", "amzn.in", "amzn.eu", "fkrt.it", "fkrt.cc", "fkrt.co", "ekaro.in", "earnkaro.com", "wsli.nk",
    "myntr.it", "geni.us", "howl.me", "shop-links.co", "go.skimresources.com", "click.linksynergy.com",
    "rstyle.me", "tidd.ly", "bitli.in", "linkredirect.in", "affiliate", "go2cloud.org", "bit.ly/a", "clnk.in",
)
STORE_DOMAINS = ("amazon.", "flipkart.com", "bestbuy.com", "croma.com", "reliancedigital.in", "apple.com",
                 "samsung.com", "mi.com", "oneplus", "tatacliq.com", "walmart.com", "ebay.", "aliexpress.")
SOCIAL_DOMAINS = ("instagram.com", "twitter.com", "x.com", "facebook.com", "t.me", "telegram", "discord",
                  "linkedin.com", "threads.net", "youtube.com", "youtu.be", "tiktok.com", "whatsapp")
SHORTENERS = ("bit.ly", "tinyurl.com", "goo.gl", "t.co", "rebrand.ly", "cutt.ly", "is.gd", "ow.ly", "linktr.ee")

AFFILIATE_TEXT_RE = re.compile(r"\b(affiliate|commission|i (?:may )?earn|paid link|#affiliate|earn ?karo)\b", re.I)
SPONSOR_PATTERNS = [
    (re.compile(r"\b(sponsored|sponsor(?:ed|ing|s)? by)\b", re.I), "sponsored"),
    (re.compile(r"#(?:ad|ads|sponsored|paidpartnership|collab)\b", re.I), "ad_hashtag"),
    (re.compile(r"\bpaid (?:promotion|partnership)\b", re.I), "paid_promotion"),
    (re.compile(r"\bin (?:paid )?partnership with\b", re.I), "partnership"),
    (re.compile(r"\bthanks? (?:to )?\S+(?: \S+)? for sponsoring\b", re.I), "sponsored"),
    (re.compile(r"\b(?:brought to you|supported) by\b", re.I), "sponsored"),
    (re.compile(r"\b(?:sent|provided|gave) (?:me|us) (?:this|the|a)\b.{0,40}\b(?:review|free)\b", re.I),
     "review_unit_provided"),
    (re.compile(r"\breview unit\b", re.I), "review_unit_provided"),
]


@dataclass
class DescriptionLink:
    url: str
    domain: str
    kind: str  # affiliate | store | social | shortener | other
    line: str


@dataclass
class Chapter:
    start_seconds: int
    title: str


@dataclass
class SpecLine:
    text: str
    key: str | None
    values: list[str]


@dataclass
class ParsedDescription:
    text: str
    content_lines: list[str] = field(default_factory=list)
    links: list[DescriptionLink] = field(default_factory=list)
    chapters: list[Chapter] = field(default_factory=list)
    specs: list[SpecLine] = field(default_factory=list)
    prices: list[str] = field(default_factory=list)
    hashtags: list[str] = field(default_factory=list)
    sponsor_indicators: list[str] = field(default_factory=list)
    has_affiliate_links: bool = False
    is_sponsored: bool = False
    review_unit_provided: bool = False

    def summary(self) -> dict:
        return {
            "links": len(self.links),
            "affiliate_links": sum(1 for link in self.links if link.kind == "affiliate"),
            "store_links": sum(1 for link in self.links if link.kind == "store"),
            "chapters": [{"start_seconds": c.start_seconds, "title": c.title} for c in self.chapters],
            "specs": [s.text for s in self.specs][:30],
            "prices": self.prices[:10],
            "hashtags": self.hashtags[:20],
            "is_sponsored": self.is_sponsored,
            "sponsor_indicators": sorted(set(self.sponsor_indicators)),
            "has_affiliate_links": self.has_affiliate_links,
            "review_unit_provided": self.review_unit_provided,
        }


def _chapter_seconds(stamp: str) -> int:
    parts = [int(p) for p in stamp.split(":")]
    total = 0
    for p in parts:
        total = total * 60 + p
    return total


def classify_link(url: str) -> tuple[str, str]:
    parsed = urlparse(url)
    domain = (parsed.hostname or "").lower().removeprefix("www.")
    full = url.lower()
    query = parse_qs(parsed.query)
    if any(d in full for d in AFFILIATE_DOMAINS) or "tag" in query or "affid" in query or "affExtParam1" in query:
        return domain, "affiliate"
    if any(s == domain or domain.endswith("." + s) for s in SHORTENERS):
        return domain, "shortener"
    if any(s in domain for s in STORE_DOMAINS):
        return domain, "store"
    if any(s in domain for s in SOCIAL_DOMAINS):
        return domain, "social"
    return domain, "other"


def parse_description(text: str | None) -> ParsedDescription:
    text = (text or "").replace("\r\n", "\n")
    parsed = ParsedDescription(text=text)
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        urls = URL_RE.findall(line)
        affiliate_cue = bool(AFFILIATE_TEXT_RE.search(line))
        for url in urls:
            domain, kind = classify_link(url)
            if affiliate_cue and kind in ("store", "shortener", "other"):
                kind = "affiliate"
            parsed.links.append(DescriptionLink(url, domain, kind, line[:200]))
        if affiliate_cue:
            parsed.has_affiliate_links = True

        chapter = CHAPTER_RE.match(line)
        if chapter and not urls:
            parsed.chapters.append(Chapter(_chapter_seconds(chapter.group(1)), chapter.group(2).strip()))
            continue

        for pattern, label in SPONSOR_PATTERNS:
            if pattern.search(line):
                parsed.sponsor_indicators.append(label)

        parsed.hashtags.extend(HASHTAG_RE.findall(line))
        parsed.prices.extend(m.group(0).strip() for m in PRICE_RE.finditer(line))

        without_urls = URL_RE.sub("", line).strip(" -–—:|•")
        spec_line = SPEC_LINE_RE.match(without_urls)
        values = [m.group(0) for m in SPEC_VALUE_RE.finditer(without_urls)]
        if spec_line or (values and len(without_urls) <= 160):
            parsed.specs.append(SpecLine(without_urls, spec_line.group(1).lower() if spec_line else None, values))
        if without_urls and len(without_urls) >= 3 and not without_urls.startswith("#"):
            parsed.content_lines.append(without_urls)

    if any(link.kind == "affiliate" for link in parsed.links):
        parsed.has_affiliate_links = True
    labels = set(parsed.sponsor_indicators)
    parsed.is_sponsored = bool(labels & {"sponsored", "ad_hashtag", "paid_promotion", "partnership"})
    parsed.review_unit_provided = "review_unit_provided" in labels
    # Chapters only count when they look like a real table of contents (starts near 0:00).
    if parsed.chapters and (len(parsed.chapters) < 2 or parsed.chapters[0].start_seconds > 10):
        parsed.content_lines.extend(f"{c.title}" for c in parsed.chapters)
        parsed.chapters = []
    return parsed
