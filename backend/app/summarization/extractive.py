"""Deterministic, template-based report prose (no LLM).

Used when ``LLM_PROVIDER=none``, when the LLM fails, and per section when an LLM section has no
valid (cited) claims. Every sentence is built from the computed aggregates and cites evidence ids,
so this path cannot hallucinate; it is also the "extractive baseline" in the evaluation.
"""

from __future__ import annotations

from app.summarization.context import AspectView, ReportContext

T = {
    "en": {
        "intro": "This is an evidence-grounded summary of {sources} for {product}.",
        "src_both": "the reviewer's video and {n} relevant comments",
        "src_comments": "{n} relevant comments (no transcript was available)",
        "src_reviewer": "the reviewer's video (no relevant comments were found)",
        "src_none": "very little available evidence",
        "strengths": "Most-discussed strengths: {items}.",
        "concerns": "Most-reported concerns: {items}.",
        "conflict": "Reviewer and community disagree on {items}; both sides are shown below.",
        "limited": "Evidence is limited for {items}.",
        "pos_comm": "{A}: {pos} of {n} independent comments are positive",
        "neg_comm": "{A}: {neg} of {n} independent comments report problems",
        "rev_agree_pos": "; the reviewer is also positive", "rev_against_pos": ", although the reviewer is critical",
        "rev_agree_neg": "; the reviewer is also critical", "rev_against_neg": ", although the reviewer is positive",
        "rev_only_pos": "{A}: the reviewer is positive (little community feedback)",
        "rev_only_neg": "{A}: the reviewer is critical (little community feedback)",
        "reviewer_pos": "The reviewer is positive about {items}.",
        "reviewer_neg": "The reviewer is critical of {items}.",
        "reviewer_mixed": "The reviewer gives a mixed view of {items}.",
        "reviewer_none": "Transcript unavailable: the reviewer's own assessment could not be analysed.",
        "reviewer_quiet": "The transcript does not contain clear evaluative statements about specific aspects.",
        "comm_pos": "Commenters are mostly positive about {items}.",
        "comm_neg": "Commenters mostly report problems with {items}.",
        "comm_split": "Commenter opinions are split on {items}.",
        "comm_exp": "{k} relevant comments describe claimed ownership or use (not verified).",
        "comm_none": "No product-relevant comments were found.",
        "cluster": "{n} independent comments ({A}, {S}): “{text}”",
        "rvc": "{A}: the reviewer is {rv}, while {n} independent comments report a {cv} experience. "
               "The available evidence does not establish a single consistent experience.",
        "split": "{A}: commenters are split ({pos} positive, {neg} negative).",
        "claim_vs": "{A}: the description makes claims about it, while {n} comments report problems.",
        "note": "{A}: community {cs}, reviewer {rs}.",
        "not_discussed": "not discussed",
        "insufficient": "too few comments",
        "and": "and",
        "S": {"positive": "positive", "negative": "negative", "mixed": "mixed", "neutral": "neutral"},
    },
    "hi": {
        "intro": "यह {product} के बारे में {sources} पर आधारित, सबूत-आधारित सारांश है।",
        "src_both": "रिव्यूअर के वीडियो और {n} प्रासंगिक कमेंट्स",
        "src_comments": "{n} प्रासंगिक कमेंट्स (ट्रांसक्रिप्ट उपलब्ध नहीं था)",
        "src_reviewer": "रिव्यूअर के वीडियो (कोई प्रासंगिक कमेंट नहीं मिला)",
        "src_none": "बहुत कम उपलब्ध सबूत",
        "strengths": "सबसे ज़्यादा सराहे गए पहलू: {items}।",
        "concerns": "सबसे ज़्यादा बताई गई समस्याएँ: {items}।",
        "conflict": "{items} पर रिव्यूअर और कमेंट्स की राय अलग है; दोनों पक्ष नीचे दिखाए गए हैं।",
        "limited": "{items} के लिए सबूत सीमित हैं।",
        "pos_comm": "{A}: {n} स्वतंत्र कमेंट्स में से {pos} सकारात्मक हैं",
        "neg_comm": "{A}: {n} स्वतंत्र कमेंट्स में से {neg} समस्याएँ बताते हैं",
        "rev_agree_pos": "; रिव्यूअर भी सकारात्मक है", "rev_against_pos": ", हालाँकि रिव्यूअर आलोचनात्मक है",
        "rev_agree_neg": "; रिव्यूअर भी आलोचनात्मक है", "rev_against_neg": ", हालाँकि रिव्यूअर सकारात्मक है",
        "rev_only_pos": "{A}: रिव्यूअर सकारात्मक है (कमेंट्स में कम प्रतिक्रिया)",
        "rev_only_neg": "{A}: रिव्यूअर आलोचनात्मक है (कमेंट्स में कम प्रतिक्रिया)",
        "reviewer_pos": "रिव्यूअर इन पहलुओं से संतुष्ट है: {items}।",
        "reviewer_neg": "रिव्यूअर इनकी आलोचना करता है: {items}।",
        "reviewer_mixed": "इन पर रिव्यूअर की राय मिली-जुली है: {items}।",
        "reviewer_none": "ट्रांसक्रिप्ट उपलब्ध नहीं है, इसलिए रिव्यूअर की राय का विश्लेषण नहीं हो सका।",
        "reviewer_quiet": "ट्रांसक्रिप्ट में किसी खास पहलू पर स्पष्ट मूल्यांकन नहीं मिला।",
        "comm_pos": "कमेंट्स ज़्यादातर इन पर सकारात्मक हैं: {items}।",
        "comm_neg": "कमेंट्स में ज़्यादातर इन पर समस्याएँ बताई गई हैं: {items}।",
        "comm_split": "इन पर कमेंट्स बँटे हुए हैं: {items}।",
        "comm_exp": "{k} प्रासंगिक कमेंट्स में यूज़र्स ने खुद इस्तेमाल करने का दावा किया है (सत्यापित नहीं)।",
        "comm_none": "कोई प्रासंगिक कमेंट नहीं मिला।",
        "cluster": "{n} स्वतंत्र कमेंट्स ({A}, {S}): “{text}”",
        "rvc": "{A}: रिव्यूअर की राय {rv} है, जबकि {n} स्वतंत्र कमेंट्स {cv} अनुभव बताते हैं। उपलब्ध सबूत किसी "
               "एक जैसे अनुभव को साबित नहीं करते।",
        "split": "{A}: कमेंट्स बँटे हुए हैं ({pos} सकारात्मक, {neg} नकारात्मक)।",
        "claim_vs": "{A}: डिस्क्रिप्शन में इसके बारे में दावे हैं, जबकि {n} कमेंट्स समस्याएँ बताते हैं।",
        "note": "{A}: कमेंट्स {cs}, रिव्यूअर {rs}।",
        "not_discussed": "चर्चा नहीं",
        "insufficient": "बहुत कम कमेंट्स",
        "and": "और",
        "S": {"positive": "सकारात्मक", "negative": "नकारात्मक", "mixed": "मिली-जुली", "neutral": "तटस्थ"},
    },
    "hinglish": {
        "intro": "Yeh {product} ka evidence-based summary hai, jo {sources} par based hai.",
        "src_both": "reviewer ki video aur {n} relevant comments",
        "src_comments": "{n} relevant comments (transcript available nahi tha)",
        "src_reviewer": "reviewer ki video (koi relevant comment nahi mila)",
        "src_none": "bahut kam available evidence",
        "strengths": "Sabse zyada tareef: {items}.",
        "concerns": "Sabse zyada complaints: {items}.",
        "conflict": "{items} par reviewer aur comments ki raay alag hai; dono sides neeche di gayi hain.",
        "limited": "{items} ke liye evidence kam hai.",
        "pos_comm": "{A}: {n} independent comments mein se {pos} positive hain",
        "neg_comm": "{A}: {n} independent comments mein se {neg} problems bata rahe hain",
        "rev_agree_pos": "; reviewer bhi positive hai", "rev_against_pos": ", lekin reviewer critical hai",
        "rev_agree_neg": "; reviewer bhi critical hai", "rev_against_neg": ", lekin reviewer positive hai",
        "rev_only_pos": "{A}: reviewer positive hai (comments mein kam feedback)",
        "rev_only_neg": "{A}: reviewer critical hai (comments mein kam feedback)",
        "reviewer_pos": "Reviewer in cheezon se khush hai: {items}.",
        "reviewer_neg": "Reviewer in cheezon ki aalochna karta hai: {items}.",
        "reviewer_mixed": "In par reviewer ki raay mixed hai: {items}.",
        "reviewer_none": "Transcript available nahi hai, isliye reviewer ki raay analyse nahi ho saki.",
        "reviewer_quiet": "Transcript mein kisi khaas aspect par clear raay nahi mili.",
        "comm_pos": "Comments zyadatar in par positive hain: {items}.",
        "comm_neg": "Comments mein zyadatar in par problems batayi gayi hain: {items}.",
        "comm_split": "In par comments bante hue hain: {items}.",
        "comm_exp": "{k} relevant comments mein users ne khud use karne ka claim kiya hai (verified nahi).",
        "comm_none": "Koi relevant comment nahi mila.",
        "cluster": "{n} independent comments mein yeh baat aayi ({A}, {S}): “{text}”",
        "rvc": "{A}: reviewer ki raay {rv} hai, jabki {n} independent comments {cv} experience batate hain. "
               "Available evidence se ek consistent experience sabit nahi hota.",
        "split": "{A}: comments bante hue hain ({pos} positive, {neg} negative).",
        "claim_vs": "{A}: description mein iske baare mein claims hain, jabki {n} comments problems batate hain.",
        "note": "{A}: comments {cs}, reviewer {rs}.",
        "not_discussed": "discuss nahi kiya",
        "insufficient": "bahut kam comments",
        "and": "aur",
        "S": {"positive": "positive", "negative": "negative", "mixed": "mixed", "neutral": "neutral"},
    },
}


