"""Final report assembly (spec section 21) and Markdown rendering.

Structured parts (aspect table, counts, evidence labels, useful comments, transcript moments,
comparison table, limitations) always come from the deterministic analysis. Only the narrative
fields come from the generator (LLM or extractive). Labels such as sentiment and evidence strength
are emitted as codes so the UI can localise them separately from AI-generated text.
"""

from __future__ import annotations

from typing import Any

from app.summarization.context import ReportContext

DISCLAIMER = {
    "en": "An evidence-grounded summary of the reviewer and community feedback found in the video and its "
          "comments. It is not a verdict on the product.",
    "hi": "यह वीडियो और उसके कमेंट्स में मिली रिव्यूअर और कम्युनिटी की राय का सबूत-आधारित सारांश है। यह प्रोडक्ट पर "
          "अंतिम फ़ैसला नहीं है।",
    "hinglish": "Yeh video aur uske comments mein mili reviewer aur community feedback ka evidence-based summary hai. "
                "Yeh product par final verdict nahi hai.",
}


LIMITATION_T = {
    "hi": {
        "sample_size": "{fetched} कमेंट्स और रिप्लाई का विश्लेषण किया गया{reported}।",
        "comments_disabled": "कमेंट्स बंद हैं, इसलिए कम्युनिटी की राय उपलब्ध नहीं है।",
        "transcript_unavailable": "ट्रांसक्रिप्ट उपलब्ध नहीं है: रिव्यूअर की राय का विश्लेषण नहीं हो सका।",
        "auto_captions": "ट्रांसक्रिप्ट ऑटो-जनरेटेड कैप्शन से है, जिनमें गलतियाँ हो सकती हैं।",
        "transcript_truncated": "ट्रांसक्रिप्ट प्रोसेसिंग सीमा से लंबा था; बाद का हिस्सा विश्लेषित नहीं हुआ।",
        "language_coverage": "कुछ कमेंट्स ऐसी भाषाओं में हैं जिनका सपोर्ट सीमित है; उनकी राय छूट सकती है।",
        "code_mixing": "हिंग्लिश और मिली-जुली भाषा को लेक्सिकॉन और बहुभाषी एम्बेडिंग से समझा जाता है; व्यंग्य और स्लैंग गलत पढ़े जा सकते हैं।",
        "manipulation": "डुप्लिकेट कमेंट्स एक बार गिने गए और निर्देश-जैसे कमेंट्स हटाए गए। संगठित या बॉट गतिविधि से इनकार नहीं किया जा सकता।",
        "selection_bias": "YouTube पर कमेंट करने वाले सभी खरीदारों का प्रतिनिधित्व नहीं करते। संख्याएँ केवल उपलब्ध कमेंट्स के बारे में हैं।",
        "sponsored": "वीडियो में स्पॉन्सरशिप या पेड प्रमोशन का ज़िक्र है; रिव्यूअर की राय प्रभावित हो सकती है।",
        "affiliate": "डिस्क्रिप्शन में एफिलिएट लिंक हैं; इन्हें किसी दावे का सबूत नहीं माना गया।",
        "embedding_fallback": "बहुभाषी एम्बेडिंग मॉडल उपलब्ध नहीं था; भाषाओं के बीच मिलान कमज़ोर है।",
        "product_assignment": "कुछ प्रासंगिक कमेंट्स में किसी खास प्रोडक्ट का नाम नहीं था, इसलिए वे किसी प्रोडक्ट को नहीं दिए गए।",
        "api": "डेटा YouTube Data API से है (केवल सार्वजनिक कमेंट्स); हटाए गए या समीक्षा में रुके कमेंट्स शामिल नहीं हैं।",
        "sentiment_model": "ट्रांसफ़ॉर्मर सेंटिमेंट मॉडल लोड नहीं हो सका; लेक्सिकॉन सेंटिमेंट इस्तेमाल हुआ।",
    },
    "hinglish": {
        "sample_size": "{fetched} comments aur replies analyse kiye gaye{reported}.",
        "comments_disabled": "Comments band hain, isliye community ki raay available nahi hai.",
        "transcript_unavailable": "Transcript available nahi hai: reviewer ki raay analyse nahi ho saki.",
        "auto_captions": "Transcript auto-generated captions se hai, jismein galtiyan ho sakti hain.",
        "transcript_truncated": "Transcript processing limit se lamba tha; baad ka hissa analyse nahi hua.",
        "language_coverage": "Kuch comments aisi languages mein hain jinka support limited hai; unki raay miss ho sakti hai.",
        "code_mixing": "Hinglish aur code-mixed text lexicon aur multilingual embeddings se samjha jata hai; sarcasm aur slang galat padhe ja sakte hain.",
        "manipulation": "Duplicate comments ek baar gine gaye aur instruction jaise comments hata diye gaye. Coordinated ya bot activity ko rule out nahi kiya ja sakta.",
        "selection_bias": "YouTube par comment karne wale saare buyers ko represent nahi karte. Numbers sirf available comments ke baare mein hain.",
        "sponsored": "Video mein sponsorship ya paid promotion disclose hai; reviewer ki raay influence ho sakti hai.",
        "affiliate": "Description mein affiliate links hain; inhe kisi claim ka evidence nahi maana gaya.",
        "embedding_fallback": "Multilingual embedding model available nahi tha; languages ke beech matching kamzor hai.",
        "product_assignment": "Kuch relevant comments mein kisi specific product ka naam nahi tha, isliye unhe kisi product ko assign nahi kiya gaya.",
        "api": "Data YouTube Data API se hai (sirf public comments); deleted ya review mein ruke comments shamil nahi hain.",
        "sentiment_model": "Transformer sentiment model load nahi ho saka; lexicon sentiment use hua.",
    },
}


