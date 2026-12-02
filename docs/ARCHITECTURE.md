# Architecture

## 1. Overview

```
            ┌──────────── Frontend (React + TypeScript, Vite) ─────────────┐
            │ URL form · progress · report · evidence drawer · chat         │
            └───────────────┬──────────────────────────────────────────────┘
                            │ REST (/api), polling
┌───────────────────────────▼──────────────────────────────────────────────┐
│ FastAPI app (app/main.py, app/api/routes.py)                              │
│  validation · rate limiting · caching decisions · error envelope · CSP    │
└───────┬───────────────────────────────┬──────────────────────────────────┘
        │ enqueue job (jobs table)       │ read results / chat
┌───────▼────────────────────────┐      │
│ Worker (app/workers/queue.py)   │      │
│  embedded thread (dev) or       │      │
│  separate process (docker)      │      │
└───────┬────────────────────────┘      │
        │ AnalysisRunner (app/pipelines/analysis.py)
        ▼
 Ingestion ──► Core analysis ──► Persistence ──► Summary ──► Vector index
 (YouTube API,   (pure, no I/O)    (SQLAlchemy)    (LLM or       (DB vectors /
  transcript     app/pipelines/                    extractive,    Qdrant)
  providers)     core.py                           validated)
```

Storage: PostgreSQL (docker) or SQLite (local); vectors in the `evidence.embedding` column
(default) or Qdrant; Redis (optional) for shared rate limiting.

## 2. Pipeline (spec section 3)

| Stage (progress key) | Module | What happens |
|---|---|---|
| `extract_video_info` | `services/youtube/client.py`, `services/ingestion.py` | URL → video id (YouTube hosts only); `videos.list` metadata, description; cached by video id |
| `fetch_transcript` | `services/transcript/*` | `TranscriptChain`: YouTube captions → external file/upload → local ASR. "Transcript unavailable" is reported, never fatal |
| `fetch_comments` | `services/youtube/client.py` | `commentThreads.list` pagination + reply pages (`comments.list`), quota accounting, retries, rate limiting, `commentsDisabled` handled |
| `detect_language` | `ml/language.py` | per text: en / hi / hinglish / mixed / other (script + romanised-Hindi lexicon + langdetect) |
| `identify_product` | `ml/product.py`, `ml/aspects.py` | product name/brand/model candidates scored across title, description, tags, transcript, comments; "A vs B" comparisons; category vote; optional LLM refinement verified against the source text; low confidence → user confirmation |
| `find_relevant_comments` | `ml/spam.py`, `ml/experience.py`, `ml/comment_types.py`, `ml/ranking.py`, `ml/clustering.py` | spam / injection flags → claimed experience → aspect sentiment → comment type → embeddings + semantic relevance → popularity → duplicates → final score → MMR selection |
| `extract_aspects` | `ml/aspects.py`, `ml/sentiment.py` | category ontology + evidence-mined aspects; clause-level aspect sentiment for comments and transcript chunks; description facts |
| `cluster_opinions` | `ml/clustering.py` | mentions grouped by (product, aspect, polarity), then split semantically (centroid-threshold) |
| `detect_conflicts` | `ml/aggregation.py` | independent counts, reviewer stance, agreement, evidence labels, reviewer-vs-community / community-split / claim-vs-experience conflicts; evidence units (T/D/C keys) |
| `generate_summary` | `summarization/*` | prompt with trusted/untrusted separation → LLM JSON → grounding validation → per-section extractive fallback → report assembly |

The comment-selection funnel for large sections (spec 43) is bounded by configuration:
`max_comments` (fetch) → spam/relevance filter → `relevant_comments_cap` → clustering →
`representative_comments` (evidence pool) → `top_k_evidence` (LLM context) → `top_k_comments` (UI).

## 3. Key design decisions

| Decision | Choice | Why |
|---|---|---|
| Job queue | DB-backed `jobs` table, atomic conditional `UPDATE` claim | Long jobs, few per minute, must survive restarts and expose progress; no extra broker. Works on SQLite and PostgreSQL; multiple workers are safe. |
| Redis | Optional, rate limiting only | Shared limits across API replicas; everything else works without it. |
| Vector store | DB column + numpy (default), Qdrant optional | Evidence per video is small (hundreds-thousands); exact search is fast and zero-ops. Qdrant adapter (REST) for scale, with payload filters. |
| Core purity | `run_core_analysis` has no DB/network I/O | Same code path for worker, tests and the evaluation harness (ablations = config overrides). |
| Raw vs processed | `comments`/`transcript_segments` never modified by analysis; `comment_analyses`, `aspects`, ... keyed by `analysis_id` | "Never destroy the original data"; re-analysis with new settings keeps history. |
| Summary structure | Structured parts deterministic; LLM writes prose only | Counts, labels, evidence ids and timestamps cannot be hallucinated. |
| LLM fallback | Extractive generator per section | No LLM key → still a complete, cited report; LLM failure or ungrounded section → extractive text for that section. |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2` default | Won the retrieval study vs `multilingual-e5-small` on the seed set (see EVALUATION.md); small enough for CPU. Hashing fallback when models are unavailable. |
| Sentiment | Clause-level lexicon (default) + optional XLM-R hybrid | Lexicon handles Hinglish negation/code-mixing and is explainable; transformer adds coverage for vocabulary the lexicon misses. |
| Frontend | Vite + React + TS instead of Next.js | Static build that FastAPI (or nginx) serves; no Node server needed in production; strict CSP friendly. |
| Author privacy | Channel ids salted+hashed, names never stored | Repeated-author detection without keeping identifiers; UI never shows commenter identity. |

## 4. Caching (spec 35)

* Raw data (metadata, transcript, comments) is reused for `cache.raw_ttl_hours` per video id.
* Embeddings are cached in `embedding_cache` by (model id, sha256(text)).
* Analyses are cached by `config_hash` = hash(pipeline config, embedding model, sentiment backend,
  product hint). `POST /api/analyze` returns the cached analysis immediately (HTTP 200) when the
  summary in the requested language exists; otherwise only a summary job runs.
* `refresh=true` ("Refresh analysis" in the UI) bypasses all of the above.
* Quota exhaustion falls back to stale cached raw data with a warning.

## 5. Data model

`videos` 1─* `transcript_segments`, `videos` 1─* `comments` (raw);
`videos` 1─* `analyses` 1─* {`products`, `comment_analyses`, `comment_clusters`, `aspects`,
`aspect_mentions`, `evidence`, `conflicts`, `summaries` (one per language), `chat_messages`};
`jobs` (queue + progress); `embedding_cache`. Migrations: `backend/alembic/versions/`.

## 6. Multi-product videos (spec 50-51)

"A vs B" titles yield products A and B. Comments and transcript chunks are assigned to a product
only when they mention one of its aliases (replies inherit the parent's target; a transcript chunk
inherits the product discussed in the previous two chunks and is flagged `product_inferred`).
Unassigned comments are excluded from per-product aspect profiles and counted as a limitation.
The report contains a comparison table (aspect × product).

## 7. Observability (spec 56-57)

Every stage logs a structured JSON event (`stage`, `video_id`, `job_id`, counts, `duration_ms`),
with secrets redacted. Per-analysis metrics (stage timings, counters, cache hits/misses, YouTube
quota units, LLM latency and token usage, errors) are stored on `analyses.metrics` and exposed at
`GET /api/videos/{id}/metrics` (admin token in production).
