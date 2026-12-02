"""Text utilities shared by every ML component: normalisation, tokenisation (Latin + Indic
scripts), romanised-Hindi spelling normalisation and clause segmentation.

The original text is never modified; these helpers produce analysis views of it.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)
MENTION_RE = re.compile(r"(?<!\w)@[\w.\-]+")
TIMESTAMP_RE = re.compile(r"\b(?:\d{1,2}:)?\d{1,2}:\d{2}\b")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]+")
ELONGATION_RE = re.compile(r"([a-z])\1{2,}")

# Devanagari letters and marks (danda ।/॥ excluded so it acts as punctuation), other
# Indic scripts, Latin words (with apostrophes), numbers with optional unit suffix, other letters.
TOKEN_RE = re.compile(
    r"[ऀ-ॣ०-ॿ]+"
    r"|[ঀ-෿]+"
    r"|\d+(?:[.,]\d+)?[a-z%]*"
    r"|[a-z]+(?:'[a-z]+)?"
    r"|[^\W\d_]+",
    re.UNICODE,
)
PUNCT_TOKEN_RE = re.compile(r",|&|\+")

# Spelling variants of common romanised Hindi words -> canonical form used by the lexicons.
HINGLISH_CANON = {
    "acha": "achha", "accha": "achha", "achchha": "achha", "achcha": "achha", "acchha": "achha",
    "achi": "achhi", "acchi": "achhi", "achhee": "achhi", "achhe": "achhe", "acche": "achhe", "ache": "achhe",
    "nhi": "nahi", "nahin": "nahi", "nai": "nahi", "nahee": "nahi", "nehi": "nahi", "ni": "nahi",
    "bahot": "bahut", "bohot": "bahut", "bhot": "bahut", "bht": "bahut", "bohut": "bahut", "bhut": "bahut",
    "kafi": "kaafi", "kaafee": "kaafi",
    "thik": "theek", "thick": "theek", "thk": "theek", "theekh": "theek",
    "jyada": "zyada", "jada": "zyada", "zada": "zyada", "jyaada": "zyada", "zyaada": "zyada",
    "badiya": "badhiya", "bdiya": "badhiya", "badhia": "badhiya", "badia": "badhiya", "badiyaa": "badhiya",
    "jabardast": "zabardast", "jbrdst": "zabardast", "zabardust": "zabardast",
    "bakwaas": "bakwas", "bekaar": "bekar", "ghatia": "ghatiya",
    "kharaab": "kharab", "khrab": "kharab", "kharb": "kharab",
    "mehnga": "mehenga", "mahanga": "mehenga", "mehanga": "mehenga", "mehngi": "mehengi",
    "shaandar": "shandar", "shaandaar": "shandar", "kamaal": "kamal",
    "garm": "garam", "grm": "garam",
    "kyu": "kyun", "kyon": "kyun", "kiu": "kyun",
    "h": "hai", "hy": "hai", "he": "he", "hain": "hain", "hn": "hain",
    "pr": "par", "lekn": "lekin", "lkn": "lekin",
    "rha": "raha", "rhi": "rahi", "rhe": "rahe", "gya": "gaya", "gyi": "gayi",
    "yr": "yaar", "yar": "yaar", "bhaai": "bhai", "bhaiya": "bhai",
    "mst": "mast", "dikat": "dikkat", "pareshaani": "pareshani",
}

CONTRAST_SPLIT_RE = re.compile(
    r"\s*(?:\bbut\b|\bbt\b|\bhowever\b|\balthough\b|\bthough\b|\bwhereas\b|\byet\b|\bexcept\b|"
    r"\blekin\b|\blekn\b|\bmagar\b|\bparantu\b|\bbaki\b|\bbaaki\b|\bwarna\b|"
    r"लेकिन|मगर|परंतु|परन्तु|किंतु|किन्तु|बाकी)\s*",
    re.I,
)
SENTENCE_SPLIT_RE = re.compile(r"(?<!\d)[.!?।॥;]+(?!\d)|\n+|[!?]{2,}")


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "")


def strip_noise(text: str) -> str:
    """Remove URLs, @mentions and video timestamps (keeps emojis; callers decide)."""
    text = URL_RE.sub(" ", text)
    text = MENTION_RE.sub(" ", text)
    text = TIMESTAMP_RE.sub(" ", text)
    return text


def normalize(text: str) -> str:
    """Lower-cased, NFKC-normalised, noise-free text for matching. Original is kept elsewhere."""
    text = nfkc(text).replace("’", "'").replace("‘", "'").replace("`", "'")
    text = strip_noise(text).lower()
    text = ELONGATION_RE.sub(r"\1\1", text)
    return re.sub(r"\s+", " ", text).strip()


def canon(token: str) -> str:
    return HINGLISH_CANON.get(token, token)


def tokenize(text: str, canonical: bool = True) -> list[str]:
    tokens = TOKEN_RE.findall(normalize(text))
    return [canon(t) for t in tokens] if canonical else tokens


def tokenize_with_punct(normalized_text: str) -> list[str]:
    """Tokens plus ',' markers (used as soft boundaries by the aspect-sentiment linker)."""
    out: list[str] = []
    for match in re.finditer(TOKEN_RE.pattern + r"|,", normalized_text):
        tok = match.group(0)
        out.append(tok if tok == "," else canon(tok))
    return out


def split_sentences_marked(text: str) -> list[tuple[str, bool]]:
    """Sentences with a flag telling whether the sentence ended with a question mark."""
    out: list[tuple[str, bool]] = []
    pos = 0
    for match in SENTENCE_SPLIT_RE.finditer(text):
        piece = text[pos:match.start()].strip()
        if piece:
            out.append((piece, "?" in match.group(0)))
        pos = match.end()
    tail = text[pos:].strip()
    if tail:
        out.append((tail, False))
    return out


def split_sentences(text: str) -> list[str]:
    return [s for s, _ in split_sentences_marked(text)]


def split_clauses_marked(text: str) -> list[tuple[str, bool, str]]:
    """Clauses (sentences split on but / lekin / magar / लेकिन ...) with the question flag of
    their sentence and their position relative to a contrast: ``single`` (no contrast in the
    sentence), ``pre`` (before a connector) or ``post`` (after one)."""
    clauses: list[tuple[str, bool, str]] = []
    for sentence, is_q in split_sentences_marked(text):
        pieces = [p.strip(" ,-–—") for p in CONTRAST_SPLIT_RE.split(sentence)]
        pieces = [p for p in pieces if p]
        for k, piece in enumerate(pieces):
            position = "single" if len(pieces) == 1 else ("post" if k > 0 else "pre")
            clauses.append((piece, is_q, position))
    return clauses


def split_clauses(text: str) -> list[str]:
    return [c for c, _, _ in split_clauses_marked(text)]


def content_hash_key(text: str) -> str:
    """Aggressive normalisation for exact-duplicate detection (copy-paste comments)."""
    t = EMOJI_RE.sub("", normalize(text))
    t = re.sub(r"[^\wऀ-ॿ]+", "", t)
    return t


def has_letters(text: str) -> bool:
    return any(ch.isalpha() for ch in text or "")


def emoji_count(text: str) -> int:
    return sum(len(m) for m in EMOJI_RE.findall(text or ""))


@dataclass
class ScriptProfile:
    latin: int = 0
    devanagari: int = 0
    other_indic: int = 0
    arabic: int = 0
    cjk: int = 0
    hangul: int = 0
    kana: int = 0
    cyrillic: int = 0
    thai: int = 0
    other: int = 0
    dominant_indic: str | None = None

    @property
    def letters(self) -> int:
        return (self.latin + self.devanagari + self.other_indic + self.arabic + self.cjk + self.hangul + self.kana
                + self.cyrillic + self.thai + self.other)


_INDIC_BLOCKS = [
    (0x0980, 0x09FF, "bn"), (0x0A00, 0x0A7F, "pa"), (0x0A80, 0x0AFF, "gu"), (0x0B00, 0x0B7F, "or"),
    (0x0B80, 0x0BFF, "ta"), (0x0C00, 0x0C7F, "te"), (0x0C80, 0x0CFF, "kn"), (0x0D00, 0x0D7F, "ml"),
    (0x0D80, 0x0DFF, "si"),
]


def script_profile(text: str) -> ScriptProfile:
    prof = ScriptProfile()
    indic_counts: dict[str, int] = {}
    for ch in text or "":
        if not ch.isalpha() and not (0x0900 <= ord(ch) <= 0x0DFF):
            continue
        cp = ord(ch)
        if cp < 0x0250:
            prof.latin += 1
        elif 0x0900 <= cp <= 0x097F:
            if cp not in (0x0964, 0x0965):
                prof.devanagari += 1
        elif 0x0980 <= cp <= 0x0DFF:
            prof.other_indic += 1
            for lo, hi, code in _INDIC_BLOCKS:
                if lo <= cp <= hi:
                    indic_counts[code] = indic_counts.get(code, 0) + 1
                    break
        elif 0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F:
            prof.arabic += 1
        elif 0x3040 <= cp <= 0x30FF:
            prof.kana += 1
        elif 0x4E00 <= cp <= 0x9FFF:
            prof.cjk += 1
        elif 0xAC00 <= cp <= 0xD7AF:
            prof.hangul += 1
        elif 0x0400 <= cp <= 0x04FF:
            prof.cyrillic += 1
        elif 0x0E00 <= cp <= 0x0E7F:
            prof.thai += 1
        else:
            prof.other += 1
    if indic_counts:
        prof.dominant_indic = max(indic_counts, key=indic_counts.get)
    return prof