def localise_limitations(limitations: list[dict], language: str, stats: dict) -> list[dict]:
    table = LIMITATION_T.get(language)
    if not table:
        return limitations
    out = []
    for lim in limitations:
        tmpl = table.get(lim.get("code", ""))
        if tmpl is None:
            out.append(lim)
            continue
        reported = stats.get("comments_reported_by_youtube")
        suffix = ""
        if reported:
            suffix = f" (YouTube के अनुसार लगभग {reported} में से)" if language == "hi" else f" (YouTube ke hisaab se lagbhag {reported} mein se)"
        out.append({**lim, "message": tmpl.format(fetched=stats.get("comments_fetched", 0), reported=suffix),
                    "message_en": lim.get("message")})
    return out


def _aspect_rows(ctx: ReportContext, notes: dict[str, str], language: str) -> list[dict]:
    rows = []
    for a in ctx.aspects:
        ek = a.evidence_keys
        sentiment = a.community_sentiment if a.community_sentiment != "insufficient" else (
            a.reviewer_stance if a.reviewer_stance in ("positive", "negative", "mixed") else "insufficient")
        rows.append({
            "aspect": a.name,
            "display": ctx.aspect_display(a.name, language),
            "product_key": a.product_key,
            "origin": a.origin,
            "sentiment": sentiment,
            "community_sentiment": a.community_sentiment,
            "community": a.community,
            "reviewer_stance": a.reviewer_stance,
            "reviewer": a.reviewer,
            "agreement": a.agreement,
            "confidence": a.confidence_label,
            "confidence_basis": a.confidence_basis,
            "evidence_ids": (ek.get("reviewer", [])[:2] + ek.get("positive", [])[:3] + ek.get("negative", [])[:3]
                             + ek.get("description", [])[:1]),
            "evidence_keys": ek,
            "note": notes.get(f"{a.product_key}:{a.name}") or notes.get(a.name),
        })
    return rows


