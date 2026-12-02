"""Per-text language identification tuned for Indian YouTube comment sections.

Labels:

* ``en``        English
* ``hi``        Hindi in Devanagari
* ``hinglish``  romanised Hindi / Hindi-English code-mixing written in Latin script
* ``mixed``     Devanagari and Latin script mixed in one text ("Camera अच्छा है but ...")
* other ISO 639-1 codes (``bn``, ``ta``, ``es`` ...) from script detection or ``langdetect``
* ``und``       undetermined (emoji-only, too short, numbers)

Generic detectors (langdetect, fastText) label Hinglish as English/Indonesian/etc. because it is
Latin-script, so Hinglish is detected with a weighted lexicon of romanised Hindi function words
and common content words; ambiguous ones ("to", "me", "main", "do") get a small weight.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from app.ml.text import script_profile, tokenize

# Strong romanised-Hindi indicators (canonical spellings; see text.HINGLISH_CANON for variants).
HINDI_ROMAN_STRONG = set("""
hai hain ho hoga hogi hoge hota hoti hote hua hui hue tha thi nahi na mat kya kyun kaise kaisa kaisi kitna kitni kitne
kab kahan kaha kaun kon konsa kaunsa kis kisi kuch kuchh sab sabhi bahut bhi aur ya ki ka ke ko se mein mera meri mere
tera teri tere apna apni apne uska uski uske iska iski iske isme usme ismein ye yeh yah wo woh vo voh yaha yahan waha
wahan abhi phir fir toh bas sirf bilkul ekdum thoda thodi thode zyada kam achha achhi achhe bura buri bekar bakwas
ghatiya mast zabardast badhiya shandar kamal sasta sasti mehenga mehengi paisa paise wala wali wale liya liye lena lelo
diya diye dena karo kar karna karta karti karte kiya raha rahi rahe gaya gayi chal chalta chalti chalte chalega chalegi
din mahina mahine saal ghante ghanta garam garmi jaldi dheere dhire theek sahi galat pura puri poora dikkat pareshani
samasya khatam kharab yaar bhai dost log logo logon sabko mujhe mujhko humko hume hamein tum tumhara aap aapka aapki
aapke unka unki unke hum hamara hamari matlab lekin magar kyunki kyuki isliye agar warna jab tab bina saath sath baare
baat chahiye chaiye sakta sakti sakte lagta lagti lagte laga lagi dekho dekha dekhi suna samajh pata hoon hu hun gaye
wahi yahi aisa aisi aise waisa jaisa itna itni utna arey arre haan hn haina kaafi accha vala vali kyaa mujhse humne
maine usne unhone wapas waapas chalu band naya nayi purana purani kharida kharidi khareeda le liye milta milti mila
mili dikhta dikhti bekaar faltu jhakkas lajawab bindaas paisa-vasool vasool ekdam jaisi waise
""".split())

# Ambiguous with English words: count only a little.
HINDI_ROMAN_WEAK = {"to": 0.25, "me": 0.3, "main": 0.3, "do": 0.2, "are": 0.15, "ha": 0.3, "par": 0.4, "so": 0.1,
                    "hi": 0.3, "bus": 0.1, "the": 0.0, "he": 0.1, "pe": 0.6, "mai": 0.6, "ab": 0.5, "jo": 0.5,
                    "koi": 0.8, "kuch": 1.0, "de": 0.3, "lo": 0.3, "dil": 0.6, "ek": 0.8, "baki": 0.8, "pr": 0.5}

ENGLISH_FUNCTION = set("""
the a an is are was were be been being am it its it's this that these those very really so too not no never and but or
if then than with without for of to in on at by from about after before during into over under again also just only
i i'm i've i'd me my mine you your yours he she his her we our they their them what which who whom why how when where
have has had do does did done will would can could should may might must shall there here because while until though
good great bad worst best better nice awesome amazing excellent terrible poor love like hate dont don't doesn't didn't
isn't wasn't won't can't cannot couldn't should've much many more most less some any all every each other same such
buy bought using used use worth price issue issues problem problems quality feel feels looks look seems after since
months weeks days years one two three first last still even ever already yet get got make made go going went come
""".split())


@dataclass
class LanguageResult:
    language: str
    confidence: float
    hindi_score: float = 0.0
    english_score: float = 0.0
    script: str = "latin"


_langdetect_ready = False


def _langdetect(text: str) -> tuple[str, float] | None:
    global _langdetect_ready
    try:
        from langdetect import DetectorFactory, detect_langs
        from langdetect.lang_detect_exception import LangDetectException
    except ImportError:  # pragma: no cover
        return None
    if not _langdetect_ready:
        DetectorFactory.seed = 0
        _langdetect_ready = True
    try:
        best = detect_langs(text)[0]
    except LangDetectException:
        return None
    return best.lang, float(best.prob)


def detect_language(text: str) -> LanguageResult:
    prof = script_profile(text)
    letters = prof.letters
    if letters < 2:
        return LanguageResult("und", 1.0, script="none")

    # Non-Latin, non-Devanagari scripts first.
    if prof.other_indic > max(prof.latin, prof.devanagari):
        return LanguageResult(prof.dominant_indic or "und", 0.9, script="indic")
    if prof.hangul > letters * 0.3:
        return LanguageResult("ko", 0.95, script="hangul")
    if prof.kana > 0 and (prof.kana + prof.cjk) > letters * 0.3:
        return LanguageResult("ja", 0.9, script="cjk")
    if prof.cjk > letters * 0.3:
        return LanguageResult("zh", 0.9, script="cjk")
    if prof.thai > letters * 0.3:
        return LanguageResult("th", 0.95, script="thai")
    if prof.arabic > letters * 0.5:
        guess = _langdetect(text)
        code = guess[0] if guess and guess[0] in ("ar", "ur", "fa") else "ur"
        return LanguageResult(code, 0.7, script="arabic")
    if prof.cyrillic > letters * 0.5:
        guess = _langdetect(text)
        return LanguageResult(guess[0] if guess else "ru", 0.8, script="cyrillic")

    deva_ratio = prof.devanagari / max(1, prof.devanagari + prof.latin)
    if prof.devanagari:
        if deva_ratio >= 0.85:
            return LanguageResult("hi", 0.95, script="devanagari")
        return LanguageResult("mixed", 0.85, script="mixed")

    tokens = [t for t in tokenize(text) if t.isalpha()]
    if not tokens:
        return LanguageResult("und", 0.6)
    hindi = 0.0
    english = 0.0
    for tok in tokens:
        if tok in HINDI_ROMAN_STRONG:
            hindi += 1.0
        elif tok in HINDI_ROMAN_WEAK:
            hindi += HINDI_ROMAN_WEAK[tok]
        if tok in ENGLISH_FUNCTION:
            english += 1.0
    n = len(tokens)
    ratio = hindi / n
    if (hindi >= 2 and ratio >= 0.2) or (hindi >= 1 and n <= 4 and ratio >= 0.25 and english < hindi):
        conf = min(0.95, 0.55 + ratio)
        return LanguageResult("hinglish", round(conf, 2), hindi, english)
    if english >= 1 or n <= 3:
        conf = min(0.95, 0.5 + english / n)
        return LanguageResult("en", round(conf, 2), hindi, english)
    guess = _langdetect(text) if n >= 4 else None
    if guess and guess[1] >= 0.9 and guess[0] not in ("en", "so", "tl", "id", "sw", "cy"):
        return LanguageResult(guess[0], round(guess[1], 2), hindi, english)
    return LanguageResult("en", 0.5, hindi, english)


def language_distribution(labels: list[str]) -> dict[str, int]:
    return dict(Counter(labels).most_common())


def dominant_language(labels: list[str]) -> str:
    """Most suitable report language for ``auto`` mode: Hindi/Hinglish when they dominate."""
    counts = Counter(lab for lab in labels if lab != "und")
    if not counts:
        return "en"
    total = sum(counts.values())
    hi = counts.get("hi", 0)
    hing = counts.get("hinglish", 0) + counts.get("mixed", 0)
    en = counts.get("en", 0)
    if hi / total >= 0.5:
        return "hi"
    if (hi + hing) / total >= 0.5 and hing >= hi:
        return "hinglish"
    if (hi + hing) / total >= 0.5:
        return "hi"
    if en / total >= 0.4:
        return "en"
    return "en"
