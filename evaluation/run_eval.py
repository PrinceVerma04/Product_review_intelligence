"""Evaluation harness: components, baselines, ablations, multilingual breakdown, hypotheses H1-H4.

    python evaluation/run_eval.py                         # hashing embeddings (offline, fast)
    python evaluation/run_eval.py --embedding st          # EMBEDDING_MODEL from settings
    python evaluation/run_eval.py --embedding-study       # compare several embedding models (H4)

Writes evaluation/results/<run>/results.json, results.md and human_eval_sheet.csv.

The bundled dataset is a *synthetic seed set* (see evaluation/datasets/README.md). Numbers produced
on it validate the harness and give development signal; they are not research results until the
same script is run on a human-annotated set of real YouTube comments.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))
_TMP = Path(tempfile.mkdtemp(prefix="pri_eval_"))
os.environ.update({"LLM_PROVIDER": os.getenv("EVAL_LLM_PROVIDER", "none"), "WORKER_MODE": "external",
                   "DATABASE_URL": f"sqlite:///{(_TMP / 'eval.db').as_posix()}", "DATA_DIR": str(_TMP),
                   "LOG_LEVEL": "WARNING", "LOG_JSON": "false", "YOUTUBE_API_KEY": ""})

import numpy as np  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.ml.aspects import build_aspect_set  # noqa: E402
from app.ml.embeddings import HashingEmbedder  # noqa: E402
from app.ml.text import tokenize  # noqa: E402
from app.pipelines.core import CommentInput, CoreResult, VideoInput, run_core_analysis  # noqa: E402
from app.services.transcript.base import SegmentData  # noqa: E402
from evaluation.metrics import (accuracy_macro_f1, adjusted_rand_index, binary_prf, bootstrap_diff, mean,  # noqa: E402
                                ndcg_at_k, precision_at_k, purity, recall_at_k, reciprocal_rank, rouge_l, rouge_n,
                                set_prf)

DATASET = ROOT / "evaluation" / "datasets" / "seed_eval_set.json"
REF_TIME = datetime(2026, 9, 1, tzinfo=timezone.utc)
LANGS = ("en", "hi", "hinglish", "mixed")

ABLATIONS = {
    "full": {},
    "no_popularity": {"ablation": {"use_popularity": False}},
    "no_semantic_relevance": {"ablation": {"use_semantic_relevance": False}},
    "no_experience": {"ablation": {"use_experience": False}},
    "no_information_density": {"ablation": {"use_information_density": False}},
    "no_specificity": {"ablation": {"use_specificity": False}},
    "no_novelty": {"ablation": {"use_novelty": False}},
    "no_clustering": {"ablation": {"use_clustering": False}},
}
SOURCE_VARIANTS = {
    "transcript_only": {"ablation": {"use_comments": False}},
    "comments_only": {"ablation": {"use_transcript": False}},
    "transcript_plus_comments": {},
}


# --------------------------------------------------------------------------------------------
# inputs
# --------------------------------------------------------------------------------------------


def inputs_for(video: dict, video_id: str):
    vid = VideoInput(video_id, video["title"], video.get("description", ""), [], video.get("channel"),
                     transcript_language=video.get("transcript_language"))
    segs = [SegmentData(s["start"], s["end"], s["text"]) for s in video.get("transcript_segments", [])]
    comments = [CommentInput(c["comment_id"], c["text"], int(c.get("like_count", 0)), int(c.get("reply_count", 0)),
                             REF_TIME - timedelta(days=c.get("published_days_ago", 10)), f"author-{c['comment_id']}",
                             c.get("parent_comment_id") is not None, c.get("parent_comment_id"))
                for c in video["comments"]]
    return vid, segs, comments


def make_embedder(spec: str):
    if spec == "hashing":
        return HashingEmbedder()
    from app.ml.embeddings import SentenceTransformerEmbedder

    model = get_settings().embedding_model if spec == "st" else spec
    return SentenceTransformerEmbedder(model, "auto", 64)


def product_key_map(video: dict, result: CoreResult) -> dict[str, str]:
    """Map detected product keys to dataset product keys by name (they normally coincide)."""
    gold = {p["key"]: tuple(tokenize(p["name"])) for p in video["products"]}
    mapping = {}
    for p in result.products.products:
        toks = tuple(tokenize(p.name))
        best = max(gold, key=lambda k: len(set(gold[k]) & set(toks)))
        mapping[p.key] = best
    return mapping


# --------------------------------------------------------------------------------------------
# component metrics
# --------------------------------------------------------------------------------------------


class Accumulator:
    def __init__(self) -> None:
        self.data: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))

    def add(self, task: str, lang: str, gold, pred) -> None:
        self.data[task]["all"].append((gold, pred))
        self.data[task][lang].append((gold, pred))

    def pairs(self, task: str, lang: str = "all"):
        items = self.data[task].get(lang, [])
        return [g for g, _ in items], [p for _, p in items]


def comment_level(video: dict, result: CoreResult, acc: Accumulator, spam_threshold: float) -> None:
    pmap = product_key_map(video, result)
    for gold_c, r in zip(video["comments"], result.comments):
        lab = gold_c["labels"]
        lang = lab["language"]
        acc.add("relevance", lang, bool(lab["relevant"]), r.is_relevant)
        acc.add("spam", lang, bool(lab["spam"]), r.spam.score >= spam_threshold)
        acc.add("injection", lang, bool(lab.get("injection")), r.spam.injection_suspected)
        acc.add("experience", lang, lab["experience"] == "claimed",
                r.experience.label in ("claimed_strong", "claimed"))
        acc.add("comment_type", lang, lab["comment_type"], r.ctype.primary)
        if lab["relevant"]:
            acc.add("overall_sentiment", lang, lab["overall_sentiment"], r.sentiment.overall_label)
        gold_aspects = {a["aspect"] for a in lab["aspects"] if a["aspect"] != "overall"}
        pred_aspects = {a for a, s in r.sentiment.aspects.items()}
        acc.add("aspects", lang, gold_aspects, pred_aspects)
        gold_sent = {a["aspect"]: a["sentiment"] for a in lab["aspects"] if a["aspect"] != "overall"}
        for aspect, gs in gold_sent.items():
            if aspect in r.sentiment.aspects:
                acc.add("aspect_sentiment", lang, gs, r.sentiment.aspects[aspect].label)
        if len(video["products"]) > 1 and lab["relevant"]:
            gold_targets = sorted(lab.get("target_products") or [])
            pred_targets = sorted(pmap.get(k, k) for k in r.product_keys)
            acc.add("product_targeting", lang, tuple(gold_targets), tuple(pred_targets))


def summarize_components(acc: Accumulator) -> dict:
    out: dict[str, dict] = {}
    for lang in ("all",) + LANGS:
        row: dict[str, object] = {}
        for task in ("relevance", "spam", "injection", "experience"):
            g, p = acc.pairs(task, lang)
            if g:
                row[task] = binary_prf(g, p)
        for task in ("comment_type", "overall_sentiment", "aspect_sentiment", "product_targeting"):
            g, p = acc.pairs(task, lang)
            if g:
                res = accuracy_macro_f1(g, p)
                res.pop("per_label", None) if lang != "all" else None
                row[task] = res
        g, p = acc.pairs("aspects", lang)
        if g:
            row["aspect_extraction"] = set_prf(g, p)
        out[lang] = row
    return out


# --------------------------------------------------------------------------------------------
# ranking
# --------------------------------------------------------------------------------------------


def keyword_scores(video: dict, result: CoreResult) -> list[float]:
    """Baseline 3: keyword filtering with the category lexicon + product name tokens."""
    aspect_set = build_aspect_set(result.category.category)
    product_tokens = {t for p in result.products.products for a in p.aliases for t in a}
    scores = []
    for c in video["comments"]:
        toks = tokenize(c["text"])
        hits = len(aspect_set.match(toks)) + sum(1 for t in toks if t in product_tokens)
        scores.append(hits + 1e-6 * c.get("like_count", 0))
    return scores


def ranking_metrics(order: list[int], gains: list[float], groups: list[str | None], irrelevant: list[bool]) -> dict:
    ranked_gains = [gains[i] for i in order]
    relevant = [g >= 2 for g in ranked_gains]
    top = order[:10]
    with_group = [groups[i] for i in top if groups[i]]
    return {
        "ndcg@5": round(ndcg_at_k(ranked_gains, gains, 5), 4),
        "ndcg@10": round(ndcg_at_k(ranked_gains, gains, 10), 4),
        "p@10": round(precision_at_k(relevant, 10), 4),
        "r@10": round(recall_at_k(relevant, sum(1 for g in gains if g >= 2), 10), 4),
        "noise@10": round(sum(1 for i in top if irrelevant[i]) / max(1, len(top)), 4),
        "redundancy@10": round(1 - len(set(with_group)) / len(with_group), 4) if with_group else 0.0,
    }


def rank_systems(video: dict, results: dict[str, CoreResult]) -> dict[str, dict]:
    full = results["full"]
    n = len(video["comments"])
    gains = [float(c["labels"]["info_value"]) for c in video["comments"]]
    groups = [c["labels"].get("opinion_group") for c in video["comments"]]
    irrelevant = [not c["labels"]["relevant"] for c in video["comments"]]
    likes = [c.get("like_count", 0) for c in video["comments"]]
    systems: dict[str, list[int]] = {
        "B1_most_liked": sorted(range(n), key=lambda i: (-likes[i], i)),
        "B3_keyword": sorted(range(n), key=lambda i: -keyword_scores(video, full)[i]),
        "B4_embedding_only": sorted(range(n), key=lambda i: -full.comments[i].features.extras.get("raw_similarity", 0)),
    }
    for name, res in results.items():
        by_score = sorted(range(n), key=lambda i: -res.comments[i].features.final_score)
        systems[f"proposed[{name}]"] = by_score
        picks = [p for p in res.useful_comment_refs]
        systems[f"proposed_mmr[{name}]"] = picks + [i for i in by_score if i not in set(picks)]
    out = {name: ranking_metrics(order, gains, groups, irrelevant) for name, order in systems.items()}
    rand = [ranking_metrics(random.Random(s).sample(range(n), n), gains, groups, irrelevant) for s in range(20)]
    out["B2_random"] = {k: mean(r[k] for r in rand) for k in rand[0]}
    return out


# --------------------------------------------------------------------------------------------
# clustering, conflicts, products
# --------------------------------------------------------------------------------------------


def clustering_metrics(video: dict, result: CoreResult) -> dict:
    gold, pred = [], []
    cluster_of = {}
    for c in result.clusters:
        for i in c.members:
            cluster_of[i] = c.key
    for i, m in enumerate(result.mentions):
        group = video["comments"][m.ref]["labels"].get("opinion_group")
        if group and group.startswith(m.aspect):
            gold.append(group)
            pred.append(cluster_of.get(i, f"none{i}"))
    if len(gold) < 2:
        return {"n": len(gold)}
    return {"n": len(gold), "ari": round(adjusted_rand_index(gold, pred), 4), "purity": round(purity(gold, pred), 4),
            "gold_groups": len(set(gold)), "pred_clusters": len(set(pred))}


def conflict_metrics(video: dict, result: CoreResult) -> dict:
    pmap = product_key_map(video, result)
    detected = {(pmap.get(c.product_key, c.product_key), c.aspect) for c in result.conflicts
                if c.conflict_type == "reviewer_vs_community"}
    expected = {(e.get("product", "A"), e["aspect"]) for e in video.get("expected_conflicts", [])}
    agreements = {(e.get("product", "A"), e["aspect"]) for e in video.get("expected_agreements", [])}
    return {"tp": len(detected & expected), "fp": len(detected - expected), "fn": len(expected - detected),
            "false_conflicts_on_agreements": len(detected & agreements), "detected": sorted(map(list, detected)),
            "expected": sorted(map(list, expected))}


def product_metrics(video: dict, result: CoreResult) -> dict:
    gold_names = sorted(" ".join(tokenize(p["name"])) for p in video["products"])
    pred_names = sorted(" ".join(tokenize(p.name)) for p in result.products.products)
    gold_cat = video["products"][0]["category"]
    return {"name_exact": gold_names == pred_names, "category": result.category.category == gold_cat,
            "pred": [p.name for p in result.products.products], "gold": [p["name"] for p in video["products"]],
            "confidence": [p.confidence for p in result.products.products]}


# --------------------------------------------------------------------------------------------
# retrieval (H4)
# --------------------------------------------------------------------------------------------


def retrieval_metrics(video: dict, result: CoreResult, embedders: dict) -> dict[str, list[dict]]:
    comments = video["comments"]
    ids = [c["comment_id"] for c in comments]
    lang_of = {c["comment_id"]: c["labels"]["language"] for c in comments}
    toks = [set(tokenize(c["text"])) for c in comments]
    df: dict[str, int] = defaultdict(int)
    for t in toks:
        for w in t:
            df[w] += 1
    aspect_set = build_aspect_set(result.category.category)
    comment_aspects = [set(r.sentiment.aspects) for r in result.comments]
    vecs = {name: emb.embed([c["text"] for c in comments]) for name, emb in embedders.items()}
    out: dict[str, list[dict]] = defaultdict(list)
    for q in video.get("retrieval_queries", []):
        gold = set(q["relevant_comment_ids"])
        if not gold:
            continue
        qt = set(tokenize(q["query"]))
        q_aspects = {m.aspect for m in aspect_set.match(tokenize(q["query"]))}
        scores: dict[str, list[float]] = {
            "keyword_bm25lite": [sum(np.log(1 + len(comments) / df[w]) for w in qt & t) for t in toks],
            "aspect_lexicon": [len(q_aspects & a) + 0.01 * len(qt & t) for a, t in zip(comment_aspects, toks)],
        }
        for name, emb in embedders.items():
            qv = emb.embed([q["query"]], kind="query")[0]
            sims = vecs[name] @ qv
            scores[f"embedding[{name}]"] = list(sims)
            scores[f"hybrid[{name}]"] = [0.6 * s + 0.4 * (1.0 if q_aspects & a else 0.0)
                                         for s, a in zip(sims, comment_aspects)]
        for system, sc in scores.items():
            order = sorted(range(len(ids)), key=lambda i: -sc[i])
            rel = [ids[i] in gold for i in order]
            other_lang_gold = {g for g in gold if lang_of[g] != q["language"]}
            top10 = {ids[i] for i in order[:10]}
            out[system].append({
                "query_language": q["language"], "p@5": precision_at_k(rel, 5), "r@10": recall_at_k(rel, len(gold), 10),
                "ndcg@10": ndcg_at_k([1.0 if r else 0.0 for r in rel], [1.0] * len(gold), 10), "mrr": reciprocal_rank(rel),
                "cross_language_r@10": (len(top10 & other_lang_gold) / len(other_lang_gold)) if other_lang_gold else None,
            })
    return out


# --------------------------------------------------------------------------------------------
# full pipeline summaries (coverage, ROUGE, grounding) - H3
# --------------------------------------------------------------------------------------------


def summary_metrics(data: dict, embedder, out_dir: Path, variants: list[str] | None = None) -> dict:
    from app.db.session import configure_engine, create_all, session_factory
    from app.pipelines.analysis import AnalysisRunner
    from app.services.samples import load_samples
    from app.workers.queue import Worker, enqueue

    settings = get_settings()
    configure_engine(settings.database_url)
    create_all()
    factory = session_factory()
    runner = AnalysisRunner(settings, factory, embedder=embedder)
    worker = Worker(settings, factory, runner=runner)
    load_samples.cache_clear()
    samples = load_samples(str(DATASET))
    results: dict = {"per_video": {}, "variants": defaultdict(dict)}
    sheet_rows = []
    from app.models import Summary
    from sqlalchemy import select

    for vid, video in samples.items():
        gold_aspects = {a["aspect"] for s in video["transcript_segments"] for a in s["aspects"]} | {
            a["aspect"] for c in video["comments"] for a in c["labels"]["aspects"]}
        gold_aspects.discard("overall")
        for variant, overrides in SOURCE_VARIANTS.items():
            if variants and variant not in variants:
                continue
            session = factory()
            job = enqueue(session, vid, "analyze", {"language": "en", "refresh": True,
                                                    "pipeline_overrides": overrides})
            session.close()
            while worker.run_once():
                pass
            session = factory()
            from app.models import Job

            j = session.get(Job, job.id)
            if j.status != "completed":
                results["variants"][variant][vid] = {"error": j.error_code}
                session.close()
                continue
            summary = session.scalar(select(Summary).where(Summary.analysis_id == j.analysis_id, Summary.language == "en"))
            report = summary.report
            covered = {row["aspect"] for row in report["aspects"]
                       if row["sentiment"] != "insufficient" or row["reviewer_stance"]}
            coverage = len(covered & gold_aspects) / len(gold_aspects) if gold_aspects else 0.0
            text = " ".join(c["text"] for sec in ("quick_summary", "reviewer_perspective", "community_perspective",
                                                  "conflicts") for c in report[sec])
            cited = [k for sec in ("quick_summary", "key_positives", "key_negatives", "reviewer_perspective",
                                   "community_perspective", "common_experiences", "conflicts")
                     for c in report[sec] for k in c["evidence_ids"]]
            consistent = [any(a["aspect"] == c["aspect"] for k in c["evidence_ids"]
                              for a in report["evidence"].get(k, {}).get("aspects", []))
                          for sec in ("key_positives", "key_negatives") for c in report[sec] if c.get("aspect")]
            expected_conf = {e["aspect"] for e in video.get("expected_conflicts", [])}
            row = {
                "aspect_coverage": round(coverage, 4),
                "rouge1_f": rouge_n(video["reference_summary"], text, 1)["f1"],
                "rougeL_f": rouge_l(video["reference_summary"], text)["f1"],
                "citations_resolve": round(sum(1 for k in cited if k in report["evidence"]) / max(1, len(cited)), 4),
                "claim_aspect_consistency": round(sum(consistent) / len(consistent), 4) if consistent else None,
                "expected_conflicts_in_report": (len(expected_conf & {c["aspect"] for c in report["conflicts"]})
                                                 / len(expected_conf)) if expected_conf else None,
                "method": report["generation"]["method"],
                "llm_dropped_claims": (report["generation"].get("validation") or {}).get("dropped_count"),
                "_candidate": text, "_reference": video["reference_summary"],
            }
            results["variants"][variant][vid] = row
            if variant == "transcript_plus_comments":
                for sec in ("quick_summary", "key_positives", "key_negatives", "reviewer_perspective",
                            "community_perspective", "conflicts"):
                    for c in report[sec]:
                        ev = " || ".join(f"[{k}] {report['evidence'][k]['text'][:200]}" for k in c["evidence_ids"]
                                         if k in report["evidence"])
                        sheet_rows.append({"video": vid, "section": sec, "claim": c["text"], "evidence": ev,
                                           "factuality_1to5": "", "grounding_1to5": "", "completeness_1to5": "",
                                           "usefulness_1to5": "", "faithfulness_1to5": "",
                                           "language_quality_1to5": "", "notes": ""})
            session.close()
    with (out_dir / "human_eval_sheet.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(sheet_rows[0].keys()) if sheet_rows else ["video"])
        writer.writeheader()
        writer.writerows(sheet_rows)
    add_bertscore(results["variants"])
    summary: dict = {}
    for variant, per_video in results["variants"].items():
        ok = [r for r in per_video.values() if "error" not in r]
        summary[variant] = {k: mean(r[k] for r in ok if r.get(k) is not None)
                            for k in ("aspect_coverage", "rouge1_f", "rougeL_f", "bertscore_f1", "citations_resolve",
                                      "claim_aspect_consistency", "expected_conflicts_in_report")}
        dropped = [r["llm_dropped_claims"] for r in ok if r.get("llm_dropped_claims") is not None]
        summary[variant]["llm_dropped_claims_total"] = sum(dropped) if dropped else None
    results["summary"] = summary
    results["variants"] = dict(results["variants"])
    return results


def add_bertscore(variants: dict, model_type: str = "bert-base-multilingual-cased") -> None:
    """BERTScore F1 of each summary against its reference (optional: needs `pip install bert-score`).
    Multilingual BERT so Hindi/Hinglish summaries are scored with the same model."""
    rows = [row for per_video in variants.values() for row in per_video.values() if "_candidate" in row]
    try:
        from bert_score import score
    except ImportError:
        for row in rows:
            row.pop("_candidate", None), row.pop("_reference", None)
        return
    if rows:
        _, _, f1 = score([r["_candidate"] for r in rows], [r["_reference"] for r in rows], model_type=model_type,
                         verbose=False, batch_size=8)
        for row, value in zip(rows, f1.tolist()):
            row["bertscore_f1"] = round(float(value), 4)
    for row in rows:
        row.pop("_candidate", None), row.pop("_reference", None)


# --------------------------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------------------------


def run(args) -> dict:
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    settings = get_settings()
    cfg = settings.pipeline
    embedder = make_embedder(args.embedding)
    study = {"hashing": HashingEmbedder()}
    if args.embedding != "hashing":
        study[args.embedding] = embedder
    for model in args.embedding_study or []:
        try:
            study[model] = make_embedder(model)
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] could not load {model}: {exc}")
    transformer = None
    if args.sentiment == "hybrid":
        from app.ml.sentiment import TransformerSentiment

        transformer = TransformerSentiment(settings.sentiment_model, "auto")
    started = time.time()
    acc = Accumulator()
    acc_heldout = Accumulator()  # v1 was inspected during development (dev split); v2-v6 are held out
    per_video: dict[str, dict] = {}
    rankings: dict[str, dict[str, dict]] = {}
    retrieval: dict[str, list[dict]] = defaultdict(list)
    for i, video in enumerate(data["videos"]):
        vid, segs, comments = inputs_for(video, f"evalVideo{i + 1:02d}")
        results: dict[str, CoreResult] = {}
        for name, overrides in ABLATIONS.items():
            vcfg = cfg.with_overrides(overrides) if overrides else cfg
            profile_provider = embedder.provider
            results[name] = run_core_analysis(vid, segs, comments, vcfg, embedder, sentiment_transformer=transformer)
            _ = profile_provider
        full = results["full"]
        comment_level(video, full, acc, cfg.relevance.spam_threshold)
        if i > 0:
            comment_level(video, full, acc_heldout, cfg.relevance.spam_threshold)
        rankings[video["video_key"]] = rank_systems(video, results)
        per_video[video["video_key"]] = {
            "product": product_metrics(video, full), "conflicts": conflict_metrics(video, full),
            "clustering": clustering_metrics(video, full),
            "clustering_without_semantic_clustering": clustering_metrics(video, results["no_clustering"]),
            "stats": {k: full.stats[k] for k in ("comments_fetched", "relevant_comments", "spam_filtered",
                                                  "duplicates", "injection_flagged", "clusters", "aspects")},
        }
        for system, rows in retrieval_metrics(video, full, study).items():
            retrieval[system].extend(rows)
        print(f"[{i + 1}/{len(data['videos'])}] {video['video_key']} done")

    systems = sorted({s for r in rankings.values() for s in r})
    ranking_summary = {s: {m: mean(rankings[v][s][m] for v in rankings) for m in
                           ("ndcg@5", "ndcg@10", "p@10", "r@10", "noise@10", "redundancy@10")} for s in systems}
    retrieval_summary: dict[str, dict] = {}
    for system, rows in retrieval.items():
        entry = {m: mean(r[m] for r in rows) for m in ("p@5", "r@10", "ndcg@10", "mrr")}
        cross = [r["cross_language_r@10"] for r in rows if r["cross_language_r@10"] is not None]
        entry["cross_language_r@10"] = mean(cross)
        entry["by_query_language"] = {lang: mean(r["ndcg@10"] for r in rows if r["query_language"] == lang)
                                      for lang in ("en", "hi", "hinglish")}
        retrieval_summary[system] = entry
    conflicts = {k: sum(v["conflicts"][k] for v in per_video.values()) for k in ("tp", "fp", "fn",
                                                                                   "false_conflicts_on_agreements")}
    from evaluation.metrics import prf

    conflicts.update(prf(conflicts["tp"], conflicts["fp"], conflicts["fn"]))
    clustering = {"ari": mean(v["clustering"].get("ari", 0) for v in per_video.values() if "ari" in v["clustering"]),
                  "purity": mean(v["clustering"].get("purity", 0) for v in per_video.values()
                                 if "purity" in v["clustering"]),
                  "ari_without_clustering": mean(v["clustering_without_semantic_clustering"].get("ari", 0)
                                                 for v in per_video.values()
                                                 if "ari" in v["clustering_without_semantic_clustering"])}

    vids = list(rankings)
    hyp = {
        "H1_proposed_vs_most_liked_ndcg@10": bootstrap_diff([rankings[v]["proposed[full]"]["ndcg@10"] for v in vids],
                                                            [rankings[v]["B1_most_liked"]["ndcg@10"] for v in vids]),
        "H1_relevance+popularity_vs_popularity_only_ndcg@10": bootstrap_diff(
            [rankings[v]["proposed[full]"]["ndcg@10"] for v in vids],
            [rankings[v]["B1_most_liked"]["ndcg@10"] for v in vids]),
        "H2_redundancy@10_mmr_full_minus_no_novelty": bootstrap_diff(
            [rankings[v]["proposed_mmr[full]"]["redundancy@10"] for v in vids],
            [rankings[v]["proposed_mmr[no_novelty]"]["redundancy@10"] for v in vids]),
    }
    emb_names = [s for s in retrieval if s.startswith("embedding[") and "hashing" not in s]
    for name in emb_names:
        a = [r["cross_language_r@10"] for r in retrieval[name] if r["cross_language_r@10"] is not None]
        b = [r["cross_language_r@10"] for r in retrieval["keyword_bm25lite"] if r["cross_language_r@10"] is not None]
        hyp[f"H4_{name}_vs_keyword_cross_language_r@10"] = bootstrap_diff(a, b)
    if not emb_names:
        hyp["H4_note"] = "Run with --embedding st or --embedding-study <model> to test H4 with a multilingual model."

    summaries = summary_metrics(data, embedder, args.out_dir, args.summary_variants) if not args.skip_summaries else {}
    if summaries:
        s = summaries["summary"]
        hyp["H3_aspect_coverage"] = {k: s[k]["aspect_coverage"] for k in s}

    return {
        "run": {"started": datetime.now(timezone.utc).isoformat(), "seconds": round(time.time() - started, 1),
                "embedding": embedder.model_id, "llm_provider": os.environ.get("LLM_PROVIDER"),
                "sentiment_backend": args.sentiment,
                "dataset": data.get("dataset"), "dataset_version": data.get("version"),
                "provenance": data.get("provenance"), "videos": len(data["videos"]),
                "comments": sum(len(v["comments"]) for v in data["videos"])},
        "components": summarize_components(acc),
        "components_heldout": summarize_components(acc_heldout),
        "ranking": ranking_summary,
        "ranking_per_video": rankings,
        "retrieval": retrieval_summary,
        "clustering": clustering,
        "conflicts": conflicts,
        "products": {k: v["product"] for k, v in per_video.items()},
        "per_video": per_video,
        "summaries": summaries,
        "hypotheses": hyp,
    }


def to_markdown(res: dict) -> str:
    L = ["# Evaluation results", "", f"- Run: {res['run']['started']} ({res['run']['seconds']} s)",
         f"- Embeddings: `{res['run']['embedding']}`; sentiment: `{res['run'].get('sentiment_backend')}`; "
         f"LLM: `{res['run']['llm_provider']}`",
         f"- Dataset: {res['run']['dataset']} v{res['run']['dataset_version']} - {res['run']['videos']} videos, "
         f"{res['run']['comments']} comments", f"- Provenance: {res['run']['provenance']}", "",
         "> Synthetic seed data: use these numbers to validate the harness and compare variants, not as "
         "published results.", ""]
    comp = res["components"]
    L += ["## Component metrics (all languages)", "", "| Task | Metric | Value |", "|---|---|---|"]
    for task in ("relevance", "spam", "injection", "experience"):
        if task in comp["all"]:
            m = comp["all"][task]
            L.append(f"| {task} | P / R / F1 | {m['precision']} / {m['recall']} / {m['f1']} |")
    if "aspect_extraction" in comp["all"]:
        m = comp["all"]["aspect_extraction"]
        L.append(f"| aspect extraction | P / R / F1 | {m['precision']} / {m['recall']} / {m['f1']} |")
    for task in ("aspect_sentiment", "overall_sentiment", "comment_type", "product_targeting"):
        if task in comp["all"]:
            m = comp["all"][task]
            L.append(f"| {task} | accuracy / macro-F1 (n) | {m['accuracy']} / {m['macro_f1']} ({m['n']}) |")
    held = res.get("components_heldout", {}).get("all", {})
    if held:
        L += ["", "Held-out videos only (v2-v6; v1 was inspected during development):", "",
              "| Task | Value |", "|---|---|"]
        for task in ("relevance", "spam", "injection", "experience", "aspect_extraction"):
            if task in held:
                L.append(f"| {task} F1 | {held[task]['f1']} |")
        for task in ("aspect_sentiment", "overall_sentiment", "comment_type"):
            if task in held:
                L.append(f"| {task} accuracy / macro-F1 | {held[task]['accuracy']} / {held[task]['macro_f1']} |")
    L += ["", "## Multilingual breakdown", "",
          "| Language | Relevance F1 | Aspect F1 | Aspect-sentiment acc | Overall sentiment macro-F1 |",
          "|---|---|---|---|---|"]
    for lang in LANGS:
        row = comp.get(lang, {})
        if not row:
            continue
        L.append(f"| {lang} | {row.get('relevance', {}).get('f1', '-')} | "
                 f"{row.get('aspect_extraction', {}).get('f1', '-')} | {row.get('aspect_sentiment', {}).get('accuracy', '-')} | "
                 f"{row.get('overall_sentiment', {}).get('macro_f1', '-')} |")
    L += ["", "## Comment ranking: baselines vs proposed vs ablations", "",
          "| System | NDCG@5 | NDCG@10 | P@10 | R@10 | Noise@10 | Redundancy@10 |", "|---|---|---|---|---|---|---|"]
    for s, m in sorted(res["ranking"].items(), key=lambda kv: -kv[1]["ndcg@10"]):
        L.append(f"| {s} | {m['ndcg@5']} | {m['ndcg@10']} | {m['p@10']} | {m['r@10']} | {m['noise@10']} | "
                 f"{m['redundancy@10']} |")
    L += ["", "## Retrieval (cross-language queries)", "",
          "| System | P@5 | R@10 | NDCG@10 | MRR | Cross-language R@10 | NDCG@10 en / hi / hinglish |",
          "|---|---|---|---|---|---|---|"]
    for s, m in sorted(res["retrieval"].items(), key=lambda kv: -kv[1]["ndcg@10"]):
        bl = m["by_query_language"]
        L.append(f"| {s} | {m['p@5']} | {m['r@10']} | {m['ndcg@10']} | {m['mrr']} | {m['cross_language_r@10']} | "
                 f"{bl['en']} / {bl['hi']} / {bl['hinglish']} |")
    c = res["clustering"]
    L += ["", "## Clustering", "", f"- ARI vs gold opinion groups: **{c['ari']}** (without semantic clustering: "
          f"{c['ari_without_clustering']}); purity {c['purity']}"]
    k = res["conflicts"]
    L += ["", "## Conflict detection (reviewer vs community)", "",
          f"- P / R / F1: {k['precision']} / {k['recall']} / {k['f1']} (tp {k['tp']}, fp {k['fp']}, fn {k['fn']}); "
          f"false conflicts on annotated agreements: {k['false_conflicts_on_agreements']}"]
    L += ["", "## Product identification", ""]
    for v, p in res["products"].items():
        L.append(f"- {v}: name {'OK' if p['name_exact'] else 'MISS'} ({', '.join(p['pred'])} vs {', '.join(p['gold'])}), "
                 f"category {'OK' if p['category'] else 'MISS'}")
    if res.get("summaries"):
        L += ["", "## Summaries by evidence source (H3)", "",
              "| Variant | Aspect coverage | ROUGE-1 F | ROUGE-L F | BERTScore F1 | Citations resolve | "
              "Claim-aspect consistency | Expected conflicts reported | LLM claims dropped |",
              "|---|---|---|---|---|---|---|---|---|"]
        for variant, m in res["summaries"]["summary"].items():
            L.append(f"| {variant} | {m['aspect_coverage']} | {m['rouge1_f']} | {m['rougeL_f']} | "
                     f"{m.get('bertscore_f1', '-')} | {m['citations_resolve']} | {m['claim_aspect_consistency']} | "
                     f"{m['expected_conflicts_in_report']} | {m.get('llm_dropped_claims_total', '-')} |")
    L += ["", "## Hypotheses (paired bootstrap over videos / queries; small n - indicative only)", ""]
    for name, h in res["hypotheses"].items():
        L.append(f"- **{name}**: `{json.dumps(h)}`")
    return "\n".join(L) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--embedding", default="hashing",
                        help="hashing | st (EMBEDDING_MODEL) | a sentence-transformers model name")
    parser.add_argument("--embedding-study", nargs="*", default=None,
                        help="extra embedding models to compare in the retrieval study")
    parser.add_argument("--skip-summaries", action="store_true", help="skip full-pipeline summary evaluation")
    parser.add_argument("--summary-variants", nargs="*", default=None, choices=list(SOURCE_VARIANTS),
                        help="only evaluate these source variants (useful with rate-limited LLM providers)")
    parser.add_argument("--sentiment", default="lexicon", choices=["lexicon", "hybrid"],
                        help="hybrid = lexicon + multilingual XLM-R transformer (SENTIMENT_MODEL)")
    parser.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = parser.parse_args()
    run_name = (datetime.now().strftime("%Y%m%d-%H%M%S") + f"_{args.embedding.replace('/', '-')}"
                + ("_hybrid" if args.sentiment == "hybrid" else ""))
    args.out_dir = Path(args.out) / run_name
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results = run(args)
    (args.out_dir / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False, default=str),
                                               encoding="utf-8")
    md = to_markdown(results)
    (args.out_dir / "results.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"Results written to {args.out_dir}")


if __name__ == "__main__":
    main()
