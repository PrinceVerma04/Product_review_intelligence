# YouTube Product Review Intelligence System

Paste a YouTube product-review URL and get **an evidence-grounded summary of the reviewer and
community feedback found in the video and its comments**. It works across English, Hindi, Hinglish
and code-mixed text, and every claim links to the transcript moment or comment that supports it.

It is not a sentiment demo and does not claim to tell "the truth" about a product. It keeps the
**reviewer** (transcript) and the **community** (comments) apart, shows where they **disagree**,
counts **independent** comments rather than copies, and states its limitations.

## What it does

* **Ingests** video metadata and the description (specs, chapters, affiliate links, sponsorship
  disclosures), the transcript, and comments with replies, using the official YouTube Data API.
  Ingestion handles pagination, quota, retries and caching. Transcripts come from YouTube captions,
  an uploaded file, or local ASR, and an unavailable transcript never crashes the run.
* **Understands multilingual text** per comment: en / hi / hinglish / mixed. It uses multilingual
  embeddings (`paraphrase-multilingual-MiniLM-L12-v2`) for relevance, duplicates, clustering and
  cross-language retrieval.
* **Identifies the product(s)**: name, brand, model and category, with a confidence score. It asks the
  user to confirm when unsure and supports "A vs B" comparison videos.
* **Ranks comments by usefulness**, not likes. Ranking combines relevance, information density,
  claimed experience, specificity, normalised popularity and novelty. Spam and prompt-injection
  attempts are filtered, and duplicates count once.
* **Extracts aspects dynamically**: a category ontology plus aspects mined from the evidence. It runs
  **aspect-level sentiment** per clause (positive / negative / neutral / mixed). This handles
  "camera mast hai but battery jaldi khatam", "heating nahi hota" and "no eSIM".
* **Clusters repeated opinions** and aggregates **reviewer vs community**, with evidence labels
  (High / Moderate / Limited). It detects **conflicting feedback** and never picks a winner.
* **Writes the report**, either with a configurable LLM (OpenAI, Anthropic, Groq or Ollama) or a
  deterministic extractive generator in English, Hindi or Hinglish. Claims without valid citations
  or with unsupported numbers are dropped.
* **Chat ("Ask about this video")** is a RAG layer that answers only from the indexed evidence and
  returns that evidence.
* **Web UI** (React + TypeScript): progress tracking, the report, an evidence drawer, timestamp
  links, charts, Hindi UI strings and chat.

## Quick start

```bash
cp .env.example .env                     # optional: add YOUTUBE_API_KEY (and an LLM key)
python -m venv .venv && .venv/Scripts/activate          # (source .venv/bin/activate on macOS/Linux)
pip install -r backend/requirements-dev.txt -r backend/requirements-ml.txt
cd backend && uvicorn app.main:app --port 8000          # API + worker; migrations run automatically
cd frontend && npm install && npm run dev               # UI at http://localhost:5173
```

No API key? The six built-in **sample videos** (`demoVideo01`–`06`, synthetic, fictional products)
work fully offline: open the UI and click a sample.

* **Docker:** `docker compose up --build` starts the UI (:8080), the API (:8000), a worker,
  PostgreSQL, Redis and Qdrant.
* **CLI:** `python scripts/analyze_cli.py demoVideo01`

Full instructions: [docs/SETUP.md](docs/SETUP.md).

## Project layout

```
backend/            FastAPI app, pipeline, ML, workers, Alembic migrations, tests
  app/api           REST endpoints                 app/services   YouTube client, transcripts, ingestion
  app/ml            language, aspects, sentiment, spam, experience, ranking, clustering, product
  app/pipelines     core analysis (pure) + job runner      app/summarization  prompts, LLMs, grounding, report
  app/retrieval     vector stores + RAG chat               app/workers    DB-backed job queue
frontend/           React + TypeScript UI (Vite)
configs/            config.yaml + modes/{demo,research,production}.yaml
evaluation/         annotated seed set, metrics, run_eval.py, threshold calibration, human-eval rubric
scripts/            CLI, live smoke test, OpenAPI export, dev launchers
docker/, docker-compose.yml
docs/               ARCHITECTURE, API, MODEL_CARD, EVALUATION, LIMITATIONS, SECURITY, SETUP, RESEARCH
```

## Documentation

| Doc | Contents |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Pipeline, design decisions, caching, data model, observability |
| [API](docs/API.md) | REST endpoints, report schema, error codes (OpenAPI at `/docs`) |
| [SETUP](docs/SETUP.md) | Installation, API keys, Docker, modes, environment variables |
| [MODEL_CARD](docs/MODEL_CARD.md) | Models, intended use, failure modes |
| [EVALUATION](docs/EVALUATION.md) | Metrics, baselines, ablations, multilingual results, H1–H4 |
| [LIMITATIONS](docs/LIMITATIONS.md) | Biases and what the output can and cannot mean |
| [SECURITY](docs/SECURITY.md) | Secrets, validation, prompt-injection defence |
| [RESEARCH](docs/RESEARCH.md) | Research report: problem, gap, method, results, future work |

## Status

Backend and frontend are complete: 138 backend tests and 51 frontend tests pass, all running offline.
The full Docker stack (UI, API, worker, PostgreSQL, Redis, Qdrant) has been built and run end to end. The evaluation results in `docs/EVALUATION.md` are on
a **synthetic** seed set and are indicative only. Collecting a real annotated set is the main next step.
