"""Embedding providers (configurable via EMBEDDING_PROVIDER / EMBEDDING_MODEL).

* ``SentenceTransformerEmbedder`` - multilingual sentence embeddings. Default
  ``paraphrase-multilingual-MiniLM-L12-v2`` (paraphrase-trained, 50+ languages, ~470 MB, fast on
  CPU). ``intfloat/multilingual-e5-*`` and ``BAAI/bge-m3`` work too (e5 query/passage prefixes are
  added automatically). Compared on the seed set in ``evaluation/run_eval.py --embedding-study``.
* ``HashingEmbedder`` - deterministic character n-gram feature hashing. No download, no GPU;
  used by tests, as the offline demo fallback and as the "keyword-like" baseline. It captures
  spelling variants (battery/battry, achha/acha) but not cross-script meaning.

``CachedEmbedder`` stores vectors in the ``embedding_cache`` table keyed by (model, sha256(text)),
so re-analysing a video does not re-embed unchanged comments.
"""

from __future__ import annotations

import hashlib
import zlib
from typing import Protocol

import numpy as np
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.metrics import RunMetrics
from app.ml.text import normalize, tokenize

log = get_logger("embeddings")


class Embedder(Protocol):
    model_id: str
    provider: str
    dim: int

    def embed(self, texts: list[str], kind: str = "passage") -> np.ndarray: ...


