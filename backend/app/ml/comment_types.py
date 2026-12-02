"""Rule-based comment-type classification (multi-label with a primary type).

Types: product_experience, product_praise, product_criticism, technical_question, product_question,
purchase_recommendation, price_discussion, comparison, feature_discussion, complaint,
shipping_order, off_topic, spam, promotional, meme_joke, video_appreciation.

Only product-relevant types carry weight in the summary (see ``scoring.type_multipliers``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PRODUCT_TYPES = {
    "product_experience", "product_praise", "product_criticism", "technical_question", "product_question",
    "purchase_recommendation", "price_discussion", "comparison", "feature_discussion", "complaint",
}
ALL_TYPES = sorted(PRODUCT_TYPES | {"shipping_order", "off_topic", "spam", "promotional", "meme_joke",
                                    "video_appreciation"})

TECH_ASPECTS = {"software", "performance", "cpu", "gpu", "storage", "connectivity", "charging", "display", "ports",
                "app", "programs", "smart_features", "gaming_features", "fitness_tracking", "autofocus", "video"}

_VIDEO_APPRECIATION = re.compile(
    r"\b(great|nice|good|awesome|amazing|best|honest|detailed|helpful|informative|excellent|wonderful|superb|mast|"
    r"badhiya|zabardast|shandar)\s+(video|review|content|explanation|vlog|editing|work|job)\b|"
    r"\b(thanks?|thank you|thx|dhanyavad|shukriya)\b.{0,30}\b(video|review|sharing|info|information|explaining)\b|"
    r"\b(love|loved) (your|ur|the) (videos?|channel|content|reviews?)\b|\byour (videos?|reviews?|channel)\b|"
    r"\b(keep it up|keep going|well explained|nicely explained|beautifully explained|new subscriber|subscribed)\b|"
    r"\b(bhai|sir|bro) (ki|ka|aapki|aapka)? ?(video|review)\b|\b(video|review) (bahut|kaafi|ekdum)? ?"
    r"(achha|achhi|badhiya|mast|helpful)\b|वीडियो (बहुत )?(अच्छा|अच्छी|बढ़िया)|"
    r"\b(first|1st)\b[!. ]*$|\bwho('?s| is) (here|watching)\b|\bnotification squad\b", re.I)
_MEME = re.compile(r"(😂|🤣|😆|😹|💀){2,}|\b(lol|lmao|rofl|haha+|hehe+|xd)\b|\bmeme\b|\bbruh\b", re.I)
_SHIPPING = re.compile(
    r"\b(delivery|delivered|shipping|shipped|courier|parcel|order(ed)?|refund|return(ed)?|replacement|"
    r"cancel(l?ed)?|tracking|seller|amazon|flipkart)\b.{0,40}\b(late|delay(ed)?|damaged|wrong|missing|not received|"
    r"issue|problem|days|week|fast|quick|on time|received|cancel)|डिलीवरी|पार्सल", re.I)
_RECOMMEND = re.compile(
    r"\b(should i (buy|get|go for)|worth buying|worth it\?|go for it|must buy|don'?t buy|do not buy|avoid|"
    r"recommend(ed)?|buy it|skip it|stay away|le lo|lelo|mat lo|mat lena|lena chahiye|le sakte|lu ya|loon ya|"
    r"kharidna chahiye|kharid lo|khareed lo|go with|better option|instead buy)\b|लेना चाहिए|मत लेना|ले लो", re.I)
_COMPARISON = re.compile(
    r"\b(vs\.?|versus|v/s|compared to|comparison|better than|worse than|than (the )?\w+|se (better|achha|behtar|"
    r"kam|zyada)|ke mukable|ke muqable|mukabla|instead of|over the|switch(ed)? from|upgrade from)\b|से बेहतर|तुलना", re.I)
_QUESTION_START = re.compile(
    r"^\s*(what|which|who|how|why|when|where|is|are|does|do|did|can|could|should|will|would|any(one|body)?|"
    r"kya|kaise|kaisa|kaisi|kitna|kitni|kitne|kab|kaun|kon|konsa|kaunsa|kyun|क्या|कैसे|कैसा|कैसी|कितना|कौन|कब)\b",
    re.I)
_COMPLAINT = re.compile(
    r"\b(issue|issues|problem|problems|defect|defective|faulty|stopped working|not working|broke|broken|dead|"
    r"died|kharab|band ho|dikkat|samasya|pareshani|complaint|disappointed|regret|worst|scam|fraud|refund)\b|"
    r"खराब|दिक्कत|समस्या|परेशानी|बंद हो", re.I)


@dataclass
class TypeResult:
    primary: str
    labels: list[str]
    is_question: bool


def is_question(text: str) -> bool:
    return "?" in (text or "") or bool(_QUESTION_START.search(text or ""))


def classify_comment(text: str, *, spam_score: float, is_promotional: bool, injection: bool, aspects: dict[str, str],
                     overall_sentiment: str, experience_label: str, mentions_product: bool,
                     mentions_other_product: bool = False, spam_threshold: float = 0.5) -> TypeResult:
    """``aspects`` maps aspect name -> sentiment label for this comment."""
    labels: list[str] = []
    text = text or ""
    question = is_question(text)
    has_aspects = bool(aspects)
    product_signal = has_aspects or mentions_product
    sentiments = set(aspects.values()) | ({overall_sentiment} if product_signal else set())

    if is_promotional:
        labels.append("promotional")
    if spam_score >= spam_threshold or injection:
        labels.append("spam")
    if _SHIPPING.search(text):
        labels.append("shipping_order")
    if _VIDEO_APPRECIATION.search(text):
        labels.append("video_appreciation")
    if _MEME.search(text):
        labels.append("meme_joke")
    if _RECOMMEND.search(text) and product_signal:
        labels.append("purchase_recommendation")
    if (_COMPARISON.search(text) or mentions_other_product) and product_signal:
        labels.append("comparison")
    if "price" in aspects:
        labels.append("price_discussion")
    if question and product_signal:
        labels.append("technical_question" if set(aspects) & TECH_ASPECTS else "product_question")
    if experience_label in ("claimed_strong", "claimed") and product_signal:
        labels.append("product_experience")
    if product_signal and _COMPLAINT.search(text) and ("negative" in sentiments or "mixed" in sentiments):
        labels.append("complaint")
    if product_signal and not question:
        if "negative" in sentiments and "positive" not in sentiments:
            labels.append("product_criticism")
        elif "positive" in sentiments and "negative" not in sentiments:
            labels.append("product_praise")
        elif "mixed" in sentiments or {"positive", "negative"} <= sentiments:
            labels.append("product_criticism" if overall_sentiment == "negative" else "product_praise")
    if has_aspects and not labels:
        labels.append("feature_discussion")
    if not labels:
        labels.append("off_topic")

    order = ["spam", "promotional", "product_experience", "complaint", "technical_question", "product_question",
             "comparison", "purchase_recommendation", "price_discussion", "product_criticism", "product_praise",
             "feature_discussion", "shipping_order", "video_appreciation", "meme_joke", "off_topic"]
    # A product opinion inside a "great video!" comment is still product content.
    if "video_appreciation" in labels and not has_aspects:
        primary = "video_appreciation" if "spam" not in labels else "spam"
    elif "meme_joke" in labels and not has_aspects and not mentions_product:
        primary = "meme_joke"
    else:
        primary = next(t for t in order if t in labels)
    return TypeResult(primary, list(dict.fromkeys(labels)), question)
