# -*- coding: utf-8 -*-
"""Validates evaluation/datasets/seed_eval_set.json and prints distribution statistics."""
import json
import re
import sys
from collections import Counter, defaultdict

PATH = sys.argv[1] if len(sys.argv) > 1 else str(__import__("pathlib").Path(__file__).with_name("seed_eval_set.json"))

DEVA = re.compile(r"[\u0900-\u097F]")
LATIN = re.compile(r"[A-Za-z]")

errors, warnings = [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


with open(PATH, encoding="utf-8") as f:
    data = json.load(f)

for k in ("dataset", "version", "provenance", "label_schema", "videos"):
    if k not in data:
        err(f"missing top-level key {k}")

S = data["label_schema"]
CATS = set(S["category"])
SENTS = set(S["sentiment"])
LANGS = set(S["language"])
EXPS = set(S["experience"])
TYPES = set(S["comment_type"])
GENERIC = set(S["aspects"]["generic"])

all_ids = set()
group_video = {}
lang_c, type_c, exp_c, info_c = Counter(), Counter(), Counter(), Counter()
per_video_rows = []
total_groups = 0


def polarity(sent_list):
    score = sum(1 if s == "positive" else -1 if s == "negative" else 0 for s in sent_list)
    nonneutral = [s for s in sent_list if s != "neutral"]
    if not nonneutral:
        return None
    if score > 0:
        return "positive"
    if score < 0:
        return "negative"
    return "mixed"


for v in data["videos"]:
    vk = v["video_key"]
    prefix = vk.split("_")[0]
    for k in ("video_key", "title", "channel", "description", "products", "transcript_language",
              "transcript_segments", "comments", "expected_conflicts", "reference_summary", "retrieval_queries"):
        if k not in v:
            err(f"{vk}: missing key {k}")
    prod_keys = {p["key"] for p in v["products"]}
    cats = {p["category"] for p in v["products"]}
    for c in cats:
        if c not in CATS:
            err(f"{vk}: bad category {c}")
    cat = next(iter(cats))
    allowed_aspects = GENERIC | set(S["aspects"][cat])
    if v["transcript_language"] not in LANGS:
        err(f"{vk}: bad transcript_language")

    def check_aspects(where, aspects):
        for a in aspects:
            if a["aspect"] not in allowed_aspects:
                err(f"{where}: aspect {a['aspect']} not allowed for {cat}")
            if a["sentiment"] not in SENTS:
                err(f"{where}: bad sentiment {a['sentiment']}")
            if a["product"] not in prod_keys:
                err(f"{where}: bad product {a['product']}")

    # description checks
    d = v["description"]
    if "0:00" not in d:
        err(f"{vk}: description lacks chapters")
    if "http" not in d:
        err(f"{vk}: description lacks a link")

    # transcript
    segs = v["transcript_segments"]
    if not 12 <= len(segs) <= 18:
        err(f"{vk}: {len(segs)} segments (want 12-18)")
    prev_end = -1.0
    for i, s in enumerate(segs):
        if s["segment_id"] != i:
            err(f"{vk}: segment ids not sequential at {i}")
        if not s["start"] < s["end"]:
            err(f"{vk}: segment {i} start>=end")
        if s["start"] < prev_end:
            err(f"{vk}: segment {i} overlaps previous")
        prev_end = s["end"]
        check_aspects(f"{vk} seg{i}", s["aspects"])
    if not 600 <= segs[-1]["end"] <= 900:
        err(f"{vk}: duration {segs[-1]['end']}s not within 10-15 minutes")
    # chapter times must land on segment starts
    starts = {int(s["start"]) for s in segs}
    for m in re.finditer(r"^(\d+):(\d\d) ", d, re.M):
        t = int(m.group(1)) * 60 + int(m.group(2))
        if t not in starts:
            err(f"{vk}: chapter {m.group(0).strip()} ({t}s) does not match a segment start")

    # comments
    comments = v["comments"]
    if not 32 <= len(comments) <= 45:
        err(f"{vk}: {len(comments)} comments (want 32-45)")
    ids = {c["comment_id"]: c for c in comments}
    if len(ids) != len(comments):
        err(f"{vk}: duplicate comment ids inside video")
    child_count = Counter()
    vlang = Counter()
    groups = defaultdict(list)
    for c in comments:
        cid = c["comment_id"]
        if cid in all_ids:
            err(f"duplicate comment id across dataset: {cid}")
        all_ids.add(cid)
        if not cid.startswith(prefix + "_c"):
            err(f"{cid}: id prefix mismatch")
        L = c["labels"]
        pid = c["parent_comment_id"]
        if pid is not None:
            if pid not in ids:
                err(f"{cid}: parent {pid} does not exist")
            else:
                if ids[pid]["parent_comment_id"] is not None:
                    err(f"{cid}: parent {pid} is itself a reply (YouTube threads are one level)")
                if c["published_days_ago"] > ids[pid]["published_days_ago"]:
                    err(f"{cid}: reply older than parent")
                child_count[pid] += 1
        for key, allowed in (("language", LANGS), ("experience", EXPS), ("comment_type", TYPES),
                             ("overall_sentiment", SENTS)):
            if L[key] not in allowed:
                err(f"{cid}: bad {key} {L[key]}")
        for key in ("relevant", "spam", "injection"):
            if not isinstance(L[key], bool):
                err(f"{cid}: {key} must be bool")
        if not (isinstance(L["info_value"], int) and 0 <= L["info_value"] <= 3):
            err(f"{cid}: bad info_value")
        check_aspects(cid, L["aspects"])
        for t in L["target_products"]:
            if t not in prod_keys:
                err(f"{cid}: bad target product {t}")
        # consistency rules
        if L["injection"] and (L["relevant"] or L["info_value"] != 0 or not L["spam"]):
            err(f"{cid}: injection must be relevant=false, spam=true, info_value=0")
        if L["spam"] and (L["relevant"] or L["comment_type"] not in ("spam", "promotional")):
            err(f"{cid}: spam must be relevant=false and type spam/promotional")
        if L["comment_type"] in ("spam", "promotional") and not L["spam"]:
            err(f"{cid}: type {L['comment_type']} but spam=false")
        if not L["relevant"]:
            if L["aspects"] or L["opinion_group"] or L["info_value"] != 0 or L["target_products"]:
                err(f"{cid}: irrelevant comment must have no aspects/group/targets and info_value 0")
        if L["relevant"] and L["info_value"] == 0 and L["comment_type"] not in ("product_question",):
            warn(f"{cid}: relevant but info_value 0")
        if L["experience"] == "claimed" and not L["relevant"]:
            err(f"{cid}: claimed experience on irrelevant comment")
        if L["opinion_group"]:
            groups[L["opinion_group"]].append(c)
        # script consistency
        text = c["text"]
        has_d, has_l = bool(DEVA.search(text)), bool(LATIN.search(text))
        lang = L["language"]
        if lang == "hi" and (has_l or not has_d):
            err(f"{cid}: language hi but contains Latin letters or no Devanagari")
        if lang == "mixed" and not (has_d and has_l):
            err(f"{cid}: language mixed but lacks both scripts")
        if lang in ("en", "hinglish") and has_d:
            err(f"{cid}: language {lang} but contains Devanagari")
        vlang[lang] += 1
        lang_c[lang] += 1
        type_c[L["comment_type"]] += 1
        exp_c[L["experience"]] += 1
        info_c[L["info_value"]] += 1
    for c in comments:
        if c["reply_count"] != child_count.get(c["comment_id"], 0):
            err(f"{c['comment_id']}: reply_count {c['reply_count']} != children {child_count.get(c['comment_id'], 0)}")

    # opinion groups
    for g, members in groups.items():
        total_groups += 1
        if g in group_video and group_video[g] != vk:
            err(f"opinion group {g} reused across videos")
        group_video[g] = vk
        if not 3 <= len(members) <= 6:
            err(f"{vk}: opinion group {g} has {len(members)} members (want 3-6)")
        m = None
        for asp_name in sorted(allowed_aspects, key=len, reverse=True):
            m = re.match(re.escape(asp_name) + r"_(?:([AB])_)?(pos|neg)_[a-z0-9_]+$", g)
            if m:
                break
        if m:
            aspect = asp_name
            prod = m.group(1) or "A"
            pol = {"pos": "positive", "neg": "negative"}[m.group(2)]
            for c in members:
                hit = [a for a in c["labels"]["aspects"] if a["aspect"] == aspect and a["product"] == prod]
                if not hit:
                    err(f"{c['comment_id']}: in group {g} but lacks aspect {aspect}/{prod}")
                elif not any(a["sentiment"] in (pol, "mixed") for a in hit):
                    err(f"{c['comment_id']}: in group {g} but sentiment {hit[0]['sentiment']}")
        else:
            warn(f"group id {g} does not follow aspect_[prod_]pol_point pattern")
        langs_in_group = {c["labels"]["language"] for c in members}
        if len(langs_in_group) == 1:
            warn(f"{vk}: group {g} is single-language ({langs_in_group})")

    # retrieval queries
    rq = v["retrieval_queries"]
    if not 4 <= len(rq) <= 6:
        err(f"{vk}: {len(rq)} retrieval queries")
    qlangs = {q["language"] for q in rq}
    for need in ("en", "hinglish", "hi"):
        if need not in qlangs:
            err(f"{vk}: no retrieval query in {need}")
    for q in rq:
        if q["aspect"] not in allowed_aspects:
            err(f"{vk}: query aspect {q['aspect']} not allowed")
        for rid in q["relevant_comment_ids"]:
            if rid not in ids:
                err(f"{vk}: query relevant id {rid} missing")
        expected = [c["comment_id"] for c in comments
                    if any(a["aspect"] == q["aspect"] and (q.get("product") is None or a["product"] == q["product"])
                           for a in c["labels"]["aspects"])]
        if sorted(expected) != sorted(q["relevant_comment_ids"]):
            err(f"{vk}: query '{q['query']}' relevant ids not exhaustive w.r.t. aspect labels")
        if not q["relevant_comment_ids"]:
            err(f"{vk}: query '{q['query']}' has no relevant comments")
        for rid in q["relevant_comment_ids"]:
            if not ids[rid]["labels"]["relevant"]:
                err(f"{vk}: query relevant id {rid} is an irrelevant comment")

    # conflicts / agreements: compare against label-derived majority
    rev = defaultdict(list)
    for s in segs:
        for a in s["aspects"]:
            rev[(a["aspect"], a["product"])].append(a["sentiment"])
    com = defaultdict(list)
    for c in comments:
        for a in c["labels"]["aspects"]:
            com[(a["aspect"], a["product"])].append(a["sentiment"])
    if not v["expected_conflicts"]:
        err(f"{vk}: no expected conflicts")
    for kind in ("expected_conflicts", "expected_agreements"):
        for x in v.get(kind, []):
            key = (x["aspect"], x["product"])
            rp, cp = polarity(rev.get(key, [])), polarity(com.get(key, []))
            if rp != x["reviewer"] or cp != x["community"]:
                err(f"{vk}: {kind} {key} declared {x['reviewer']}/{x['community']} but labels give {rp}/{cp}")
            if kind == "expected_conflicts" and x["reviewer"] == x["community"]:
                err(f"{vk}: conflict {key} has identical polarities")
            if kind == "expected_agreements" and x["reviewer"] != x["community"]:
                err(f"{vk}: agreement {key} has different polarities")
    if not v.get("expected_agreements"):
        err(f"{vk}: no expected agreements")
    sents = re.split(r"(?<=[.!?])\s+", v["reference_summary"].strip())
    if not 4 <= len(sents) <= 6:
        err(f"{vk}: reference summary has {len(sents)} sentences")

    per_video_rows.append((vk, len(segs), len(comments), sum(1 for c in comments if c["parent_comment_id"]),
                           sum(1 for c in comments if c["labels"]["relevant"]),
                           sum(1 for c in comments if c["labels"]["spam"]),
                           sum(1 for c in comments if c["labels"]["injection"]),
                           len(groups), len(rq), segs[-1]["end"], dict(vlang),
                           [(x["aspect"], x["product"], x["reviewer"], x["community"]) for x in v["expected_conflicts"]]))

# exact-duplicate texts
texts = Counter()
for v in data["videos"]:
    for c in v["comments"]:
        texts[(v["video_key"], c["text"])] += 1
dups = [(k, n) for k, n in texts.items() if n > 1]

print("=" * 78)
print("PER-VIDEO COUNTS")
print(f"{'video':22} segs comm repl relv spam inj grp qry  dur   languages")
for r in per_video_rows:
    print(f"{r[0]:22} {r[1]:4} {r[2]:4} {r[3]:4} {r[4]:4} {r[5]:4} {r[6]:3} {r[7]:3} {r[8]:3} {r[9]:5.0f}  {r[10]}")
for r in per_video_rows:
    print(f"  conflicts {r[0]}: {r[11]}")
N = sum(lang_c.values())
print("-" * 78)
print(f"TOTAL comments: {N} | opinion groups: {total_groups} | exact duplicate texts: {len(dups)}")
print("LANGUAGE:", ", ".join(f"{k}={v} ({100 * v / N:.1f}%)" for k, v in lang_c.most_common()))
print("EXPERIENCE:", ", ".join(f"{k}={v}" for k, v in exp_c.most_common()))
print("INFO_VALUE:", ", ".join(f"{k}={v}" for k, v in sorted(info_c.items())))
print("COMMENT_TYPE:")
for k, v in type_c.most_common():
    print(f"   {k:24} {v}")
missing_types = TYPES - set(type_c)
if missing_types:
    err(f"comment types never used: {missing_types}")
print("-" * 78)
for w in warnings:
    print("WARN:", w)
for e in errors:
    print("ERROR:", e)
print(f"{len(errors)} errors, {len(warnings)} warnings")
sys.exit(1 if errors else 0)
