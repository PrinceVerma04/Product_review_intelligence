# Build checklist

`[x]` = implemented and covered by automated tests or the evaluation harness.

- [x] Phase 1 — Scaffolding: config (YAML + env + modes), structured logging with redaction, DB models, Alembic, FastAPI app, health check
- [x] Phase 2 — YouTube extraction: URL validation, video ID, metadata, quota/retry/rate limiting, error mapping
- [x] Phase 3 — Transcript + description: TranscriptProvider chain (captions / external file / local ASR), upload endpoint, description parsing
- [x] Phase 4 — Comment ingestion: pagination, replies, raw storage, caching by video_id, stale-cache fallback on quota errors
- [x] Phase 5 — Multilingual processing: per-text language ID (en / hi / hinglish / mixed / other), normalisation, clause splitting
- [x] Phase 6 — Relevance ranking: spam, injection, duplicates, relevance, info density, experience, specificity, popularity, novelty
- [x] Phase 7 — Clustering: opinion clusters per (product, aspect, polarity), thresholds calibrated on dev split
- [x] Phase 8 — Aspect extraction: category ontology + evidence-mined aspects, product identification + comparison videos
- [x] Phase 9 — Sentiment: clause-level aspect sentiment, negation (pre/post), mixed, missing features, optional XLM-R hybrid
- [x] Phase 10 — Evidence + retrieval: T/D/C evidence units, vector store (DB / Qdrant), hybrid retrieval
- [x] Phase 11 — Summarisation: prompt template, LLM providers, grounding validator, extractive fallback, conflicts
- [x] Phase 12 — Frontend: React + TypeScript UI, progress, evidence drawer, charts, i18n
- [x] Phase 13 — Conversational RAG: chat endpoint + UI
- [x] Phase 14 — Evaluation: seed dataset, metrics, baselines, ablations, multilingual breakdown, H1–H4, human-eval sheet
- [x] Phase 15 — Docker: compose (frontend, backend, worker, Postgres, Redis, Qdrant)
- [x] Phase 16 — Documentation

## Next

- [ ] Annotate real YouTube comments (≥ 30 videos) and re-run `evaluation/run_eval.py`; tune weights on a dev split
- [ ] Human evaluation of extractive vs LLM summaries (`evaluation/human_eval/RUBRIC.md`)
- [ ] Supervised Hinglish ABSA model to replace/augment the lexicon linker
