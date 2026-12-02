"""Vector stores for evidence retrieval.

* ``MemoryVectorStore`` (default, ``VECTOR_STORE=memory``): evidence vectors are stored in the
  ``evidence.embedding`` column; for a chat request the analysis' vectors are loaded into a numpy
  matrix (LRU-cached per analysis). Evidence per video is small (hundreds to a few thousand
  units), so exact search is fast and needs no extra service.
* ``QdrantVectorStore`` (``VECTOR_STORE=qdrant``): the same vectors upserted into Qdrant with
  payload metadata (analysis_id, source, language, aspects, sentiment, products, cluster) and
  searched with payload filters - the option for large deployments.
"""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass

import httpx
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import UpstreamError
from app.models import Evidence


@dataclass
class Hit:
    key: str
    score: float


class MemoryVectorStore:
    _cache: "OrderedDict[str, tuple[list[str], np.ndarray]]" = OrderedDict()
    _lock = threading.Lock()
    max_cached = 16

    def __init__(self, session: Session) -> None:
        self.session = session

    def _load(self, analysis_id: str) -> tuple[list[str], np.ndarray]:
        with self._lock:
            if analysis_id in self._cache:
                self._cache.move_to_end(analysis_id)
                return self._cache[analysis_id]
        rows = self.session.execute(select(Evidence.key, Evidence.embedding).where(
            Evidence.analysis_id == analysis_id, Evidence.embedding.is_not(None))).all()
        keys = [k for k, _ in rows]
        mat = np.vstack([np.frombuffer(b, dtype=np.float32) for _, b in rows]) if rows else np.zeros((0, 1), np.float32)
        with self._lock:
            self._cache[analysis_id] = (keys, mat)
            while len(self._cache) > self.max_cached:
                self._cache.popitem(last=False)
        return keys, mat

    @classmethod
    def invalidate(cls, analysis_id: str) -> None:
        with cls._lock:
            cls._cache.pop(analysis_id, None)

    def search(self, analysis_id: str, vector: np.ndarray, limit: int) -> list[Hit]:
        keys, mat = self._load(analysis_id)
        if not keys or mat.shape[1] != vector.shape[0]:
            return []
        sims = mat @ vector
        top = np.argsort(-sims)[:limit]
        return [Hit(keys[i], float(sims[i])) for i in top]


class QdrantVectorStore:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        headers = {}
        if settings.qdrant_api_key is not None:
            headers["api-key"] = settings.qdrant_api_key.get_secret_value()
        self.http = httpx.Client(base_url=settings.qdrant_url.rstrip("/"), timeout=20, headers=headers,
                                 transport=transport)

    @staticmethod
    def collection(dim: int) -> str:
        return f"pri_evidence_{dim}"

    def _ensure(self, dim: int) -> str:
        name = self.collection(dim)
        try:
            resp = self.http.get(f"/collections/{name}")
            if resp.status_code == 404:
                resp = self.http.put(f"/collections/{name}", json={"vectors": {"size": dim, "distance": "Cosine"}})
                if resp.status_code not in (200, 201, 409):
                    raise UpstreamError(f"Qdrant collection create failed ({resp.status_code}).")
                for field in ("analysis_id", "source", "aspects", "sentiments", "product_keys", "language"):
                    self.http.put(f"/collections/{name}/index", json={"field_name": field, "field_schema": "keyword"})
            elif resp.status_code != 200:
                raise UpstreamError(f"Qdrant is not reachable ({resp.status_code}).")
        except httpx.HTTPError as exc:
            raise UpstreamError(f"Qdrant is not reachable ({type(exc).__name__}).") from exc
        return name

    def index_analysis(self, session: Session, analysis_id: str) -> int:
        rows = list(session.scalars(select(Evidence).where(Evidence.analysis_id == analysis_id,
                                                           Evidence.embedding.is_not(None))))
        if not rows:
            return 0
        dim = len(np.frombuffer(rows[0].embedding, dtype=np.float32))
        name = self._ensure(dim)
        points = []
        for e in rows:
            points.append({
                "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{analysis_id}:{e.key}")),
                "vector": np.frombuffer(e.embedding, dtype=np.float32).tolist(),
                "payload": {"analysis_id": analysis_id, "key": e.key, "source": e.source, "language": e.language,
                            "aspects": [a["aspect"] for a in e.aspects or []],
                            "sentiments": [f"{a['aspect']}:{a['sentiment']}" for a in e.aspects or []],
                            "product_keys": e.product_keys or [], "cluster_key": e.cluster_key},
            })
        try:
            for start in range(0, len(points), 256):
                resp = self.http.put(f"/collections/{name}/points", params={"wait": "true"},
                                     json={"points": points[start:start + 256]})
                if resp.status_code != 200:
                    raise UpstreamError(f"Qdrant upsert failed ({resp.status_code}).")
        except httpx.HTTPError as exc:
            raise UpstreamError(f"Qdrant upsert failed ({type(exc).__name__}).") from exc
        return len(points)

    def search(self, analysis_id: str, vector: np.ndarray, limit: int, source: str | None = None) -> list[Hit]:
        must = [{"key": "analysis_id", "match": {"value": analysis_id}}]
        if source:
            must.append({"key": "source", "match": {"value": source}})
        try:
            resp = self.http.post(f"/collections/{self.collection(vector.shape[0])}/points/search",
                                  json={"vector": vector.tolist(), "limit": limit, "with_payload": True,
                                        "filter": {"must": must}})
        except httpx.HTTPError as exc:
            raise UpstreamError(f"Qdrant search failed ({type(exc).__name__}).") from exc
        if resp.status_code != 200:
            raise UpstreamError(f"Qdrant search failed ({resp.status_code}).")
        return [Hit(p["payload"]["key"], float(p["score"])) for p in resp.json().get("result", [])]
