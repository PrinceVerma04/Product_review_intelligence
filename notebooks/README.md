# Notebooks

Exploratory analysis lives here. The reproducible numbers come from scripts, not notebooks:

* `evaluation/run_eval.py` → `evaluation/results/<run>/results.json` (load it with `json` / pandas for
  plots: per-video ranking metrics in `ranking_per_video`, per-language component metrics in
  `components`, retrieval per query language in `retrieval`).
* `research` mode (`APP_MODE=research`) logs every LLM prompt/response and feature vector to
  `data/research_logs/` for qualitative error analysis.
* `GET /api/videos/{id}/comments` returns per-comment features (relevance, information density,
  experience, specificity, popularity, novelty, final score) for ranking studies.

Keep notebooks free of API keys and of raw comment author data.