def tmpl(language: str) -> dict:
    return T.get(language, T["en"])


def _join(items: list[str], t: dict) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {t['and']} " + items[-1]


def _label(a: AspectView, ctx: ReportContext, lang: str) -> str:
    name = ctx.aspect_display(a.name, lang)
    if ctx.is_comparison and a.product_key:
        return f"{name} ({ctx.product_name(a.product_key)})"
    return name


def _claim(text: str, keys: list[str], aspect: str | None = None, source_type: str | None = None,
           product_key: str | None = None) -> dict:
    out = {"text": text, "evidence_ids": [k for k in dict.fromkeys(keys) if k], "aspect": aspect}
    if product_key:
        out["product_key"] = product_key
    if source_type:
        out["source_type"] = source_type
    return out


def _source_type(keys: list[str]) -> str:
    t = any(k.startswith("T") for k in keys)
    c = any(k.startswith("C") for k in keys)
    return "combined" if t and c else ("reviewer" if t else ("community" if c else "product_info"))


def build_extractive(ctx: ReportContext, language: str, max_bullets: int = 5) -> dict:
    t = tmpl(language)
    S = t["S"]
    aspects = [a for a in ctx.aspects if a.name != "overall"]
    comm_ok = lambda a: a.community_sentiment != "insufficient"  # noqa: E731

    positives, negatives = [], []
    for a in aspects:
        ek = a.evidence_keys
        com = a.community
        n = com.get("opinionated", 0)
        if a.community_sentiment == "positive":
            text = t["pos_comm"].format(A=_label(a, ctx, language), pos=com.get("positive", 0), n=n)
            if a.reviewer_stance == "positive":
                text += t["rev_agree_pos"]
            elif a.reviewer_stance == "negative":
                text += t["rev_against_pos"]
            keys = ek.get("positive", [])[:3] + (ek.get("reviewer_positive", [])[:1] if a.reviewer_stance == "positive"
                                                 else [])
            positives.append((a.importance, _claim(text, keys, a.name, _source_type(keys), a.product_key)))
        elif a.community_sentiment == "negative":
            text = t["neg_comm"].format(A=_label(a, ctx, language), neg=com.get("negative", 0), n=n)
            if a.reviewer_stance == "negative":
                text += t["rev_agree_neg"]
            elif a.reviewer_stance == "positive":
                text += t["rev_against_neg"]
            keys = ek.get("negative", [])[:3] + (ek.get("reviewer_negative", [])[:1] if a.reviewer_stance == "negative"
                                                 else [])
            negatives.append((a.importance, _claim(text, keys, a.name, _source_type(keys), a.product_key)))
        elif not comm_ok(a) and a.reviewer_stance == "positive" and ek.get("reviewer_positive"):
            positives.append((a.importance * 0.7, _claim(t["rev_only_pos"].format(A=_label(a, ctx, language)),
                                                         ek["reviewer_positive"][:2], a.name, "reviewer",
                                                         a.product_key)))
        elif not comm_ok(a) and a.reviewer_stance == "negative" and ek.get("reviewer_negative"):
            negatives.append((a.importance * 0.7, _claim(t["rev_only_neg"].format(A=_label(a, ctx, language)),
                                                         ek["reviewer_negative"][:2], a.name, "reviewer",
                                                         a.product_key)))
        elif a.community_sentiment == "mixed":
            com_pos, com_neg = com.get("positive", 0), com.get("negative", 0)
            if com_pos >= 2:
                keys = ek.get("positive", [])[:2]
                positives.append((a.importance * 0.6, _claim(
                    t["pos_comm"].format(A=_label(a, ctx, language), pos=com_pos, n=n), keys, a.name, "community",
                    a.product_key)))
            if com_neg >= 2:
                keys = ek.get("negative", [])[:2]
                negatives.append((a.importance * 0.6, _claim(
                    t["neg_comm"].format(A=_label(a, ctx, language), neg=com_neg, n=n), keys, a.name, "community",
                    a.product_key)))
    positives = [c for _, c in sorted(positives, key=lambda x: x[0], reverse=True)][:max_bullets]
    negatives = [c for _, c in sorted(negatives, key=lambda x: x[0], reverse=True)][:max_bullets]

    # quick summary
    st = ctx.stats
    n_rel = st.get("relevant_comments", 0)
    has_t = bool(st.get("transcript_available"))
    src = (t["src_both"] if has_t and n_rel else t["src_comments"] if n_rel else t["src_reviewer"] if has_t
           else t["src_none"]).format(n=n_rel)
    product = " vs ".join(p.name for p in ctx.products) if ctx.is_comparison else ctx.product_name(None)
    quick = [_claim(t["intro"].format(sources=src, product=product),
                    (ctx.transcript_moment_keys[:1] + ctx.useful_comment_keys[:1]), None)]
    def names(claims: list[dict]) -> str:
        labels = []
        for c in claims:
            label = ctx.aspect_display(c["aspect"], language)
            if ctx.is_comparison and c.get("product_key"):
                label = f"{label} ({ctx.product_name(c['product_key'])})"
            labels.append(label)
        return _join(list(dict.fromkeys(labels)), t)

    if positives:
        quick.append(_claim(t["strengths"].format(items=names(positives[:3])),
                            [k for c in positives[:3] for k in c["evidence_ids"][:1]]))
    if negatives:
        quick.append(_claim(t["concerns"].format(items=names(negatives[:3])),
                            [k for c in negatives[:3] for k in c["evidence_ids"][:1]]))
    if ctx.conflicts:
        conflict_names = list(dict.fromkeys(
            ctx.aspect_display(c.aspect, language) + (f" ({ctx.product_name(c.product_key)})"
                                                      if ctx.is_comparison and c.product_key else "")
            for c in ctx.conflicts[:3]))
        keys = [k for c in ctx.conflicts[:3] for k in (c.side_a.get("evidence_keys", [])[:1] +
                                                       c.side_b.get("evidence_keys", [])[:1])]
        quick.append(_claim(t["conflict"].format(items=_join(conflict_names, t)), keys))
    limited = [a for a in aspects[:8] if a.confidence_label == "limited" and (a.community.get("opinionated", 0) or
                                                                                a.reviewer.get("mentions", 0))]
    if limited and len(quick) < 5:
        keys = [k for a in limited[:3] for k in (a.evidence_keys.get("reviewer", [])[:1] +
                                                 a.evidence_keys.get("positive", [])[:1] +
                                                 a.evidence_keys.get("negative", [])[:1])][:3]
        if keys:
            quick.append(_claim(t["limited"].format(items=_join([_label(a, ctx, language) for a in limited[:3]], t)),
                                keys))

    # reviewer perspective
    reviewer = []
    if not has_t:
        reviewer.append(_claim(t["reviewer_none"], [], None))
    else:
        groups = {"positive": [], "negative": [], "mixed": []}
        for a in aspects:
            if a.reviewer_stance in groups and a.evidence_keys.get("reviewer"):
                groups[a.reviewer_stance].append(a)
        for stance, key in (("positive", "reviewer_pos"), ("negative", "reviewer_neg"), ("mixed", "reviewer_mixed")):
            items = groups[stance][:max_bullets]
            if items:
                keys = [k for a in items for k in (a.evidence_keys.get(f"reviewer_{stance}") or
                                                   a.evidence_keys.get("reviewer", []))[:1]]
                reviewer.append(_claim(t[key].format(items=_join([_label(a, ctx, language) for a in items], t)), keys))
        if not reviewer:
            reviewer.append(_claim(t["reviewer_quiet"], ctx.transcript_moment_keys[:1], None))

    # community perspective
    community = []
    if not n_rel:
        community.append(_claim(t["comm_none"], [], None))
    else:
        for label, key, ek_key in (("positive", "comm_pos", "positive"), ("negative", "comm_neg", "negative"),
                                   ("mixed", "comm_split", "negative")):
            items = [a for a in aspects if a.community_sentiment == label][:max_bullets]
            if items:
                keys = [k for a in items for k in a.evidence_keys.get(ek_key, [])[:1]]
                if label == "mixed":
                    keys += [k for a in items for k in a.evidence_keys.get("positive", [])[:1]]
                community.append(_claim(t[key].format(items=_join([_label(a, ctx, language) for a in items], t)),
                                        keys))
        k_exp = st.get("claimed_experience_comments", 0)
        if k_exp:
            exp_keys = [k for k in ctx.useful_comment_keys if ctx.evidence.get(k) and
                        ctx.evidence[k].flags.get("claimed_experience")][:3]
            if exp_keys:
                community.append(_claim(t["comm_exp"].format(k=k_exp), exp_keys))

    # common experiences (clusters)
    common = []
    for c in ctx.clusters:
        if c.independent_count < 2 or c.sentiment not in ("positive", "negative", "mixed") or not c.representative_key:
            continue
        rep = ctx.evidence.get(c.representative_key)
        if rep is None:
            continue
        text = (c.representative_text or rep.text).replace("\n", " ").strip()  # the aspect clause
        text = text[:160] + ("…" if len(text) > 160 else "")
        claim = _claim(t["cluster"].format(n=c.independent_count, A=ctx.aspect_display(c.aspect, language),
                                           S=S.get(c.sentiment, c.sentiment), text=text),
                       [c.representative_key] + [k for k in c.member_keys if k != c.representative_key][:3],
                       c.aspect, product_key=c.product_key)
        claim.update({"cluster_key": c.key, "independent_count": c.independent_count, "sentiment": c.sentiment})
        common.append(claim)
        if len(common) >= max_bullets:
            break

    # conflicts
    conflicts = []
    for c in ctx.conflicts[:max_bullets]:
        A = ctx.aspect_display(c.aspect, language)
        if ctx.is_comparison and c.product_key:
            A = f"{A} ({ctx.product_name(c.product_key)})"
        keys = c.side_a.get("evidence_keys", [])[:3] + c.side_b.get("evidence_keys", [])[:4]
        if c.conflict_type == "reviewer_vs_community":
            text = t["rvc"].format(A=A, rv=S.get(c.side_a.get("sentiment"), c.side_a.get("sentiment")),
                                   n=c.side_b.get("count", 0), cv=S.get(c.side_b.get("sentiment"),
                                                                        c.side_b.get("sentiment")))
        elif c.conflict_type == "community_split":
            text = t["split"].format(A=A, pos=c.side_a.get("count", 0), neg=c.side_b.get("count", 0))
        else:
            text = t["claim_vs"].format(A=A, n=c.side_b.get("count", 0))
        conflicts.append(_claim(text, keys, c.aspect))

    # per-aspect notes
    notes = []
    for a in aspects[:15]:
        cs = S.get(a.community_sentiment, t["insufficient"]) if comm_ok(a) else t["insufficient"]
        rs = S.get(a.reviewer_stance or "", t["not_discussed"]) if a.reviewer_stance else t["not_discussed"]
        ek = a.evidence_keys
        keys = ek.get("reviewer", [])[:1] + ek.get("positive", [])[:1] + ek.get("negative", [])[:1]
        notes.append(_claim(t["note"].format(A=_label(a, ctx, language), cs=cs, rs=rs), keys, a.name))

    return {
        "quick_summary": quick[:5],
        "key_positives": positives,
        "key_negatives": negatives,
        "reviewer_perspective": reviewer,
        "community_perspective": community,
        "common_experiences": common,
        "conflicts": conflicts,
        "aspect_notes": notes,
    }
