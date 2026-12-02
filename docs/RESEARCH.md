# Research report - Evidence-grounded, multilingual summarisation of YouTube product reviews

*Working draft for an M.Tech / research project. Results are on a synthetic seed set and are
indicative; section 9 describes the evaluation needed before claims can be made.*

## 1. Problem

Product-review videos are long (10-20 min) and their comment sections contain thousands of comments
mixing praise for the creator, jokes, spam and - sparsely - first-hand experience with the product.
In India these comments are written in English, Hindi, romanised Hindi (Hinglish) and code-mixed
Devanagari/Latin text. A viewer who wants to know "is the battery actually good, and do owners
agree with the reviewer?" must watch the video and scroll through comments.

Goal: given a video URL, produce a concise summary that (a) separates what the **reviewer** says
from what the **community** reports, (b) works across these language varieties, (c) cites the
evidence behind every claim, and (d) surfaces disagreement instead of hiding it.

## 2. Motivation

* Video reviews are increasingly the primary product research channel; comments are the only place
  where post-purchase experience accumulates next to the review.
* Popularity-sorted comments are dominated by non-informative content (in the seed set, the top-10
  most-liked comments contain 30% irrelevant items vs 2% for the proposed ranking).
* LLM summaries of comments are fluent but unverifiable; a decision-support tool needs traceable,
  checkable claims and an explicit statement of what the data cannot show.

## 3. Research gap

| Line of work | Typical setup | Gap addressed here |
|---|---|---|
| Review summarisation / opinion summarisation | Product reviews from e-commerce sites, English, single source | Combines *two* sources with different epistemic status (creator vs community) and keeps them apart |
| Aspect-based sentiment analysis (ABSA) | Monolingual benchmarks (SemEval laptops/restaurants) | Code-mixed Hinglish/Hindi/English with clause-level linking, negation in Hindi word order |
| YouTube comment analysis | Document-level sentiment, toxicity, topic models | Usefulness ranking for *product information*, claimed-experience signals, duplicate-aware counting |
| Retrieval-augmented generation | Clean document collections | Untrusted, adversarial user content (prompt injection) with citation-validated generation |

## 4. Existing approaches (baselines)

* Sorting comments by likes (YouTube default "Top comments") - B1.
* Random sampling - B2.
* Keyword filtering with a product-aspect lexicon - B3.
* Dense retrieval / embedding similarity only - B4.
* Generic document-level sentiment with a multilingual transformer (XLM-R Twitter sentiment) - used
  inside the hybrid sentiment variant.
* "Summarise these comments" with an LLM - replaced here by structured analysis + grounded prose.

## 5. Proposed architecture

```
URL → ingestion (metadata, description, transcript chain, comments+replies)
    → per-text language ID (en/hi/hinglish/mixed)
    → product & category identification (multi-source, confidence, user confirmation)
    → comment signals: spam / prompt-injection, claimed experience, clause-level aspect sentiment,
      comment type, specificity, information density, normalised popularity, semantic relevance
    → duplicate detection (exact + embedding) → usefulness score → MMR selection
    → opinion clustering per (product, aspect, polarity)
    → aggregation: independent counts, reviewer stance, agreement, evidence labels, conflicts
    → evidence units (T/D/C ids) → LLM or extractive prose → grounding validation → report + RAG chat
```

Design principles: *structure first, prose second* (counts, labels, ids and timestamps are computed
deterministically; the LLM only writes text and every claim must cite existing evidence);
*independence* (duplicates and repeated authors count once); *no winners* (conflicts are reported
with both sides); *untrusted content is data* (injection detection, delimiters, output validation).

## 6. Dataset

Seed set of 6 synthetic videos / 232 comments / 90 transcript segments / 36 retrieval queries,
authored blind to the system and validated automatically (`evaluation/datasets/`). Labels:
relevance, spam, injection, claimed experience, 16 comment types, aspects with sentiment, info value
(0-3), opinion groups, product targets, expected conflicts/agreements, reference summaries. Dev split:
v1; held-out: v2-v6. Limitations: synthetic, single annotator, fictional products, small.

## 7. Methodology and models

* Language ID: script statistics + weighted romanised-Hindi lexicon (ambiguous words down-weighted) +
  langdetect for other Latin-script languages.
