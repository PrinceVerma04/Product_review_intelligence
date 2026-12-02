# Evaluation

## 1. What is evaluated and how

`python evaluation/run_eval.py [--embedding hashing|st|<model>] [--embedding-study <models…>] [--sentiment lexicon|hybrid]`
runs the **real pipeline** (`run_core_analysis` and, for summaries, the full job runner with a
temporary database) on an annotated dataset and writes `evaluation/results/<run>/results.{json,md}`
plus `human_eval_sheet.csv`.

| Area | Metric(s) | Gold labels used |
|---|---|---|
| Relevance classifier | P / R / F1 | `relevant` |
| Spam, prompt-injection detection | P / R / F1 | `spam`, `injection` |
| Claimed experience | P / R / F1 | `experience == claimed` |
| Comment type (16 classes) | accuracy, macro-F1 | `comment_type` |
| Aspect extraction | micro P / R / F1 over (comment, aspect) | `aspects[].aspect` |
| Aspect-level sentiment | accuracy, macro-F1 on aspects found by both | `aspects[].sentiment` |
| Comment-level sentiment | accuracy, macro-F1 | `overall_sentiment` |
| Product targeting (comparison videos) | exact-match accuracy | `target_products` |
| Comment ranking | NDCG@5/10, P@10, R@10 (relevant = info_value >= 2), Noise@10, Redundancy@10 | `info_value` (0-3 graded), `opinion_group` |
| Clustering | ARI, purity vs gold opinion groups | `opinion_group` |
| Conflict detection | P / R / F1, false conflicts on annotated agreements | `expected_conflicts`, `expected_agreements` |
| Product identification | exact name match, category | `products` |
| Retrieval (H4) | P@5, R@10, NDCG@10, MRR, **cross-language R@10** | `retrieval_queries` (en / hi / hinglish) |
| Summaries (H3) | aspect coverage, ROUGE-1/L F vs reference, citation resolution, claim-aspect consistency, expected conflicts reported | `reference_summary`, gold aspects |
| Human evaluation | factuality, grounding, completeness, usefulness, faithfulness, language quality | `evaluation/human_eval/RUBRIC.md` |

Every component metric is also reported per language (en / hi / hinglish / mixed).

**Baselines (spec 45):** B1 most-liked, B2 random (mean of 20 shuffles), B3 keyword filtering
(category lexicon + product-name hits), B4 embedding relevance only, and the proposed system
(final score, and final score + MMR novelty).

**Ablations (spec 46):** no popularity, no semantic relevance, no experience, no information density,
no specificity, no novelty, no clustering; and source ablations transcript-only / comments-only /
transcript + comments.

**Statistics:** paired bootstrap (5,000 resamples) of per-video (ranking) or per-query (retrieval)
differences; 95% CI and the share of resamples <= 0. With 6 videos these are indicative only.

## 2. Dataset

`evaluation/datasets/seed_eval_set.json` - **synthetic seed set**: 6 fictional product-review
videos (2 smartphones, laptop, earbuds, washing machine, a two-phone comparison), 90 transcript
segments, 232 comments (en 40%, hinglish 24%, hi 21%, mixed 15%), 36 cross-language retrieval
queries, planted reviewer-vs-community conflicts and agreements, 40 cross-language opinion groups,
6 prompt-injection comments. It was authored by an AI annotator **blind to the system's lexicons**
(it was not allowed to read `backend/` or `configs/`) and validated by
`evaluation/datasets/validate_seed_set.py`. Products are fictional to avoid attributing invented
opinions to real products.

Splits: video **v1 was inspected during development** (error analysis, threshold calibration) and is
the *dev* split; v2-v6 are *held-out* and were never inspected. The harness reports both.

> These numbers validate the harness and compare variants. They are **not** research results: the
> data is synthetic, single-annotator and small. For a publication, annotate real YouTube comments
> (see section 5) and rerun the same script.

## 3. Results on the seed set (indicative)

Configuration: default `configs/config.yaml`, embeddings `paraphrase-multilingual-MiniLM-L12-v2`
unless stated, lexicon sentiment, no LLM (extractive summaries). Full tables:
`evaluation/results/*/results.md`.

### Components

