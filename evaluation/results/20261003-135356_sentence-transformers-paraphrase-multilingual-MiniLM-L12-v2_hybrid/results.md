# Evaluation results

- Run: 2026-10-03T08:31:42.458893+00:00 (409.9 s)
- Embeddings: `st:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`; sentiment: `hybrid`; LLM: `none`
- Dataset: seed_eval_set v0.1 - 6 videos, 232 comments
- Provenance: Synthetic seed set authored by an AI assistant blind to the system implementation. Not real YouTube data. Requires human validation before use in reported results.

> Synthetic seed data: use these numbers to validate the harness and compare variants, not as published results.

## Component metrics (all languages)

| Task | Metric | Value |
|---|---|---|
| relevance | P / R / F1 | 0.9526 / 0.9235 / 0.9378 |
| spam | P / R / F1 | 1.0 / 0.5556 / 0.7143 |
| injection | P / R / F1 | 1.0 / 0.8333 / 0.9091 |
| experience | P / R / F1 | 0.9778 / 0.3385 / 0.5029 |
| aspect extraction | P / R / F1 | 0.672 / 0.7712 / 0.7182 |
| aspect_sentiment | accuracy / macro-F1 (n) | 0.5072 / 0.3571 (209) |
| overall_sentiment | accuracy / macro-F1 (n) | 0.5255 / 0.4857 (196) |
| comment_type | accuracy / macro-F1 (n) | 0.3362 / 0.2391 (232) |
| product_targeting | accuracy / macro-F1 (n) | 0.5294 / 0.6301 (34) |

Held-out videos only (v2-v6; v1 was inspected during development):

| Task | Value |
|---|---|
| relevance F1 | 0.9321 |
| spam F1 | 0.6 |
| injection F1 | 0.8889 |
| experience F1 | 0.3824 |
| aspect_extraction F1 | 0.7042 |
| aspect_sentiment accuracy / macro-F1 | 0.4793 / 0.3391 |
| overall_sentiment accuracy / macro-F1 | 0.5091 / 0.4793 |
| comment_type accuracy / macro-F1 | 0.2887 / 0.205 |

## Multilingual breakdown

| Language | Relevance F1 | Aspect F1 | Aspect-sentiment acc | Overall sentiment macro-F1 |
|---|---|---|---|---|
| en | 0.9178 | 0.6776 | 0.4819 | 0.5316 |
| hi | 0.9189 | 0.6237 | 0.4828 | 0.517 |
| hinglish | 0.96 | 0.7815 | 0.5763 | 0.4972 |
| mixed | 0.9697 | 0.8172 | 0.4737 | 0.2968 |

## Comment ranking: baselines vs proposed vs ablations

| System | NDCG@5 | NDCG@10 | P@10 | R@10 | Noise@10 | Redundancy@10 |
|---|---|---|---|---|---|---|
| proposed_mmr[no_experience] | 0.8149 | 0.8558 | 0.85 | 0.3833 | 0.0167 | 0.4149 |
| B3_keyword | 0.8532 | 0.8515 | 0.75 | 0.3406 | 0.0833 | 0.3663 |
| proposed_mmr[no_semantic_relevance] | 0.7832 | 0.8512 | 0.9 | 0.4093 | 0.0333 | 0.3896 |
| proposed[no_semantic_relevance] | 0.7859 | 0.845 | 0.9 | 0.4093 | 0.0333 | 0.4034 |
| proposed[no_experience] | 0.8114 | 0.8434 | 0.85 | 0.3833 | 0.0167 | 0.4298 |
| proposed[no_popularity] | 0.7676 | 0.8264 | 0.8667 | 0.3917 | 0.0167 | 0.4038 |
| proposed_mmr[no_popularity] | 0.7824 | 0.8259 | 0.8667 | 0.3917 | 0.0167 | 0.3985 |
| proposed_mmr[full] | 0.7812 | 0.8253 | 0.8667 | 0.3917 | 0.0167 | 0.3776 |
| proposed_mmr[no_clustering] | 0.7812 | 0.8253 | 0.8667 | 0.3917 | 0.0167 | 0.3776 |
| proposed[full] | 0.7812 | 0.8165 | 0.8667 | 0.3917 | 0.0167 | 0.4163 |
| proposed[no_clustering] | 0.7812 | 0.8165 | 0.8667 | 0.3917 | 0.0167 | 0.4163 |
| proposed[no_novelty] | 0.7812 | 0.8165 | 0.8667 | 0.3917 | 0.0167 | 0.4163 |
| proposed_mmr[no_novelty] | 0.7812 | 0.8165 | 0.8667 | 0.3917 | 0.0167 | 0.4163 |
| proposed_mmr[no_specificity] | 0.736 | 0.8079 | 0.8833 | 0.3984 | 0.0167 | 0.4123 |
| proposed[no_specificity] | 0.7236 | 0.8032 | 0.8667 | 0.3917 | 0.0167 | 0.4004 |
| proposed[no_information_density] | 0.6912 | 0.7759 | 0.8667 | 0.3929 | 0.0167 | 0.4163 |
| proposed_mmr[no_information_density] | 0.6833 | 0.7677 | 0.85 | 0.3842 | 0.0167 | 0.4461 |
| B4_embedding_only | 0.4009 | 0.5015 | 0.6 | 0.2737 | 0.15 | 0.4049 |
| B2_random | 0.3922 | 0.4811 | 0.5875 | 0.2646 | 0.1508 | 0.2805 |
| B1_most_liked | 0.2111 | 0.3908 | 0.5667 | 0.2561 | 0.3 | 0.4246 |