def _comparison(ctx: ReportContext, language: str) -> list[dict] | None:
    if not ctx.is_comparison:
        return None
    table: dict[str, dict[str, Any]] = {}
    for a in ctx.aspects:
        if not a.product_key:
            continue
        row = table.setdefault(a.name, {"aspect": a.name, "display": ctx.aspect_display(a.name, language),
                                        "products": {}})
        row["products"][a.product_key] = {
            "community_sentiment": a.community_sentiment, "reviewer_stance": a.reviewer_stance,
            "positive": a.community.get("positive", 0), "negative": a.community.get("negative", 0),
            "independent": a.community.get("independent", 0), "confidence": a.confidence_label,
            "evidence_ids": a.evidence_keys.get("reviewer", [])[:1] + a.evidence_keys.get("positive", [])[:1]
            + a.evidence_keys.get("negative", [])[:1],
        }
    return sorted(table.values(), key=lambda r: -len(r["products"]))


def assemble_report(ctx: ReportContext, prose: dict, language: str, generation: dict) -> dict:
    notes = {}
    for n in prose.get("aspect_notes", []):
        if n.get("aspect"):
            notes.setdefault(n["aspect"], n["text"])
    conflicts = []
    prose_conflicts = {c.get("aspect"): c for c in prose.get("conflicts", []) if c.get("aspect")}
    for c in ctx.conflicts:
        p = prose_conflicts.get(c.aspect)
        conflicts.append({
            "aspect": c.aspect, "display": ctx.aspect_display(c.aspect, language), "product_key": c.product_key,
            "type": c.conflict_type, "severity": c.severity,
            "text": p["text"] if p else c.description,
            "evidence_ids": p["evidence_ids"] if p else (c.side_a.get("evidence_keys", [])[:3] +
                                                         c.side_b.get("evidence_keys", [])[:4]),
            "side_a": c.side_a, "side_b": c.side_b,
        })
    moments = []
    for key in ctx.transcript_moment_keys:
        e = ctx.evidence.get(key)
        if e:
            moments.append({"evidence_id": key, "timestamp": e.timestamp, "start_time": e.start_time, "url": e.url,
                            "text": e.text, "aspects": e.aspects})
    product_info = [{"evidence_id": k, "text": e.text, "aspects": [a["aspect"] for a in e.aspects]}
                    for k, e in ctx.evidence.items() if e.source == "description"][:15]
    referenced: set[str] = set()
    for section in prose.values():
        for item in section:
            referenced.update(item.get("evidence_ids", []))
    for row in _aspect_rows(ctx, notes, language):
        referenced.update(row["evidence_ids"])
    for c in conflicts:
        referenced.update(c["evidence_ids"])
    referenced.update(ctx.useful_comment_keys)
    referenced.update(ctx.transcript_moment_keys)
    referenced.update(p["evidence_id"] for p in product_info)
    for a in ctx.aspects:
        for keys in a.evidence_keys.values():
            referenced.update(keys)
    for c in ctx.clusters:
        referenced.update(c.member_keys[:20])
        if c.representative_key:
            referenced.add(c.representative_key)
    report = {
        "schema_version": 1,
        "language": language,
        "disclaimer": DISCLAIMER.get(language, DISCLAIMER["en"]),
        "video": ctx.video,
        "products": [{"key": p.key, "name": p.name, "brand": p.brand, "model": p.model, "category": p.category,
                      "confidence": p.confidence, "source": p.source} for p in ctx.products],
        "needs_product_confirmation": ctx.needs_product_confirmation,
        "category": ctx.category,
        "quick_summary": prose.get("quick_summary", []),
        "key_positives": prose.get("key_positives", []),
        "key_negatives": prose.get("key_negatives", []),
        "aspects": _aspect_rows(ctx, notes, language),
        "comparison": _comparison(ctx, language),
        "reviewer_perspective": prose.get("reviewer_perspective", []),
        "community_perspective": prose.get("community_perspective", []),
        "common_experiences": prose.get("common_experiences", []),
        "conflicts": conflicts,
        "product_information": {"facts": product_info, "flags": ctx.description,
                                "has_paid_product_placement": ctx.video.get("has_paid_product_placement")},
        "useful_comments": ctx.useful_comment_keys,
        "transcript_moments": moments,
        "statistics": {k: ctx.stats.get(k) for k in (
            "comments_fetched", "top_level_comments", "replies", "comments_reported_by_youtube", "relevant_comments",
            "spam_filtered", "duplicates", "injection_flagged", "claimed_experience_comments", "languages",
            "relevant_languages", "comment_types", "transcript_available", "transcript_provider",
            "transcript_language", "transcript_auto_generated", "clusters", "aspects", "content_language")},
        "clusters": [{"key": c.key, "aspect": c.aspect, "display": ctx.aspect_display(c.aspect, language),
                      "product_key": c.product_key, "sentiment": c.sentiment, "size": c.size,
                      "independent_count": c.independent_count, "representative_id": c.representative_key,
                      "member_ids": c.member_keys[:20], "languages": c.languages}
                     for c in ctx.clusters if c.independent_count >= 1][:40],
        "limitations": localise_limitations(ctx.limitations, language, ctx.stats),
        "evidence": {k: ctx.evidence[k].to_public() for k in sorted(referenced) if k in ctx.evidence},
        "generation": generation,
    }
    return report


