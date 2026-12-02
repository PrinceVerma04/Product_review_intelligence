"""Conversational RAG over one analysed video ("Ask about this video").

1. Query understanding: aspects (multilingual aspect lexicon), sentiment intent ("complaints",
   "pros", "dikkat"), source intent ("reviewer says" vs "comments"), product (comparison videos),
   list/summary modes.
2. Hybrid retrieval: embedding similarity + aspect/sentiment/source/product matches.
3. Answer: the LLM answers only from retrieved evidence (validated citations); without an LLM, a
   deterministic answer is composed from the aspect aggregates and quotes.
Every answer returns the evidence it is based on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, ValidationFailedError
from app.core.logging import get_logger
from app.ml.aspects import build_aspect_set
from app.ml.embeddings import Embedder
from app.ml.language import detect_language
from app.ml.lexicon import STOPWORDS, load_opinion_lexicon
from app.ml.text import tokenize
from app.models import ChatMessage
from app.retrieval.vector_store import MemoryVectorStore, QdrantVectorStore
from app.summarization.context import AspectView, EvidenceView, ReportContext
from app.summarization.grounding import validate_chat_answer
from app.summarization.llm import get_llm, parse_json_response
from app.summarization.prompts import build_chat_prompt

log = get_logger("chat")

NEG_RE = re.compile(r"\b(complain\w*|problem\w*|issue\w*|negative|bad|cons|drawback\w*|downside\w*|worst|weak\w*|"
                    r"criticis\w*|shikayat\w*|dikkat|kharab\w*|samasya|kami|kamiyan|heat\w*)\b|शिकायत|समस्या|"
                    r"दिक्कत|कमी|कमियां|खराब|नकारात्मक", re.I)
POS_RE = re.compile(r"\b(good|positive|pros|praise\w*|like\w*|love\w*|best|strength\w*|achh\w*|tareef|khoobi\w*|"
                    r"advantage\w*|benefit\w*)\b|अच्छ|खूबी|फायदे|सकारात्मक", re.I)
REVIEWER_RE = re.compile(r"\b(reviewer|youtuber|creator|video says|in the video|he says|she says|review mein|"
                         r"video mein)\b|वीडियो में|रिव्यूअर", re.I)
COMMENT_RE = re.compile(r"\b(comments?|people|users?|viewers?|commenters?|community|owners?|log|logon|buyers?)\b|"
                        r"कमेंट|लोग|यूज़र", re.I)
DESC_RE = re.compile(r"\b(description|specs?|specifications?|link|price in description)\b|विवरण", re.I)
LIST_RE = re.compile(r"\b(show( me)?|list|dikhao|batao sab|comments about)\b|दिखाओ", re.I)
SUMMARY_RE = re.compile(r"\b(summari[sz]e|summary|overall|saar|nichod)\b|सार|सारांश", re.I)

CHAT_T = {
    "en": {
        "aspect": "{A}: community feedback is {cs} ({pos} positive, {neg} negative of {n} independent comments); "
                  "the reviewer is {rs}.",
        "no_comments": "{A}: too few comments to judge; the reviewer is {rs}.",
        "quotes_neg": "Examples of reported problems:", "quotes_pos": "Examples of positive feedback:",
        "quotes": "Most relevant evidence:", "none": "The analysed video and comments do not contain enough evidence "
                                                    "to answer that.",
        "not_discussed": "not discussing it", "S": {"positive": "positive", "negative": "negative", "mixed": "mixed",
                                                   "neutral": "neutral", "insufficient": "too limited to judge"},
    },
    "hi": {
        "aspect": "{A}: कमेंट्स की राय {cs} है ({n} स्वतंत्र कमेंट्स में {pos} सकारात्मक, {neg} नकारात्मक); "
                  "रिव्यूअर की राय {rs} है।",
        "no_comments": "{A}: कमेंट्स बहुत कम हैं; रिव्यूअर की राय {rs} है।",
        "quotes_neg": "बताई गई समस्याओं के उदाहरण:", "quotes_pos": "सकारात्मक प्रतिक्रिया के उदाहरण:",
        "quotes": "सबसे प्रासंगिक सबूत:", "none": "वीडियो और कमेंट्स में इस सवाल का जवाब देने लायक सबूत नहीं मिला।",
        "not_discussed": "चर्चा नहीं की गई", "S": {"positive": "सकारात्मक", "negative": "नकारात्मक",
                                                   "mixed": "मिली-जुली", "neutral": "तटस्थ",
                                                   "insufficient": "तय करने के लिए अपर्याप्त"},
    },
    "hinglish": {
        "aspect": "{A}: comments ki raay {cs} hai ({n} independent comments mein {pos} positive, {neg} negative); "
                  "reviewer ki raay {rs} hai.",
        "no_comments": "{A}: comments bahut kam hain; reviewer ki raay {rs} hai.",
        "quotes_neg": "Batayi gayi problems ke examples:", "quotes_pos": "Positive feedback ke examples:",
        "quotes": "Sabse relevant evidence:", "none": "Video aur comments mein is sawal ka jawab dene layak evidence "
                                                      "nahi mila.",
        "not_discussed": "discuss nahi ki", "S": {"positive": "positive", "negative": "negative", "mixed": "mixed",
                                                  "neutral": "neutral", "insufficient": "judge karne ke liye kam"},
    },
}


@dataclass
class QueryIntent:
    aspects: list[str] = field(default_factory=list)
    sentiment: str | None = None
    source: str | None = None
    products: list[str] = field(default_factory=list)
    list_mode: bool = False
    summary_mode: bool = False


def understand(question: str, ctx: ReportContext) -> QueryIntent:
    aspect_set = build_aspect_set(ctx.category)
    tokens = tokenize(question)
    known = {a.name for a in ctx.aspects}
    aspects = [m.aspect for m in aspect_set.match(tokens)]
    for a in ctx.aspects:  # discovered aspects are matched by name
        if a.origin == "discovered" and a.name.replace("_", " ") in " ".join(tokens):
            aspects.append(a.name)
    intent = QueryIntent(aspects=[a for a in dict.fromkeys(aspects) if a in known or a in aspect_set.aspects])
    neg, pos = bool(NEG_RE.search(question)), bool(POS_RE.search(question))
    if neg and not pos:
        intent.sentiment = "negative"
    elif pos and not neg:
        intent.sentiment = "positive"
    if REVIEWER_RE.search(question):
        intent.source = "transcript"
    elif COMMENT_RE.search(question):
        intent.source = "comment"
    elif DESC_RE.search(question):
        intent.source = "description"
    if ctx.is_comparison:
        from app.ml.product import _count_mentions

        for p in ctx.products:
            names = [tuple(tokenize(p.name))] + ([tuple(tokenize(p.model))] if p.model else [])
            if any(_count_mentions([tokens], n) for n in names if n):
                intent.products.append(p.key)
    intent.list_mode = bool(LIST_RE.search(question))
    intent.summary_mode = bool(SUMMARY_RE.search(question))
    return intent


def _grounded_enough(question: str, evidence: list[tuple[EvidenceView, float]], best_sim: float,
                     provider: str) -> bool:
    """Answer only when the question is about something the evidence actually contains: its content
    words occur in the retrieved evidence (with some semantic similarity), or similarity is high."""
    floor, high = (0.12, 0.45) if provider == "hashing" else (0.3, 0.55)
    if best_sim >= high:
        return True
    lex = load_opinion_lexicon()
    content = {t for t in tokenize(question) if len(t) > 2 and t not in STOPWORDS and t not in lex.question_words}
    if not content:
        return False
    seen = {t for e, _ in evidence[:10] for t in tokenize(e.text)}
    return best_sim >= floor and bool(content & seen)


def _chat_language(requested: str | None, question: str) -> str:
    if requested in ("en", "hi", "hinglish"):
        return requested  # type: ignore[return-value]
    lang = detect_language(question).language
    return {"hi": "hi", "hinglish": "hinglish", "mixed": "hinglish"}.get(lang, "en")


def retrieve(ctx: ReportContext, question: str, intent: QueryIntent, embedder: Embedder, settings: Settings,
             session: Session, top_k: int = 10) -> tuple[list[tuple[EvidenceView, float]], float]:
    qv = embedder.embed([question], kind="query")[0]
    hits = []
    if settings.vector_store == "qdrant":
        try:
            hits = QdrantVectorStore(settings).search(ctx.analysis_id, qv, 200)
        except AppError:
            hits = []
    if not hits:
        hits = MemoryVectorStore(session).search(ctx.analysis_id, qv, 400)
    sims = {h.key: h.score for h in hits}
    scored = []
    for key, sim in sims.items():
        e = ctx.evidence.get(key)
        if e is None or e.flags.get("injection_suspected"):
            continue
        ev_aspects = {a["aspect"]: a["sentiment"] for a in e.aspects}
        aspect_hit = 1.0 if intent.aspects and set(intent.aspects) & set(ev_aspects) else 0.0
        sent_hit = 0.0
        if intent.sentiment and aspect_hit:
            sent_hit = 1.0 if any(ev_aspects.get(a) in (intent.sentiment, "mixed") for a in intent.aspects) else -0.5
        elif intent.sentiment:
            sent_hit = 0.5 if intent.sentiment in ev_aspects.values() else 0.0
        source_hit = 1.0 if intent.source and e.source == intent.source else 0.0
        product_hit = 0.0
        if intent.products:
            product_hit = 1.0 if set(intent.products) & set(e.product_keys) else -0.5
        score = (0.55 * sim + 0.25 * aspect_hit + 0.1 * sent_hit + 0.1 * source_hit + 0.1 * product_hit
                 + 0.02 * min(1.0, e.score))
        scored.append((e, score))
    scored.sort(key=lambda x: x[1], reverse=True)
    best_sim = max(sims.values(), default=0.0)
    return scored[:top_k], best_sim


def _aspect_line(a: AspectView, ctx: ReportContext, t: dict, lang: str) -> tuple[str, list[str]]:
    S = t["S"]
    A = ctx.aspect_display(a.name, lang) + (f" ({ctx.product_name(a.product_key)})" if ctx.is_comparison else "")
    rs = S.get(a.reviewer_stance or "", t["not_discussed"]) if a.reviewer_stance else t["not_discussed"]
    ek = a.evidence_keys
    keys = ek.get("reviewer", [])[:1] + ek.get("negative", [])[:1] + ek.get("positive", [])[:1]
    if a.community_sentiment == "insufficient":
        return t["no_comments"].format(A=A, rs=rs), keys
    com = a.community
    return t["aspect"].format(A=A, cs=S.get(a.community_sentiment, a.community_sentiment),
                              pos=com.get("positive", 0), neg=com.get("negative", 0),
                              n=com.get("opinionated", 0), rs=rs), keys


def extractive_answer(ctx: ReportContext, intent: QueryIntent, evidence: list[tuple[EvidenceView, float]],
                      lang: str) -> tuple[str, list[str]]:
    t = CHAT_T.get(lang, CHAT_T["en"])
    lines: list[str] = []
    keys: list[str] = []
    rows = [a for a in ctx.aspects if a.name in intent.aspects and (not intent.products or a.product_key in intent.products)]
    if not rows and intent.summary_mode and intent.sentiment:
        rows = [a for a in ctx.aspects if a.community_sentiment == intent.sentiment or
                a.reviewer_stance == intent.sentiment][:4]
    for a in rows[:4]:
        line, k = _aspect_line(a, ctx, t, lang)
        lines.append(line)
        keys += k
    quotes = [e for e, _ in evidence if e.source in (intent.source or e.source)]
    if intent.sentiment and intent.aspects:
        quotes = [e for e in quotes if any(x["sentiment"] in (intent.sentiment, "mixed") for x in e.aspects
                                           if x["aspect"] in intent.aspects)] or quotes
    header = t["quotes_neg"] if intent.sentiment == "negative" else t["quotes_pos"] if intent.sentiment == "positive" \
        else t["quotes"]
    shown = quotes[: (6 if intent.list_mode else 3)]
    if shown:
        lines.append(header)
        for e in shown:
            snippet = e.text.replace("\n", " ")[:220]
            prefix = f"[{e.timestamp}] " if e.timestamp else ""
            lines.append(f"- {prefix}“{snippet}” [{e.key}]")
            keys.append(e.key)
    if not lines:
        return t["none"], []
    return "\n".join(lines), list(dict.fromkeys(keys))


def answer_question(session: Session, ctx: ReportContext, question: str, language: str | None, settings: Settings,
                    embedder: Embedder) -> dict:
    question = (question or "").strip()
    limit = settings.pipeline.limits.max_question_length
    if not question:
        raise ValidationFailedError("Please enter a question.")
    if len(question) > limit:
        raise ValidationFailedError(f"Questions are limited to {limit} characters.")
    lang = _chat_language(language, question)
    intent = understand(question, ctx)
    evidence, best_sim = retrieve(ctx, question, intent, embedder, settings, session, top_k=12)
    relevant = bool(intent.aspects) or _grounded_enough(question, evidence, best_sim, embedder.provider)
    method = "extractive"
    answer, keys, insufficient = "", [], False
    if not relevant or not evidence:
        answer, keys, insufficient = CHAT_T.get(lang, CHAT_T["en"])["none"], [], True
    else:
        llm = None
        try:
            llm = get_llm(settings, fast=False)
        except AppError:
            llm = None
        if llm is not None:
            stats_lines = []
            for a in [a for a in ctx.aspects if a.name in intent.aspects][:6] or ctx.aspects[:6]:
                line, _ = _aspect_line(a, ctx, CHAT_T["en"], "en")
                stats_lines.append("- " + line)
            prompt = build_chat_prompt(ctx, question, lang, [e for e, _ in evidence], stats_lines)
            try:
                resp = llm.complete(prompt.system, prompt.user, json_schema={
                    "type": "object", "properties": {"answer": {"type": "string"},
                                                     "evidence_ids": {"type": "array", "items": {"type": "string"}},
                                                     "insufficient_evidence": {"type": "boolean"}},
                    "required": ["answer", "evidence_ids", "insufficient_evidence"], "additionalProperties": False},
                    max_tokens=min(2500, settings.llm_max_output_tokens), purpose="chat")
                validated, ok = validate_chat_answer(parse_json_response(resp.text), ctx, prompt.evidence_keys,
                                                     settings.secret_values())
                if ok and validated["answer"]:
                    answer, keys, insufficient = validated["answer"], validated["evidence_ids"], \
                        validated["insufficient_evidence"]
                    method = "llm"
            except AppError as exc:
                log.warning("chat llm failed", extra={"fields": {"error": exc.code}})
        if method == "extractive":
            answer, keys = extractive_answer(ctx, intent, evidence, lang)
            insufficient = not keys
    session.add(ChatMessage(analysis_id=ctx.analysis_id, role="user", content=question[:2000], language=lang))
    session.add(ChatMessage(analysis_id=ctx.analysis_id, role="assistant", content=answer[:8000], language=lang,
                            evidence_keys=keys, method=method))
    session.commit()
    return {
        "answer": answer, "language": lang, "method": method, "insufficient_evidence": insufficient,
        "evidence": [ctx.evidence[k].to_public() for k in keys if k in ctx.evidence],
        "intent": {"aspects": intent.aspects, "sentiment": intent.sentiment, "source": intent.source,
                   "products": intent.products},
    }