## Retrieval (cross-language queries)

| System | P@5 | R@10 | NDCG@10 | MRR | Cross-language R@10 | NDCG@10 en / hi / hinglish |
|---|---|---|---|---|---|---|
| hybrid[sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2] | 0.7778 | 0.8937 | 0.8792 | 0.9583 | 0.8815 | 0.8929 / 0.8811 / 0.8625 |
| aspect_lexicon | 0.7611 | 0.847 | 0.8529 | 0.9722 | 0.8123 | 0.8672 / 0.8373 / 0.8517 |
| hybrid[hashing] | 0.7278 | 0.8445 | 0.8344 | 0.9398 | 0.8115 | 0.8761 / 0.7882 / 0.8316 |
| embedding[sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2] | 0.6222 | 0.7612 | 0.7601 | 0.9331 | 0.7159 | 0.8334 / 0.705 / 0.731 |
| embedding[hashing] | 0.4278 | 0.5253 | 0.56 | 0.8736 | 0.3617 | 0.6363 / 0.4118 / 0.6133 |
| keyword_bm25lite | 0.4389 | 0.5376 | 0.5503 | 0.8378 | 0.4028 | 0.6034 / 0.3794 / 0.6494 |

## Clustering

- ARI vs gold opinion groups: **0.8275** (without semantic clustering: 0.0); purity 1.0

## Conflict detection (reviewer vs community)

- P / R / F1: 0.6 / 0.3333 / 0.4286 (tp 3, fp 2, fn 6); false conflicts on annotated agreements: 1

## Product identification

- v1_phone_en: name OK (Zenvo X5 Pro vs Zenvo X5 Pro), category OK
- v2_phone_hinglish: name OK (Kairo Nova 12 vs Kairo Nova 12), category OK
- v3_laptop_mixed: name OK (Orbix AirBook 14 vs Orbix AirBook 14), category OK
- v4_earbuds_mixed: name OK (Auralis Buds Air 2 vs Auralis Buds Air 2), category OK
- v5_washer_hi: name MISS (Dhara SmartWash 8kg vs Dhara SmartWash 8kg Front Load), category OK
- v6_compare_phones: name OK (Veltra Edge 9, Nimbus Pulse 9 vs Veltra Edge 9, Nimbus Pulse 9), category OK

## Hypotheses (paired bootstrap over videos / queries; small n - indicative only)

- **H1_proposed_vs_most_liked_ndcg@10**: `{"mean_diff": 0.4257, "ci95": [0.3374, 0.513], "p_le_0": 0.0, "n": 6}`
- **H1_relevance+popularity_vs_popularity_only_ndcg@10**: `{"mean_diff": 0.4257, "ci95": [0.3374, 0.513], "p_le_0": 0.0, "n": 6}`
- **H2_redundancy@10_mmr_full_minus_no_novelty**: `{"mean_diff": -0.0387, "ci95": [-0.0803, 0.0], "p_le_0": 1.0, "n": 6}`
- **H4_embedding[sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2]_vs_keyword_cross_language_r@10**: `{"mean_diff": 0.3131, "ci95": [0.1908, 0.4348], "p_le_0": 0.0, "n": 36}`
