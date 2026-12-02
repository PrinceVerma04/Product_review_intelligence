# Evaluation results

- Run: 2026-10-03T07:48:44.581684+00:00 (89.7 s)
- Embeddings: `hashing:v1:512:3-5`; sentiment: `lexicon`; LLM: `none`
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
| aspect_sentiment | accuracy / macro-F1 (n) | 0.4976 / 0.3906 (209) |
| overall_sentiment | accuracy / macro-F1 (n) | 0.4898 / 0.4575 (196) |
| comment_type | accuracy / macro-F1 (n) | 0.3405 / 0.2427 (232) |
| product_targeting | accuracy / macro-F1 (n) | 0.5294 / 0.6301 (34) |

Held-out videos only (v2-v6; v1 was inspected during development):

| Task | Value |
|---|---|
| relevance F1 | 0.9321 |
| spam F1 | 0.6 |
| injection F1 | 0.8889 |
| experience F1 | 0.3824 |
| aspect_extraction F1 | 0.7042 |
| aspect_sentiment accuracy / macro-F1 | 0.4675 / 0.333 |
| overall_sentiment accuracy / macro-F1 | 0.4424 / 0.4098 |
| comment_type accuracy / macro-F1 | 0.2887 / 0.2054 |

## Multilingual breakdown

| Language | Relevance F1 | Aspect F1 | Aspect-sentiment acc | Overall sentiment macro-F1 |
|---|---|---|---|---|
| en | 0.9178 | 0.6776 | 0.4699 | 0.5419 |
| hi | 0.9189 | 0.6237 | 0.3793 | 0.3096 |
| hinglish | 0.96 | 0.7815 | 0.6102 | 0.5293 |
| mixed | 0.9697 | 0.8172 | 0.4737 | 0.2742 |

## Comment ranking: baselines vs proposed vs ablations

| System | NDCG@5 | NDCG@10 | P@10 | R@10 | Noise@10 | Redundancy@10 |
|---|---|---|---|---|---|---|
| proposed[no_experience] | 0.8375 | 0.8793 | 0.9167 | 0.4148 | 0.0167 | 0.4186 |
| proposed_mmr[no_experience] | 0.8375 | 0.8793 | 0.9167 | 0.4148 | 0.0167 | 0.4186 |
| proposed[no_semantic_relevance] | 0.7859 | 0.8534 | 0.9 | 0.4093 | 0.0333 | 0.4104 |
| B3_keyword | 0.8532 | 0.8515 | 0.75 | 0.3406 | 0.0833 | 0.3663 |
| proposed_mmr[no_semantic_relevance] | 0.7708 | 0.8496 | 0.9 | 0.4093 | 0.0333 | 0.4104 |
| proposed[full] | 0.7681 | 0.8382 | 0.9 | 0.406 | 0.0167 | 0.4127 |
| proposed[no_clustering] | 0.7681 | 0.8382 | 0.9 | 0.406 | 0.0167 | 0.4127 |
| proposed[no_novelty] | 0.7681 | 0.8382 | 0.9 | 0.406 | 0.0167 | 0.4127 |
| proposed_mmr[no_novelty] | 0.7681 | 0.8382 | 0.9 | 0.406 | 0.0167 | 0.4127 |
| proposed[no_popularity] | 0.7801 | 0.838 | 0.9 | 0.406 | 0.0167 | 0.4127 |
| proposed_mmr[full] | 0.7637 | 0.8348 | 0.9 | 0.406 | 0.0167 | 0.4127 |
| proposed_mmr[no_clustering] | 0.7637 | 0.8348 | 0.9 | 0.406 | 0.0167 | 0.4127 |
| proposed_mmr[no_popularity] | 0.7801 | 0.8323 | 0.8833 | 0.3993 | 0.0167 | 0.3889 |
| proposed_mmr[no_specificity] | 0.7591 | 0.8314 | 0.9 | 0.406 | 0.0167 | 0.4008 |
| proposed[no_specificity] | 0.7591 | 0.8277 | 0.8833 | 0.3984 | 0.0167 | 0.3919 |
| proposed[no_information_density] | 0.7188 | 0.8085 | 0.9167 | 0.4148 | 0.0167 | 0.3909 |
| proposed_mmr[no_information_density] | 0.7188 | 0.8067 | 0.9167 | 0.4148 | 0.0167 | 0.3909 |
| B4_embedding_only | 0.5475 | 0.6417 | 0.7833 | 0.3516 | 0.0833 | 0.33 |
| B2_random | 0.3922 | 0.4811 | 0.5875 | 0.2646 | 0.1508 | 0.2805 |
| B1_most_liked | 0.2111 | 0.3908 | 0.5667 | 0.2561 | 0.3 | 0.4246 |

