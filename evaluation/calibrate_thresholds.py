"""Calibrate the opinion-clustering threshold per embedding model on the DEV split only (video v1),
then report the chosen threshold on the held-out videos (v2-v6).

    python evaluation/calibrate_thresholds.py --embedding sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluation.run_eval import DATASET, clustering_metrics, inputs_for, make_embedder  # noqa: E402  (sets env)
from app.core.config import get_settings  # noqa: E402
from app.pipelines.core import run_core_analysis  # noqa: E402
from evaluation.metrics import mean  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--embedding", default="hashing")
    parser.add_argument("--grid", default="0.3,0.35,0.4,0.45,0.5,0.55,0.6,0.65,0.7,0.75,0.8")
    args = parser.parse_args()
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    embedder = make_embedder(args.embedding)
    base = get_settings().pipeline
    grid = [float(x) for x in args.grid.split(",")]
    rows = []
    for thr in grid:
        cfg = base.with_overrides({"embedding_profiles": {embedder.provider: {"cluster": thr}}})
        scores = []
        for i, video in enumerate(data["videos"]):
            result = run_core_analysis(*inputs_for(video, f"calVideo{i:03d}"), cfg, embedder)
            m = clustering_metrics(video, result)
            scores.append(m.get("ari", 0.0))
        rows.append((thr, scores[0], mean(scores[1:])))
        print(f"threshold {thr:.2f}  dev(v1) ARI {scores[0]:.3f}  held-out ARI {mean(scores[1:]):.3f}")
    best = max(rows, key=lambda r: r[1])
    print(f"\nchosen on dev: {best[0]} (dev ARI {best[1]:.3f}); held-out ARI at that threshold {best[2]:.3f}")
    print(f"set embedding_profiles.{embedder.provider}.cluster: {best[0]} in configs/config.yaml")


if __name__ == "__main__":
    main()