SENT = {"positive": "positive", "negative": "negative", "mixed": "mixed", "neutral": "neutral",
        "insufficient": "insufficient evidence"}
CONF = {"high": "High evidence", "moderate": "Moderate evidence", "limited": "Limited evidence"}


def _cite(ids: list[str]) -> str:
    return f" [{', '.join(ids)}]" if ids else ""


def render_markdown(report: dict) -> str:
    lines: list[str] = ["# Product Summary", "", f"_{report['disclaimer']}_", ""]
    lines.append("## Product")
    for p in report["products"]:
        lines.append(f"- **{p['name']}** ({p.get('brand') or 'unknown brand'}, {p['category']}) - identification "
                     f"confidence {p['confidence']:.2f}")
    lines += ["", "## Quick Summary"]
    lines += [f"{c['text']}{_cite(c['evidence_ids'])}" for c in report["quick_summary"]]
    for title, key in (("Key Positives", "key_positives"), ("Key Negatives", "key_negatives")):
        lines += ["", f"## {title}"]
        lines += [f"- {c['text']}{_cite(c['evidence_ids'])}" for c in report[key]] or ["- (none identified)"]
    lines += ["", "## Aspect-wise Feedback", "", "| Aspect | Sentiment | Evidence | Confidence |",
              "|--------|-----------|----------|------------|"]
    for row in report["aspects"]:
        prod = f" ({row['product_key']})" if report.get("comparison") else ""
        com = row["community"]
        counts = f"+{com.get('positive', 0)}/-{com.get('negative', 0)} of {com.get('independent', 0)}"
        lines.append(f"| {row['display']}{prod} | {SENT.get(row['sentiment'], row['sentiment'])} "
                     f"(reviewer: {row['reviewer_stance'] or 'n/a'}) | {counts}; {', '.join(row['evidence_ids'][:4])} "
                     f"| {CONF.get(row['confidence'], row['confidence'])} |")
    for title, key in (("Reviewer Perspective", "reviewer_perspective"), ("Community Perspective", "community_perspective"),
                       ("Common User Experiences", "common_experiences")):
        lines += ["", f"## {title}"]
        lines += [f"- {c['text']}{_cite(c['evidence_ids'])}" for c in report[key]] or ["- (none)"]
    lines += ["", "## Conflicting Feedback"]
    lines += [f"- {c['text']}{_cite(c['evidence_ids'])}" for c in report["conflicts"]] or ["- (none detected)"]
    lines += ["", "## Most Useful Comments"]
    for key in report["useful_comments"]:
        e = report["evidence"].get(key)
        if e:
            lines.append(f"- [{key}] ({e.get('like_count') or 0} likes) {e['text'][:300]}")
    lines += ["", "## Important Transcript Moments"]
    for m in report["transcript_moments"]:
        lines.append(f"- [{m['timestamp']}]({m['url']}) [{m['evidence_id']}] {m['text'][:200]}")
    if not report["transcript_moments"]:
        lines.append("- (transcript unavailable)")
    lines += ["", "## Limitations"]
    lines += [f"- {lim['message']}" for lim in report["limitations"]]
    return "\n".join(lines) + "\n"
