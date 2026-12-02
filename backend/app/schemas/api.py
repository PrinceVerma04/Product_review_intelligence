"""Request/response models for the REST API (also drive the OpenAPI document at /docs)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

OutputLanguage = Literal["auto", "en", "hi", "hinglish"]


class AnalyzeRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048, description="YouTube video URL or 11-character video id")
    language: OutputLanguage = Field("auto", description="Report language; auto = dominant language of the content")
    refresh: bool = Field(False, description="Ignore cached data and re-fetch / re-analyse")
    product_hint: str | None = Field(None, max_length=160,
                                     description="User-confirmed product name (use 'A vs B' for comparisons)")

    @field_validator("product_hint")
    @classmethod
    def _clean_hint(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.split())
        return v or None


class SummaryRequest(BaseModel):
    language: OutputLanguage = "auto"


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    language: OutputLanguage = "auto"


class TranscriptUpload(BaseModel):
    format: Literal["json", "srt", "vtt"] = "json"
    content: str | list[Any] | dict[str, Any] = Field(..., description="Transcript segments or subtitle text")
    language: str | None = Field(None, max_length=16)


class StageInfo(BaseModel):
    key: str
    label: str
    state: Literal["done", "active", "pending", "failed"]


class JobStatus(BaseModel):
    job_id: str | None
    video_id: str
    job_type: str = "analyze"
    status: Literal["queued", "running", "completed", "failed"]
    stage: str | None = None
    stage_label: str | None = None
    progress: float = 0.0
    stages: list[StageInfo] = []
    analysis_id: str | None = None
    cached: bool = False
    error: dict[str, Any] | None = None
    warnings: list[str] = []


class ChatResponse(BaseModel):
    answer: str
    language: str
    method: str
    insufficient_evidence: bool
    evidence: list[dict[str, Any]]
    intent: dict[str, Any]


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    worker_mode: str
    mode: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
