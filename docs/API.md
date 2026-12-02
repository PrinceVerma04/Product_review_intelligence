# REST API

Base path `/api`. Interactive OpenAPI docs: `http://localhost:8000/docs` (Swagger UI) and `/redoc`;
the machine-readable spec is at `/openapi.json` (a snapshot is in `docs/openapi.json`, regenerate with
`python scripts/export_openapi.py`). Real example responses live in `frontend/src/mocks/`.

All errors share one envelope and never contain stack traces:

```json
{"error": {"code": "invalid_url", "message": "Only youtube.com and youtu.be links are supported."}}
```

| Code | HTTP | Meaning |
|---|---|---|
| `invalid_url` | 400 | Not a YouTube video URL / id, or longer than `max_url_length` |
| `validation_error` | 422 | Bad request body / query parameter |
| `video_not_found` | 404 | Private, deleted or region-restricted video |
| `not_found` | 404 | Unknown job / video not analysed yet |
| `summary_not_available` | 404 | Video analysed, but no summary in the requested language yet - `POST /api/videos/{id}/summary` |
| `configuration_error` | 503 | Missing/invalid server configuration (e.g. no `YOUTUBE_API_KEY` for a non-sample video) |
| `quota_exceeded` | 503 | YouTube API daily quota exhausted (cached data is used when available) |
| `upstream_timeout` / `upstream_error` | 504 / 502 | YouTube / LLM / Qdrant failures |
| `insufficient_data` | 422 | Neither comments nor transcript could be obtained (reported on the job) |
| `rate_limited` | 429 | Per-IP limit exceeded (`rate_limits` in config); `Retry-After` header gives seconds to wait |
| `payload_too_large` | 413 | Body over 3 MB |
| `unauthorized` | 401 | Developer endpoint without a valid `X-Admin-Token` |

## Analysis lifecycle

### `POST /api/analyze`

```json
{"url": "https://www.youtube.com/watch?v=VIDEO_ID", "language": "auto", "refresh": false,
 "product_hint": null}
```

* `language`: `auto` | `en` | `hi` | `hinglish` (auto = dominant language of transcript + comments).
* `product_hint`: user-confirmed product name; `"A vs B"` declares a comparison.
* Responses: **202** `JobStatus` (queued), or **200** `JobStatus` with `cached: true`,
  `status: "completed"`, `job_id: null` when this video was already analysed with the same
  configuration and a summary in that language exists. If only the language is new, a lightweight
  `summary` job is queued instead of a full analysis. Duplicate requests while a job is running return
  that job.

### `GET /api/jobs/{job_id}` → `JobStatus`

```json
{"job_id": "…", "video_id": "…", "job_type": "analyze", "status": "running",
 "stage": "find_relevant_comments", "stage_label": "Finding relevant comments", "progress": 0.545,
 "stages": [{"key": "extract_video_info", "label": "Extracting video information", "state": "done"}, …],
 "analysis_id": null, "cached": false, "error": null, "warnings": []}
```

Stage keys in order: `extract_video_info`, `fetch_transcript`, `fetch_comments`, `detect_language`,
`identify_product`, `find_relevant_comments`, `extract_aspects`, `cluster_opinions`,
`detect_conflicts`, `generate_summary`, `complete`. Poll every ~1-2 s.

## Results

| Endpoint | Returns |
|---|---|
| `GET /api/videos/{id}` | Video metadata, transcript/comment status, analyses with available languages, active job |
| `GET /api/videos/{id}/summary?language=&analysis_id=` | `{analysis_id, language, method, report}` (latest completed analysis) |
| `GET /api/videos/{id}/summary.md?language=` | The same report as Markdown (export) |
| `POST /api/videos/{id}/summary {"language"}` | Generate the summary in another language (JobStatus) |
| `GET /api/videos/{id}/aspects` | Aspect aggregates, conflicts, opinion clusters |
| `GET /api/videos/{id}/comments?relevant_only=&aspect=&sentiment=&language=&sort=score\|likes\|recent&limit=&offset=` | Processed comments: scores, type, claimed experience, aspect sentiment, signals, comment link. No author data. |
| `GET /api/videos/{id}/transcript` | Segments with timestamps and `&t=` links; provider, language, note |
| `POST /api/videos/{id}/transcript` | Upload a transcript (`{"format": "json\|srt\|vtt", "content": …}`) when captions are unavailable; re-run with `refresh=true` |
| `GET /api/videos/{id}/evidence?keys=C1,T3&source=&aspect=&sentiment=` | Evidence units |
| `POST /api/videos/{id}/chat {"question", "language"}` | RAG answer with evidence |
| `GET /api/videos/{id}/metrics` | Developer observability (requires `X-Admin-Token` when `ADMIN_TOKEN` is set; disabled in production without it) |
| `GET /api/health`, `GET /api/config`, `GET /api/samples` | Health, public config, offline sample videos |

### Report (`report` object)

| Field | Content |
|---|---|
| `products[]` | `{key, name, brand, model, category, confidence, source}`; `needs_product_confirmation` |
| `quick_summary[]`, `key_positives[]`, `key_negatives[]`, `reviewer_perspective[]`, `community_perspective[]`, `common_experiences[]` | Claims `{text, evidence_ids[], aspect, source_type?}`; `source_type` ∈ reviewer / community / product_info / combined |
| `aspects[]` | `{aspect, display, product_key, sentiment, community{positive,negative,neutral,mixed,independent,positive_share,…}, reviewer_stance, agreement, confidence (high/moderate/limited), confidence_basis, evidence_ids, evidence_keys{positive,negative,mixed,neutral,reviewer,reviewer_positive,reviewer_negative,description}, note}` - each comment group contains only comments with that label, so group sizes never exceed the counts |
| `comparison` | `null`, or rows `{aspect, products: {A: {...}, B: {...}}}` |
| `conflicts[]` | `{aspect, type, severity, text, evidence_ids, side_a, side_b}` (both sides, no winner) |
| `useful_comments[]` | Evidence ids of the top comments (MMR-diversified) |
| `transcript_moments[]` | `{evidence_id, timestamp "12:42", start_time, url "...&t=762s", text, aspects}` |
| `product_information` | Description facts (D ids) and flags: sponsored, affiliate links, chapters, specs |
| `statistics`, `clusters[]`, `limitations[]` | Counts, language distribution, cluster summaries, limitation messages (`{code, message}` localised to the report language; `message_en` keeps the English text) |
| `common_experiences[]` | Claims plus `cluster_key`, `independent_count`, `sentiment`, `product_key` |
| `evidence{}` | Every id referenced anywhere in the report (claims, aspects, conflicts, clusters, useful comments, moments) → `{key, source, text, translated_text, language, url, timestamp, like_count, aspects, flags}` |
| `generation` | `{method: llm\|llm+extractive\|extractive, provider, model, prompt_version, fallback_sections, validation{dropped_count, …}}` |

Evidence ids: `T#` transcript chunk (reviewer), `C#` comment (community), `D#` description line.

### Chat response

```json
{"answer": "Heating / thermals: community feedback is negative (1 positive, 4 negative of 6 independent comments); the reviewer is positive. …",
 "language": "en", "method": "extractive", "insufficient_evidence": false,
 "evidence": [{"key": "C3", "source": "comment", "text": "…", "url": "…&lc=…"}],
 "intent": {"aspects": ["heating"], "sentiment": "negative", "source": null, "products": []}}
```