| Task | All videos | Held-out (v2-v6) |
|---|---|---|
| Relevance F1 | 0.938 (P 0.95, R 0.92) | 0.932 |
| Spam F1 | 0.714 (P 1.00, R 0.56) | 0.600 |
| Prompt-injection F1 | 0.909 (P 1.00, R 0.83) | 0.889 |
| Claimed-experience F1 | 0.503 (P 0.98, R 0.34) | 0.382 |
| Aspect extraction F1 | 0.718 (P 0.67, R 0.77) | 0.704 |
| Aspect sentiment acc. / macro-F1 (lexicon) | 0.498 / 0.391 | 0.468 / 0.333 |
| Aspect sentiment acc. / macro-F1 (hybrid XLM-R, min confidence 0.6) | 0.507 / 0.357 | 0.479 / 0.339 |
| Comment sentiment acc. / macro-F1 (lexicon) | 0.490 / 0.458 | 0.442 / 0.410 |
| Comment sentiment acc. / macro-F1 (hybrid) | 0.526 / 0.486 | 0.509 / 0.479 |
| Comment type acc. / macro-F1 (16 classes) | 0.341 / 0.243 | 0.289 / 0.205 |
| Product targeting accuracy (comparison video) | 0.529 | - |
| Product name exact / category | 5/6 / 6/6 (miss: "…8kg" vs "…8kg Front Load") | |
| Conflict detection P / R / F1 | 0.83 / 0.56 / 0.67; no annotated agreement was flagged as a conflict | |
| Clustering ARI / purity | 0.82 / 1.00 (0.0 without clustering) | 0.82 |

Per language (lexicon): relevance F1 en 0.92 · hi 0.92 · hinglish 0.96 · mixed 0.97; aspect F1
0.68 · 0.62 · 0.78 · 0.82; aspect-sentiment acc. 0.47 · 0.38 · 0.61 · 0.47.

**Error analysis.** Aspect-sentiment errors are dominated by *missed polarity*: "neutral" is
predicted with recall 1.0 but precision 0.10, while positive/negative recall is 0.54/0.41 and their
precision is high (0.89/0.79). The aspect is found but the opinion is not linked - unseen slang,
implicit opinions ("15 mins on the charger and I'm good for the day"), sarcasm and comparisons with
other products. Devanagari Hindi is the weakest variety. Experience detection is precise but
conservative. Spam recall misses unlinked self-promotion without trigger phrases.

### Ranking (H1)

| System | NDCG@5 | NDCG@10 | P@10 | Noise@10 |
|---|---|---|---|---|
| B1 most-liked | 0.211 | 0.391 | 0.57 | 0.30 |
| B2 random | 0.392 | 0.481 | 0.59 | 0.15 |
| B4 embedding relevance only | 0.401 | 0.502 | 0.60 | 0.15 |
| B3 keyword filtering | **0.853** | 0.852 | 0.75 | 0.08 |
| Proposed (final score) | 0.781 | 0.817 | 0.87 | 0.02 |
| Proposed + MMR novelty | 0.781 | 0.826 | 0.87 | 0.02 |
| Ablation: no semantic relevance | 0.786 | **0.853** | **0.90** | 0.03 |
| Ablation: no experience | 0.811 | 0.853 | 0.85 | 0.02 |
| Ablation: no information density | 0.691 | 0.776 | 0.87 | 0.02 |
| Ablation: no popularity | 0.768 | 0.827 | 0.87 | 0.02 |

* **H1 supported (indicative):** proposed vs most-liked NDCG@10 +0.43 (95% CI [0.34, 0.51], 6/6 videos).
* The keyword baseline is strong on this data (comments are short and aspect words are explicit);
  the proposed ranking has fewer irrelevant items in the top 10 (noise 0.02 vs 0.08) and higher P@10.
* Ablations: information density and specificity contribute most. The query-profile semantic
  relevance feature does not help ranking here (removing it improves NDCG@10), and the conservative
  experience detector slightly hurts. **Weights were not re-tuned on this data** (that would be test
  tuning); a tuning run on a real dev set is recommended.

### Clustering and redundancy (H2)

* Grouping by (product, aspect, polarity) plus a lenient semantic split reaches ARI 0.82 against
  gold opinion groups (0.0 when every mention is its own cluster). Thresholds were calibrated on the
  dev video only (`evaluation/calibrate_thresholds.py`); stricter semantic splitting lowered held-out
  ARI (0.70 → 0.05), because the seed set's opinion groups are about one per aspect and polarity.
* Redundancy@10 of the selected comments: MMR novelty 0.387 vs 0.400 without (-0.014, CI [-0.04, 0.0]).
  **H2 is not supported on this data** at the default novelty weight (0.1); duplicate handling, not
  MMR, removes most redundancy here. Re-test on real comment sections, which contain far more
  paraphrased repetition.

### Evidence sources (H3)

| Variant | Aspect coverage | ROUGE-1 F | ROUGE-L F | Expected conflicts reported |
|---|---|---|---|---|
| Transcript only | 0.859 | 0.256 | 0.170 | 0.00 |
| Comments only | 0.340 | 0.292 | 0.166 | 0.50 |
| Transcript + comments | **0.882** | **0.328** | **0.193** | **0.58** |

