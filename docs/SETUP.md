# Setup

## Requirements

* Python 3.11+ (developed on 3.13), Node.js 20+ (developed on 24), git
* Optional: Docker Desktop (full stack), an NVIDIA GPU (embeddings/sentiment run on CPU too)

## 1. API keys

| Key | Needed for | How to get it |
|---|---|---|
| `YOUTUBE_API_KEY` | Fetching metadata and comments of real videos (sample videos work without it) | Google Cloud Console → create project → *APIs & Services* → enable **YouTube Data API v3** → *Credentials* → *Create credentials → API key*. Restrict the key to the YouTube Data API. Default quota: 10,000 units/day; one analysis of 1,000 comments uses ≈ 11-30 units. |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GROQ_API_KEY` | Optional LLM summaries and chat (`LLM_PROVIDER`) | Provider consoles. Without a key the deterministic extractive generator is used. |
| Ollama | Optional local LLM (`LLM_PROVIDER=ollama`) | Install Ollama, `ollama pull llama3.1`, keep `OLLAMA_BASE_URL=http://localhost:11434` |

Transcripts of public videos are fetched from YouTube's public caption tracks and need no key.

## 2. Local development (SQLite, no Docker)

```bash
cp .env.example .env            # then fill YOUTUBE_API_KEY (optional)
python -m venv .venv
.venv/Scripts/activate          # Windows;  source .venv/bin/activate on macOS/Linux
pip install -r backend/requirements-dev.txt
pip install -r backend/requirements-ml.txt   # optional: multilingual embeddings + transformer sentiment

cd backend
uvicorn app.main:app --reload --port 8000    # API + embedded worker, migrations run on startup

cd ../frontend
npm install
npm run dev                                   # http://localhost:5173 (proxies /api to :8000)
```

Or run `scripts/dev.ps1` (Windows) / `scripts/dev.sh`. After `npm run build`, the API also serves
the built UI at `http://localhost:8000/`.

First run with `EMBEDDING_PROVIDER=sentence-transformers` downloads the embedding model (~470 MB) to
the Hugging Face cache; `SENTIMENT_BACKEND=hybrid` downloads XLM-R sentiment (~1.1 GB). For a fully
offline setup use `EMBEDDING_PROVIDER=hashing`.

Command line:

```bash
python scripts/analyze_cli.py demoVideo01                       # offline sample
python scripts/analyze_cli.py "https://youtu.be/VIDEO_ID" --language hinglish
```

### LLM provider notes

* **Groq free tier** counts input + output against 8,000 tokens per minute. Use
  `LLM_MAX_OUTPUT_TOKENS=2500`, `MAX_LLM_CONTEXT=3500`, `TOP_K_EVIDENCE=25`. The client honours
  `Retry-After` on HTTP 429 and, on "request too large", retries automatically with less evidence.
* **Ollama** (local): `ollama pull llama3.2:1b` (or a larger model), `LLM_PROVIDER=ollama`,
  `LLM_MODEL=llama3.2:1b`. On a CPU-only laptop a summary takes ~10 minutes - raise
  `LLM_TIMEOUT_SECONDS=900` and `LLM_MAX_OUTPUT_TOKENS` (truncated JSON is salvaged, but a larger budget
  keeps more claims). A GPU or a hosted provider is recommended for interactive use.
* **Local speech-to-text** (no captions): `pip install faster-whisper "av<17"`, put the operator-supplied
  audio at `data/audio/<video_id>.wav|mp3|m4a`, and the `local_asr` provider transcribes it (GPU if the
  CUDA libraries are present, otherwise CPU int8 automatically).

## 3. Docker (full stack)

```bash
docker compose up --build
```

| Service | URL / purpose |
|---|---|
| frontend (nginx) | http://localhost:8080 |
| backend (FastAPI) | http://localhost:8000/docs |
| worker | runs analysis jobs from the `jobs` table |
| postgres | database (volume `pgdata`) |
| qdrant | vector store, http://localhost:6333/dashboard |
| redis | shared rate limiting |

`.env` is optional and injected into backend and worker. The backend image installs CPU PyTorch
and the embedding stack (`--build-arg INSTALL_ML=false` for a slim image with hashing embeddings).
Models are cached in the `models` volume.

## 4. Modes

`APP_MODE` selects `configs/modes/<mode>.yaml` on top of `configs/config.yaml`:

| Mode | Limits | Extras |
|---|---|---|
| `demo` | 300 comments, 40 evidence units | fast, cheap |
| `research` | 3,000 comments, 80 evidence units, long summaries | logs LLM prompts/responses and features to `data/research_logs/` |
| `production` | 1,500 comments, stricter rate limits, 12 h raw cache | use with `WORKER_MODE=external`, PostgreSQL, Redis, `ADMIN_TOKEN` |

Any limit can be overridden by env (`MAX_COMMENTS`, `TOP_K_EVIDENCE`, ...) or by
`PIPELINE_OVERRIDES='{"scoring": {"weights": {"popularity": 0.05}}}'`.

## 5. Environment variables

See `.env.example` for the full list with comments. Most relevant:

| Variable | Default | Notes |
|---|---|---|
| `APP_MODE` | `demo` | demo / research / production |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_FAST_MODEL` | `none` | openai / anthropic / groq / ollama; model defaults per provider (Anthropic: `claude-opus-5-5` for synthesis, `claude-haiku-4-5` for light tasks) |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DEVICE` | sentence-transformers, paraphrase-multilingual-MiniLM-L12-v2, auto | falls back to hashing if the model cannot load |
| `SENTIMENT_BACKEND` | `lexicon` | `hybrid` adds `cardiffnlp/twitter-xlm-roberta-base-sentiment` |
| `DATABASE_URL` | SQLite in `data/` | `postgresql+psycopg://user:pass@host/db` |
| `VECTOR_STORE`, `QDRANT_URL` | `memory` | `qdrant` to use Qdrant |
| `REDIS_URL` | empty | shared rate limiting |
| `WORKER_MODE` | `embedded` | `external` when running `python -m app.workers.worker` separately |
| `YOUTUBE_TEST_URL` | empty | used only by `scripts/smoke_test_live.py` |

## 6. Tests and evaluation

```bash
cd backend && python -m pytest -q          # 138 offline tests (hashing embeddings, no LLM, temp SQLite)
cd frontend && npm test                     # 51 component tests (vitest + Testing Library)
python scripts/smoke_test_live.py           # live YouTube check (needs YOUTUBE_API_KEY + YOUTUBE_TEST_URL)
python scripts/e2e_ui.py                    # browser click-through of the built UI (pip install playwright)
python evaluation/run_eval.py               # evaluation harness, see docs/EVALUATION.md
```