## Retrieval (cross-language queries)

| System | P@5 | R@10 | NDCG@10 | MRR | Cross-language R@10 | NDCG@10 en / hi / hinglish |
|---|---|---|---|---|---|---|
| aspect_lexicon | 0.7611 | 0.847 | 0.8529 | 0.9722 | 0.8123 | 0.8672 / 0.8373 / 0.8517 |
| hybrid[hashing] | 0.7278 | 0.8445 | 0.8344 | 0.9398 | 0.8115 | 0.8761 / 0.7882 / 0.8316 |
| embedding[hashing] | 0.4278 | 0.5253 | 0.56 | 0.8736 | 0.3617 | 0.6363 / 0.4118 / 0.6133 |
| keyword_bm25lite | 0.4389 | 0.5376 | 0.5514 | 0.8415 | 0.4028 | 0.6064 / 0.3794 / 0.6494 |

## Clustering

- ARI vs gold opinion groups: **0.8223** (without semantic clustering: 0.0); purity 1.0

## Conflict detection (reviewer vs community)

- P / R / F1: 0.8333 / 0.5556 / 0.6667 (tp 5, fp 1, fn 4); false conflicts on annotated agreements: 0

## Product identification

- v1_phone_en: name OK (Zenvo X5 Pro vs Zenvo X5 Pro), category OK
- v2_phone_hinglish: name OK (Kairo Nova 12 vs Kairo Nova 12), category OK
- v3_laptop_mixed: name OK (Orbix AirBook 14 vs Orbix AirBook 14), category OK
- v4_earbuds_mixed: name OK (Auralis Buds Air 2 vs Auralis Buds Air 2), category OK
- v5_washer_hi: name MISS (Dhara SmartWash 8kg vs Dhara SmartWash 8kg Front Load), category OK
- v6_compare_phones: name OK (Veltra Edge 9, Nimbus Pulse 9 vs Veltra Edge 9, Nimbus Pulse 9), category OK

## Summaries by evidence source (H3)

| Variant | Aspect coverage | ROUGE-1 F | ROUGE-L F | Citations resolve | Claim-aspect consistency | Expected conflicts reported |
|---|---|---|---|---|---|---|
| transcript_only | 0.8594 | 0.2577 | 0.1685 | 1.0 | 1.0 | 0.0 |
| comments_only | 0.3402 | 0.2889 | 0.1635 | 1.0 | 1.0 | 0.5 |
| transcript_plus_comments | 0.8824 | 0.3342 | 0.1928 | 1.0 | 1.0 | 0.5833 |

## Hypotheses (paired bootstrap over videos / queries; small n - indicative only)

- **H1_proposed_vs_most_liked_ndcg@10**: `{"mean_diff": 0.4474, "ci95": [0.3551, 0.532], "p_le_0": 0.0, "n": 6}`
- **H1_relevance+popularity_vs_popularity_only_ndcg@10**: `{"mean_diff": 0.4474, "ci95": [0.3551, 0.532], "p_le_0": 0.0, "n": 6}`
- **H2_redundancy@10_mmr_full_minus_no_novelty**: `{"mean_diff": 0.0, "ci95": [0.0, 0.0], "p_le_0": 1.0, "n": 6}`
- **H4_note**: `"Run with --embedding st or --embedding-study <model> to test H4 with a multilingual model."`
- **H3_aspect_coverage**: `{"transcript_only": 0.8594, "comments_only": 0.3402, "transcript_plus_comments": 0.8824}`