* Aspect extraction: category ontology (10 categories) with multilingual synonyms and implicit
  phrases, plus evidence-mined aspect discovery (noun-like tokens co-occurring with opinion words in
  >= 3 texts; cross-category ontology reuse; optional embedding merge).
* Aspect sentiment: clause segmentation on contrastive connectors (but/lekin/magar/लेकिन), asymmetric
  opinion-to-aspect linking, coordination spreading, pre- and post-negation, intensifiers, "problem"
  aspects with quantity modulation, aspect-conditional polarity, "but"-rule weighting, contrast
  continuation, missing-feature rule, question dampening; optional XLM-R blend.
* Ranking: weighted interpretable features (weights in config), MMR novelty.
* Embeddings: paraphrase-multilingual-MiniLM-L12-v2 (selected), multilingual-e5-small compared,
  hashing fallback.
* Generation: provider-agnostic LLM layer (OpenAI, Anthropic, Groq, Ollama) with JSON schema output,
  grounding validator, per-section extractive fallback; extractive generator in en/hi/hinglish.

## 8. Results (seed set, indicative) - see `docs/EVALUATION.md`

| Hypothesis | Test | Outcome on the seed set |
|---|---|---|
| **H1** relevance + popularity beats popularity-only ranking | NDCG@10 proposed vs most-liked, paired bootstrap over videos | Supported: +0.43 [0.34, 0.51]. Keyword filtering is a strong baseline (0.85 vs 0.82). |
| **H2** clustering reduces redundancy and improves summaries | Redundancy@10 with vs without MMR novelty; clustering ARI | Not supported for MMR at the default weight (-0.01, CI includes 0); grouping by (aspect, polarity) matches gold opinion groups well (ARI 0.82) while stricter semantic splitting hurts. |
| **H3** transcript + comments covers more than either source | Aspect coverage of the report | Supported: 0.88 vs 0.86 (transcript) vs 0.34 (comments); only the combination reveals reviewer-vs-community conflicts. |
| **H4** multilingual embeddings beat keywords for cross-language retrieval | Cross-language R@10 over 36 queries | Supported: +0.31 [0.19, 0.43] (MiniLM); hybrid embedding + aspect lexicon is best (0.88). |

Component highlights: relevance F1 0.94, injection F1 0.91, aspect extraction F1 0.72, conflict
detection P 0.83 / R 0.56, product identification 5/6 exact. Main weakness: aspect-level sentiment
(accuracy ≈ 0.50; missed polarity on detected aspects), which the XLM-R blend improves only slightly.

## 9. Ablation study

Removing information density (-0.04 NDCG@10) or specificity (-0.01) hurts; removing semantic
relevance or the current experience detector *helps* (+0.04 each) - the query-profile similarity is
a weak usefulness signal and experience detection is precision-oriented with low recall.
Transcript-only summaries miss community-reported problems; comments-only summaries miss most of
the aspects the reviewer covers.

## 10. Limitations

See `docs/LIMITATIONS.md`. Most important for research validity: synthetic single-annotator data,
6 videos (wide CIs), weights not tuned, extractive (template) summaries in the reported numbers, no
human evaluation yet.

## 11. Future work

1. Real annotated corpus (>= 30 videos, >= 1,500 comments, two annotators) and human evaluation.
2. Supervised multilingual ABSA for Hinglish (fine-tune XLM-R / MuRIL / IndicBERT on code-mixed
   aspect annotations); compare with the lexicon linker and with LLM-based extraction.
3. Learned usefulness ranking (pairwise learning-to-rank on info-value labels) replacing hand weights.
4. Temporal analysis (firmware updates change experiences; weight recent comments).
5. Transliteration-aware retrieval (Hinglish ↔ Devanagari) and Indic languages beyond Hindi.
6. Faithfulness metrics for generated summaries (NLI-based claim verification against cited
   evidence) and calibration of evidence labels against human judgements.
7. Coordinated-campaign detection across videos (authorship patterns, temporal bursts).

## 12. Potential publication directions

* A code-mixed (Hinglish) aspect-level opinion dataset from YouTube product reviews with reviewer vs
  community annotations and conflict labels.
* "Reviewer vs crowd": measuring and surfacing disagreement between creators and commenters
  (relation to sponsorship disclosures).
* Usefulness ranking of user-generated comments for product information retrieval (beyond likes).
* Citation-validated summarisation of untrusted, adversarial user content (prompt-injection-robust
  RAG) - an evaluation of defences on real injection attempts in comment sections.