def _l2(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (mat / norms).astype(np.float32)


class HashingEmbedder:
    provider = "hashing"

    def __init__(self, dim: int = 512, ngram_range: tuple[int, int] = (3, 5)) -> None:
        self.dim = dim
        self.ngram_range = ngram_range
        self.model_id = f"hashing:v1:{dim}:{ngram_range[0]}-{ngram_range[1]}"

    def _features(self, text: str) -> dict[int, float]:
        feats: dict[int, float] = {}
        tokens = tokenize(text)
        lo, hi = self.ngram_range
        for tok in tokens:
            # whole-token feature (weighted) + character n-grams of the padded token
            h = zlib.crc32(("w:" + tok).encode("utf-8"))
            feats[h % self.dim] = feats.get(h % self.dim, 0.0) + (1.0 if h & 1 else -1.0) * 2.0
            padded = f"<{tok}>"
            for n in range(lo, hi + 1):
                for i in range(len(padded) - n + 1):
                    g = zlib.crc32(padded[i:i + n].encode("utf-8"))
                    idx = g % self.dim
                    feats[idx] = feats.get(idx, 0.0) + (1.0 if g & 1 else -1.0)
        return feats

    def embed(self, texts: list[str], kind: str = "passage") -> np.ndarray:
        mat = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for idx, val in self._features(text).items():
                mat[row, idx] = np.sign(val) * np.log1p(abs(val))
        return _l2(mat)


class SentenceTransformerEmbedder:
    provider = "sentence-transformers"

    def __init__(self, model_name: str, device: str = "auto", batch_size: int = 64) -> None:
        from sentence_transformers import SentenceTransformer

        if device == "auto":
            try:
                import torch
                device = "cuda" if torch.cuda.is_available() else "cpu"
            except ImportError:  # pragma: no cover
                device = "cpu"
        self.model_name = model_name
        self.model = SentenceTransformer(model_name, device=device)
        self.batch_size = batch_size
        get_dim = getattr(self.model, "get_embedding_dimension", None) or self.model.get_sentence_embedding_dimension
        self.dim = int(get_dim())
        self.model_id = f"st:{model_name}"
        self._e5 = "e5" in model_name.lower()
        log.info("loaded embedding model", extra={"fields": {"model": model_name, "device": device, "dim": self.dim}})

    def embed(self, texts: list[str], kind: str = "passage") -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        inputs = [normalize(t) or "." for t in texts]
        if self._e5:
            prefix = "query: " if kind == "query" else "passage: "
            inputs = [prefix + t for t in inputs]
        vecs = self.model.encode(inputs, batch_size=self.batch_size, normalize_embeddings=True,
                                 show_progress_bar=False, convert_to_numpy=True)
        return np.asarray(vecs, dtype=np.float32)


class CachedEmbedder:
    """Wraps an embedder with the DB cache. Query embeddings are not cached (they are short-lived)."""

    def __init__(self, inner: Embedder, session_factory, metrics: RunMetrics | None = None,
                 batch_size: int = 64) -> None:
        self.inner = inner
        self.session_factory = session_factory
        self.metrics = metrics
        self.batch_size = max(1, batch_size)
        self.provider = inner.provider
        self.model_id = inner.model_id
        self.dim = inner.dim

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def embed(self, texts: list[str], kind: str = "passage") -> np.ndarray:
        if kind == "query" or not texts:
            return self.inner.embed(texts, kind)
        keys = [self._key(t) for t in texts]
        found: dict[str, np.ndarray] = {}
        session: Session = self.session_factory()
        try:
            unique = list(dict.fromkeys(keys))
            for start in range(0, len(unique), 500):
                chunk = unique[start:start + 500]
                rows = session.execute(select(_cache_model().text_hash, _cache_model().vector).where(
                    _cache_model().model == self.model_id, _cache_model().text_hash.in_(chunk)))
                for text_hash, blob in rows:
                    found[text_hash] = np.frombuffer(blob, dtype=np.float32)
            missing = [(k, t) for k, t in dict(zip(keys, texts)).items() if k not in found]
            if self.metrics:
                self.metrics.cache_hit(len(unique) - len(missing))
                self.metrics.cache_miss(len(missing))
            for start in range(0, len(missing), self.batch_size):
                batch = missing[start:start + self.batch_size]
                vecs = self.inner.embed([t for _, t in batch], kind)
                Model = _cache_model()
                for (k, _), vec in zip(batch, vecs):
                    found[k] = vec
                    session.add(Model(model=self.model_id, text_hash=k, dim=self.dim,
                                      vector=np.asarray(vec, dtype=np.float32).tobytes()))
                try:
                    session.commit()
                except IntegrityError:  # another worker cached the same text concurrently
                    session.rollback()
        finally:
            session.close()
        return np.vstack([found[k] for k in keys]).astype(np.float32)


def _cache_model():
    from app.models import EmbeddingCache

    return EmbeddingCache


_embedder_singletons: dict[str, Embedder] = {}


def base_embedder(settings: Settings) -> tuple[Embedder, str | None]:
    """Return (embedder, fallback_reason). Falls back to hashing if the model cannot load."""
    if settings.embedding_provider == "hashing":
        key = "hashing"
        if key not in _embedder_singletons:
            _embedder_singletons[key] = HashingEmbedder()
        return _embedder_singletons[key], None
    key = f"st:{settings.embedding_model}"
    if key in _embedder_singletons:
        return _embedder_singletons[key], None
    try:
        emb = SentenceTransformerEmbedder(settings.embedding_model, settings.embedding_device,
                                          settings.pipeline.limits.max_embedding_batch)
    except Exception as exc:  # missing package, no network for first download, OOM ...
        reason = f"{type(exc).__name__}: {str(exc)[:200]}"
        log.warning("embedding model unavailable, falling back to hashing", extra={"fields": {"reason": reason}})
        if "hashing" not in _embedder_singletons:
            _embedder_singletons["hashing"] = HashingEmbedder()
        return _embedder_singletons["hashing"], reason
    _embedder_singletons[key] = emb
    return emb, None


def intended_embedder_id(settings: Settings) -> str:
    """Model id the settings ask for (used in the analysis cache key, even if a fallback ran)."""
    if settings.embedding_provider == "hashing":
        return HashingEmbedder().model_id
    return f"st:{settings.embedding_model}"


def cosine_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if a.size == 0 or b.size == 0:
        return np.zeros((a.shape[0], b.shape[0]), dtype=np.float32)
    return a @ b.T