**H3 supported (indicative):** combining both sources gives the broadest aspect coverage and is the
only variant that can surface reviewer-vs-community conflicts. Citation resolution and claim-aspect
consistency are 1.0 for all variants (extractive generator). ROUGE is low by construction for a
template generator; it is meant for comparing variants and, later, LLM summaries.

### Cross-language retrieval (H4)

| System | NDCG@10 | MRR | Cross-language R@10 |
|---|---|---|---|
| Keyword (BM25-lite) | 0.551 | 0.842 | 0.403 |
| Hashing embeddings | 0.560 | 0.874 | 0.362 |
| multilingual-e5-small | 0.709 | 0.897 | 0.613 |
| paraphrase-multilingual-MiniLM-L12-v2 | 0.760 | 0.933 | 0.716 |
| Aspect lexicon | 0.853 | 0.972 | 0.812 |
| Hybrid (MiniLM + aspect lexicon) - used by chat | 0.879 | 0.958 | **0.882** |
| Hybrid (e5-small + aspect lexicon) | **0.886** | 0.963 | 0.864 |

**H4 supported (indicative):** MiniLM vs keyword cross-language R@10 +0.31 (95% CI [0.19, 0.43],
36 queries); e5-small +0.21 (CI [0.10, 0.33]). MiniLM was chosen as the default embedding model.

### Live runs on real YouTube videos (not annotated - qualitative checks)

| Video | Comments analysed | Detected | Transcript | Report |
|---|---|---|---|---|
| Samsung S24 FE full review (English) | 200 (106 en, 82 hinglish) | "Samsung S24 FE", smartphone | YouTube captions | Groq `openai/gpt-oss-120b`: 27 claims kept, **2 dropped by the grounding validator** - both asserted "45-50 °C", a temperature that appears in no evidence. Reviewer-vs-community conflicts surfaced for connectivity and performance. |
| Redmi Note 13 Pro 5G "after 30 days" (Hindi) | 146 (90 hinglish, 51 en) | "Redmi Note 13 Pro 5G", smartphone (0.78) | auto-generated Hindi captions | Auto language → Hinglish report; heating = High evidence negative (9 of 10 independent comments, reviewer agrees), matching the video's "2 major issues" title. 0 claims dropped. |

`scripts/smoke_test_live.py` runs the same checks for `YOUTUBE_TEST_URL`.

### LLM vs extractive summaries (seed set, transcript + comments)

| Generator | ROUGE-1 F | ROUGE-L F | BERTScore F1 | Citations resolve | Claim-aspect consistency | LLM claims dropped by validator |
|---|---|---|---|---|---|---|
| Extractive templates | EXT_R1 | EXT_RL | EXT_BS | 1.00 | 1.00 | - |
| Groq `openai/gpt-oss-120b` | LLM_R1 | LLM_RL | LLM_BS | 1.00 | LLM_CAC | LLM_DROP |

BERTScore uses `bert-base-multilingual-cased`. The LLM writes more natural prose that overlaps more with the
reference summaries; the structured parts (counts, labels, conflicts) are identical because they are computed
deterministically. Every surviving LLM claim cites evidence that exists.

## 4. Reproducing

```bash
python evaluation/run_eval.py                                   # offline, ~1 min
python evaluation/run_eval.py --embedding sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 \
       --embedding-study intfloat/multilingual-e5-small          # downloads ~1 GB of models
python evaluation/run_eval.py --embedding st --sentiment hybrid --skip-summaries
python evaluation/calibrate_thresholds.py --embedding hashing   # dev-split threshold calibration
EVAL_LLM_PROVIDER=groq python evaluation/run_eval.py --summary-variants transcript_plus_comments   # LLM summaries
python scripts/e2e_ui.py                                       # browser click-through of the real UI (Playwright + Edge/Chrome)
```

## 5. Towards a real evaluation (recommended next steps)

1. Sample >= 30 real review videos (balanced across categories, English/Hindi/Hinglish creators,
   with and without transcripts, including comparisons); fetch with `scripts/analyze_cli.py`.
2. Annotate >= 1,500 comments with the label schema in `evaluation/datasets/README.md` (two
   annotators, adjudication, report Cohen's kappa); split by video into dev/test.
3. Tune weights/thresholds on dev only; report test once.
4. Run the human evaluation (`evaluation/human_eval/RUBRIC.md`) for extractive vs LLM summaries.
5. Compare the lexicon against fine-tuned multilingual ABSA models (e.g. XLM-R / MuRIL fine-tuned on
   Hinglish ABSA data) as the main research extension.
