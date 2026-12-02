"""Central configuration.

Two layers:

* ``Settings`` - deployment/runtime settings read from environment variables (and ``.env``):
  API keys, providers, database URLs, mode. Secrets are ``SecretStr`` so they never appear in
  ``repr()`` or logs.
* ``PipelineConfig`` - analysis knobs (limits, weights, thresholds, ablation switches) read from
  ``configs/config.yaml``, overlaid with ``configs/modes/<APP_MODE>.yaml``, then with a handful of
  flat env overrides (``MAX_COMMENTS`` ...) and finally ``PIPELINE_OVERRIDES`` (a JSON object
  deep-merged on top, handy for ablation runs).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> project root is three levels above "app"
PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = Path(os.getenv("PRI_CONFIG_DIR", str(PROJECT_ROOT / "configs")))

LLMProvider = Literal["none", "openai", "anthropic", "ollama", "groq"]

# (synthesis model, fast model) defaults per provider. Overridable with LLM_MODEL / LLM_FAST_MODEL.
DEFAULT_LLM_MODELS: dict[str, tuple[str, str]] = {
    "openai": ("gpt-4o", "gpt-4o-mini"),
    "anthropic": ("claude-opus-5-5", "claude-haiku-4-5"),
    "ollama": ("llama3.1", "llama3.1"),
    "groq": ("openai/gpt-oss-120b", "openai/gpt-oss-20b"),
}


# --------------------------------------------------------------------------------------
# Pipeline configuration (YAML)
# --------------------------------------------------------------------------------------


class Limits(BaseModel):
    max_comments: int = 1000
    max_replies_per_thread: int = 20
    max_transcript_tokens: int = 30000
    max_llm_context: int = 60000
    top_k_comments: int = 10
    top_k_evidence: int = 60
    max_embedding_batch: int = 64
    relevant_comments_cap: int = 10000
    representative_comments: int = 500
    max_url_length: int = 2048
    max_question_length: int = 500
    max_comment_chars: int = 2000


class CacheCfg(BaseModel):
    raw_ttl_hours: float = 24


class YouTubeCfg(BaseModel):
    comment_order: Literal["relevance", "time"] = "relevance"
    requests_per_second: float = 5
    max_retries: int = 4
    timeout_seconds: float = 20


class TranscriptCfg(BaseModel):
    providers: list[str] = Field(default_factory=lambda: ["youtube_captions", "external", "local_asr"])
    preferred_languages: list[str] = Field(default_factory=lambda: ["en", "hi"])
    chunk_seconds: float = 30
    local_asr_model: str = "small"


class RelevanceCfg(BaseModel):
    threshold: float = 0.30
    spam_threshold: float = 0.5


class ScoringWeights(BaseModel):
    semantic_relevance: float = 0.30
    information_density: float = 0.20
    experience: float = 0.20
    specificity: float = 0.10
    popularity: float = 0.10
    novelty: float = 0.10


class PopularityCfg(BaseModel):
    reply_weight: float = 0.5
    age_exponent: float = 0.25


class ScoringCfg(BaseModel):
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    type_multipliers: dict[str, float] = Field(default_factory=dict)
    duplicate_penalty: float = 0.8
    popularity: PopularityCfg = Field(default_factory=PopularityCfg)


class EmbeddingProfile(BaseModel):
    near_duplicate: float = 0.93
    cluster: float = 0.70


class AspectsCfg(BaseModel):
    discovery: bool = True
    min_mentions: int = 3
    max_new_aspects: int = 8


class SentimentCfg(BaseModel):
    transformer_min_confidence: float = 0.75


class ClusteringCfg(BaseModel):
    min_cluster_size_for_report: int = 2


class ConfidenceCfg(BaseModel):
    high_min_independent: int = 8
    moderate_min_independent: int = 3
    high_min_agreement: float = 0.7


class ConflictsCfg(BaseModel):
    min_opposing: int = 2
    min_opposing_share: float = 0.25


class ProductCfg(BaseModel):
    confirm_below_confidence: float = 0.6


class SummaryCfg(BaseModel):
    length: Literal["short", "medium", "long"] = "medium"
    bullets: dict[str, int] = Field(default_factory=lambda: {"short": 3, "medium": 5, "long": 8})
    translate_top_evidence: bool = False

    @property
    def max_bullets(self) -> int:
        return self.bullets.get(self.length, 5)


class AblationCfg(BaseModel):
    use_popularity: bool = True
    use_semantic_relevance: bool = True
    use_information_density: bool = True
    use_experience: bool = True
    use_specificity: bool = True
    use_novelty: bool = True
    use_clustering: bool = True
    use_transcript: bool = True
    use_comments: bool = True
    use_description: bool = True


class RateLimitCfg(BaseModel):
    analyze_per_minute: int = 6
    chat_per_minute: int = 30
    default_per_minute: int = 240


class ResearchCfg(BaseModel):
    log_prompts: bool = False
    log_features: bool = False


class PipelineConfig(BaseModel):
    limits: Limits = Field(default_factory=Limits)
    cache: CacheCfg = Field(default_factory=CacheCfg)
    youtube: YouTubeCfg = Field(default_factory=YouTubeCfg)
    transcript: TranscriptCfg = Field(default_factory=TranscriptCfg)
    relevance: RelevanceCfg = Field(default_factory=RelevanceCfg)
    scoring: ScoringCfg = Field(default_factory=ScoringCfg)
    embedding_profiles: dict[str, EmbeddingProfile] = Field(default_factory=dict)
    aspects: AspectsCfg = Field(default_factory=AspectsCfg)
    sentiment: SentimentCfg = Field(default_factory=SentimentCfg)
    clustering: ClusteringCfg = Field(default_factory=ClusteringCfg)
    confidence: ConfidenceCfg = Field(default_factory=ConfidenceCfg)
    conflicts: ConflictsCfg = Field(default_factory=ConflictsCfg)
    product: ProductCfg = Field(default_factory=ProductCfg)
    summary: SummaryCfg = Field(default_factory=SummaryCfg)
    ablation: AblationCfg = Field(default_factory=AblationCfg)
    rate_limits: RateLimitCfg = Field(default_factory=RateLimitCfg)
    research: ResearchCfg = Field(default_factory=ResearchCfg)

    def embedding_profile(self, provider: str) -> EmbeddingProfile:
        return self.embedding_profiles.get(provider) or EmbeddingProfile()

    def fingerprint(self, *extra: str) -> str:
        """Stable hash used as part of the analysis cache key."""
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True) + "|".join(extra)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def with_overrides(self, overrides: dict[str, Any]) -> "PipelineConfig":
        merged = deep_merge(self.model_dump(mode="python"), overrides)
        return PipelineConfig.model_validate(merged)


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a mapping at the top level")
    return data


def load_pipeline_config(mode: str, flat_overrides: dict[str, Any] | None = None,
                         json_overrides: str | None = None) -> PipelineConfig:
    data = _read_yaml(CONFIG_DIR / "config.yaml")
    data = deep_merge(data, _read_yaml(CONFIG_DIR / "modes" / f"{mode}.yaml"))
    limits_override = {k: v for k, v in (flat_overrides or {}).items() if v is not None}
    if limits_override:
        data = deep_merge(data, {"limits": limits_override})
    if json_overrides:
        data = deep_merge(data, json.loads(json_overrides))
    return PipelineConfig.model_validate(data)


# --------------------------------------------------------------------------------------
# Runtime settings (environment)
# --------------------------------------------------------------------------------------


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_mode: Literal["demo", "research", "production"] = "demo"

    youtube_api_key: SecretStr | None = None
    youtube_test_url: str | None = None

    llm_provider: LLMProvider = "none"
    llm_model: str | None = None
    llm_fast_model: str | None = None
    llm_timeout_seconds: float = 120.0
    # Output-token budget per LLM call. Some providers count it against per-request limits
    # (Groq free tier: input + output <= 8,000 tokens per minute), so keep it modest there.
    llm_max_output_tokens: int = 6000
    openai_api_key: SecretStr | None = None
    openai_base_url: str | None = None
    anthropic_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    ollama_base_url: str = "http://localhost:11434"

    embedding_provider: Literal["hashing", "sentence-transformers"] = "sentence-transformers"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_device: str = "auto"

    sentiment_backend: Literal["lexicon", "hybrid"] = "lexicon"
    sentiment_model: str = "cardiffnlp/twitter-xlm-roberta-base-sentiment"

    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'pri.db').as_posix()}"
    vector_store: Literal["memory", "qdrant"] = "memory"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None
    redis_url: str | None = None

    worker_mode: Literal["embedded", "external"] = "embedded"
    worker_poll_seconds: float = 1.0
    job_stale_minutes: float = 30.0

    cors_origins: str = "http://localhost:5173"
    admin_token: SecretStr | None = None
    author_hash_salt: SecretStr = SecretStr("change-me")
    auto_migrate: bool = True
    serve_frontend: bool = True
    frontend_dist: str = str(PROJECT_ROOT / "frontend" / "dist")
    data_dir: str = str(PROJECT_ROOT / "data")

    log_level: str = "INFO"
    log_json: bool = True

    # Flat cost-control overrides (spec names). None = use the YAML/mode value.
    max_comments: int | None = None
    max_transcript_tokens: int | None = None
    max_llm_context: int | None = None
    top_k_comments: int | None = None
    top_k_evidence: int | None = None
    max_embedding_batch: int | None = None
    pipeline_overrides: str | None = None

    _pipeline: PipelineConfig | None = None

    def model_post_init(self, __context: Any) -> None:
        # Relative SQLite paths and DATA_DIR are resolved against the project root, so the same .env
        # works whether the app is started from the project root, backend/ or scripts/.
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix) and ":memory:" not in self.database_url:
            path = self.database_url[len(prefix):]
            if path and not Path(path).is_absolute() and not path.startswith("/"):
                self.database_url = prefix + (PROJECT_ROOT / path).resolve().as_posix()
        if not Path(self.data_dir).is_absolute():
            self.data_dir = str((PROJECT_ROOT / self.data_dir).resolve())

    @property
    def pipeline(self) -> PipelineConfig:
        if self._pipeline is None:
            flat = {
                "max_comments": self.max_comments,
                "max_transcript_tokens": self.max_transcript_tokens,
                "max_llm_context": self.max_llm_context,
                "top_k_comments": self.top_k_comments,
                "top_k_evidence": self.top_k_evidence,
                "max_embedding_batch": self.max_embedding_batch,
            }
            self._pipeline = load_pipeline_config(self.app_mode, flat, self.pipeline_overrides)
        return self._pipeline

    # -- LLM helpers ------------------------------------------------------------------
    def resolved_llm_model(self) -> str | None:
        if self.llm_provider == "none":
            return None
        return self.llm_model or DEFAULT_LLM_MODELS[self.llm_provider][0]

    def resolved_llm_fast_model(self) -> str | None:
        if self.llm_provider == "none":
            return None
        return self.llm_fast_model or self.llm_fast_default()

    def llm_fast_default(self) -> str:
        if self.llm_provider == "ollama":
            return self.resolved_llm_model() or DEFAULT_LLM_MODELS["ollama"][1]
        return DEFAULT_LLM_MODELS[self.llm_provider][1]

    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def secret_values(self) -> list[str]:
        """Every configured secret, used by the log redactor and the output validator."""
        values = []
        for field in ("youtube_api_key", "openai_api_key", "anthropic_api_key", "groq_api_key",
                      "qdrant_api_key", "admin_token", "author_hash_salt"):
            secret = getattr(self, field)
            if secret is not None:
                raw = secret.get_secret_value()
                if raw and len(raw) >= 6 and raw != "change-me":
                    values.append(raw)
        return values

    def public_view(self) -> dict[str, Any]:
        """Non-secret configuration exposed to the frontend."""
        return {
            "mode": self.app_mode,
            "llm_provider": self.llm_provider,
            "llm_configured": self.llm_provider != "none",
            "embedding_provider": self.embedding_provider,
            "youtube_configured": self.youtube_api_key is not None and bool(self.youtube_api_key.get_secret_value()),
            "output_languages": ["auto", "en", "hi", "hinglish"],
            "max_comments": self.pipeline.limits.max_comments,
            "max_url_length": self.pipeline.limits.max_url_length,
            "max_question_length": self.pipeline.limits.max_question_length,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    if os.getenv("PRI_DISABLE_DOTENV"):  # tests: environment variables only, never the developer's .env
        return Settings(_env_file=None)
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
