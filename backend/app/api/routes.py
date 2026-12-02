"""REST API. Everything is under /api; OpenAPI docs at /docs (Swagger) and /redoc."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import Settings, get_settings
from app.core.errors import (ConfigurationError, NotFoundError, SummaryNotAvailableError, UnauthorizedError,
                             ValidationFailedError)
from app.db.session import get_db
from app.ml.embeddings import HashingEmbedder, base_embedder, intended_embedder_id
from app.models import (Analysis, Aspect, Comment, CommentAnalysis, CommentCluster, Conflict, Evidence, Job, Summary,
                        TranscriptSegment, Video)
from app.pipelines.analysis import STAGE_INDEX, STAGES, config_hash
from app.retrieval.chat import answer_question
from app.schemas.api import (AnalyzeRequest, ChatRequest, ChatResponse, HealthResponse, JobStatus, StageInfo,
                             SummaryRequest, TranscriptUpload)
from app.services.samples import is_sample, list_samples
from app.services.transcript.base import normalise_segments
from app.services.transcript.providers import parse_uploaded_transcript
from app.services.youtube.url import comment_url, format_timestamp, is_valid_video_id, parse_youtube_url, watch_url
from app.summarization.context import load_context
from app.workers.queue import enqueue

router = APIRouter(prefix="/api")
STAGE_LABELS = dict(STAGES)


# --------------------------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------------------------


def settings_dep() -> Settings:
    return get_settings()


def rate_limit(bucket: str):
    def dep(request: Request) -> None:
        limiter = getattr(request.app.state, "rate_limiter", None)
        if limiter is not None:
            client = request.client.host if request.client else "unknown"
            limiter.check(client, bucket)
    return dep


def require_admin(settings: Settings = Depends(settings_dep),
                  x_admin_token: str | None = Header(default=None)) -> None:
    expected = settings.admin_token.get_secret_value() if settings.admin_token else None
    if expected:
        if x_admin_token != expected:
            raise UnauthorizedError()
    elif settings.app_mode == "production":
        raise UnauthorizedError("Developer endpoints are disabled in production unless ADMIN_TOKEN is set.")


def _check_video_id(video_id: str) -> str:
    if not is_valid_video_id(video_id):
        raise ValidationFailedError("Invalid video id.")
    return video_id


def _resolve_lang(requested: str, analysis: Analysis) -> str:
    if requested in ("en", "hi", "hinglish"):
        return requested
    content = analysis.content_language or "en"
    return {"hi": "hi", "hinglish": "hinglish", "mixed": "hinglish"}.get(content, "en")


def latest_analysis(session: Session, video_id: str, analysis_id: str | None = None) -> Analysis:
    if analysis_id:
        analysis = session.get(Analysis, analysis_id)
        if analysis is None or analysis.video_id != video_id or analysis.status != "completed":
            raise NotFoundError("Analysis not found.")
        return analysis
    analysis = session.scalar(select(Analysis).where(Analysis.video_id == video_id, Analysis.status == "completed")
                              .order_by(Analysis.completed_at.desc()).limit(1))
    if analysis is None:
        raise NotFoundError("This video has not been analysed yet.")
    return analysis


def job_status(job: Job, cached: bool = False) -> JobStatus:
    current = job.stage_index or 0
    stages = []
    for key, label in STAGES[1:]:
        idx = STAGE_INDEX[key]
        if job.status == "completed" or idx < current:
            state = "done"
        elif idx == current and job.status == "failed":
            state = "failed"
        elif idx == current and job.status == "running":
            state = "active"
        else:
            state = "pending"
        if job.job_type == "summary" and key not in ("generate_summary", "complete"):
            state = "done"
        stages.append(StageInfo(key=key, label=label, state=state))
    error = {"code": job.error_code, "message": job.error_message} if job.status == "failed" else None
    return JobStatus(job_id=job.id, video_id=job.video_id, job_type=job.job_type, status=job.status, stage=job.stage,
                     stage_label=STAGE_LABELS.get(job.stage or "", job.stage), progress=job.progress, stages=stages,
                     analysis_id=job.analysis_id, cached=cached, error=error, warnings=job.warnings or [])


def _completed_status(video_id: str, analysis_id: str) -> JobStatus:
    stages = [StageInfo(key=k, label=lbl, state="done") for k, lbl in STAGES[1:]]
    return JobStatus(job_id=None, video_id=video_id, status="completed", stage="complete", stage_label="Complete",
                     progress=1.0, stages=stages, analysis_id=analysis_id, cached=True)


# --------------------------------------------------------------------------------------------
# meta
# --------------------------------------------------------------------------------------------


@router.get("/health", response_model=HealthResponse, tags=["meta"])
def health(session: Session = Depends(get_db), settings: Settings = Depends(settings_dep)) -> HealthResponse:
    try:
        session.execute(text("SELECT 1"))
        db = "ok"
    except Exception:  # noqa: BLE001
        db = "unavailable"
    return HealthResponse(status="ok" if db == "ok" else "degraded", version=__version__, database=db,
                          worker_mode=settings.worker_mode, mode=settings.app_mode)


@router.get("/config", tags=["meta"])
def public_config(settings: Settings = Depends(settings_dep)) -> dict[str, Any]:
    return {**settings.public_view(), "samples_available": bool(list_samples())}


@router.get("/samples", tags=["meta"])
def samples() -> list[dict[str, Any]]:
    return list_samples()


# --------------------------------------------------------------------------------------------
# analysis jobs
# --------------------------------------------------------------------------------------------


@router.post("/analyze", response_model=JobStatus, status_code=202, tags=["analysis"],
             dependencies=[Depends(rate_limit("analyze"))])
def analyze(body: AnalyzeRequest, response: Response, session: Session = Depends(get_db),
            settings: Settings = Depends(settings_dep)) -> JobStatus:
    ref = parse_youtube_url(body.url, settings.pipeline.limits.max_url_length)
    video_id = ref.video_id
    hint = body.product_hint
    chash = config_hash(settings, hint, intended_embedder_id(settings))

    if not body.refresh:
        analysis = session.scalar(select(Analysis).where(
            Analysis.video_id == video_id, Analysis.status == "completed", Analysis.config_hash == chash)
            .order_by(Analysis.completed_at.desc()).limit(1))
        if analysis is not None:
            lang = _resolve_lang(body.language, analysis)
            summary = session.scalar(select(Summary).where(Summary.analysis_id == analysis.id, Summary.language == lang))
            if summary is not None:
                response.status_code = 200
                return _completed_status(video_id, analysis.id)
            pending = session.scalar(select(Job).where(Job.video_id == video_id, Job.job_type == "summary",
                                                       Job.status.in_(("queued", "running"))).limit(1))
            if pending is not None and (pending.params or {}).get("language") == lang:
                return job_status(pending)
            job = enqueue(session, video_id, "summary", {"analysis_id": analysis.id, "language": lang})
            return job_status(job)

    for job in session.scalars(select(Job).where(Job.video_id == video_id, Job.job_type == "analyze",
                                                 Job.status.in_(("queued", "running")))):
        p = job.params or {}
        if p.get("product_hint") == hint and p.get("language") == body.language:
            return job_status(job)

    if not is_sample(video_id) and not (settings.youtube_api_key and settings.youtube_api_key.get_secret_value()):
        raise ConfigurationError("YOUTUBE_API_KEY is not configured on the server, so new videos cannot be fetched. "
                                 "Try one of the sample videos, or add a key to .env.")
    job = enqueue(session, video_id, "analyze", {"language": body.language, "refresh": body.refresh,
                                                  "product_hint": hint})
    return job_status(job)


@router.get("/jobs/{job_id}", response_model=JobStatus, tags=["analysis"])
def get_job(job_id: str, session: Session = Depends(get_db)) -> JobStatus:
    job = session.get(Job, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    return job_status(job)


# --------------------------------------------------------------------------------------------
# video resources
# --------------------------------------------------------------------------------------------


@router.get("/videos/{video_id}", tags=["video"])
def get_video(video_id: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    _check_video_id(video_id)
    video = session.get(Video, video_id)
    if video is None:
        raise NotFoundError("Video not found. Submit it to /api/analyze first.")
    analyses = list(session.scalars(select(Analysis).where(Analysis.video_id == video_id)
                                    .order_by(Analysis.created_at.desc()).limit(10)))
    out_analyses = []
    for a in analyses:
        langs = list(session.scalars(select(Summary.language).where(Summary.analysis_id == a.id)))
        out_analyses.append({"analysis_id": a.id, "status": a.status, "created_at": a.created_at,
                             "completed_at": a.completed_at, "languages": langs, "product_hint": a.product_hint,
                             "content_language": a.content_language})
    active = session.scalar(select(Job).where(Job.video_id == video_id, Job.status.in_(("queued", "running")))
                            .order_by(Job.created_at.desc()).limit(1))
    return {
        "video_id": video.id, "title": video.title, "channel": video.channel_title, "url": watch_url(video.id),
        "thumbnail_url": video.thumbnail_url, "duration_seconds": video.duration_seconds,
        "published_at": video.published_at, "view_count": video.view_count, "like_count": video.like_count,
        "comment_count": video.comment_count, "transcript_status": video.transcript_status,
        "transcript_provider": video.transcript_provider, "comments_status": video.comments_status,
        "is_sample": is_sample(video.id), "analyses": out_analyses,
        "active_job": job_status(active).model_dump() if active else None,
    }


@router.get("/videos/{video_id}/summary", tags=["video"])
def get_summary(video_id: str, language: str = Query("auto", pattern="^(auto|en|hi|hinglish)$"),
                analysis_id: str | None = None, session: Session = Depends(get_db)) -> dict[str, Any]:
    _check_video_id(video_id)
    analysis = latest_analysis(session, video_id, analysis_id)
    lang = _resolve_lang(language, analysis)
    summary = session.scalar(select(Summary).where(Summary.analysis_id == analysis.id, Summary.language == lang))
    if summary is None:
        raise SummaryNotAvailableError(f"No summary in '{lang}' yet. POST /api/videos/{video_id}/summary to "
                                       "generate it.", details={"language": lang, "analysis_id": analysis.id})
    return {"analysis_id": analysis.id, "language": lang, "method": summary.method, "created_at": summary.created_at,
            "report": summary.report}


@router.get("/videos/{video_id}/summary.md", response_class=PlainTextResponse, tags=["video"])
def get_summary_markdown(video_id: str, language: str = Query("auto", pattern="^(auto|en|hi|hinglish)$"),
                         analysis_id: str | None = None, session: Session = Depends(get_db)) -> str:
    _check_video_id(video_id)
    analysis = latest_analysis(session, video_id, analysis_id)
    lang = _resolve_lang(language, analysis)
    summary = session.scalar(select(Summary).where(Summary.analysis_id == analysis.id, Summary.language == lang))
    if summary is None:
        raise SummaryNotAvailableError(f"No summary in '{lang}' yet.", details={"language": lang})
    return summary.markdown


@router.post("/videos/{video_id}/summary", response_model=JobStatus, status_code=202, tags=["video"],
             dependencies=[Depends(rate_limit("analyze"))])
def request_summary(video_id: str, body: SummaryRequest, response: Response,
                    session: Session = Depends(get_db)) -> JobStatus:
    _check_video_id(video_id)
    analysis = latest_analysis(session, video_id)
    lang = _resolve_lang(body.language, analysis)
    if session.scalar(select(Summary).where(Summary.analysis_id == analysis.id, Summary.language == lang)):
        response.status_code = 200
        return _completed_status(video_id, analysis.id)
    job = enqueue(session, video_id, "summary", {"analysis_id": analysis.id, "language": lang})
    return job_status(job)


@router.get("/videos/{video_id}/aspects", tags=["video"])
def get_aspects(video_id: str, analysis_id: str | None = None, session: Session = Depends(get_db)) -> dict[str, Any]:
    _check_video_id(video_id)
    analysis = latest_analysis(session, video_id, analysis_id)
    aspects = session.scalars(select(Aspect).where(Aspect.analysis_id == analysis.id).order_by(Aspect.importance.desc()))
    conflicts = session.scalars(select(Conflict).where(Conflict.analysis_id == analysis.id))
    clusters = session.scalars(select(CommentCluster).where(CommentCluster.analysis_id == analysis.id)
                               .order_by(CommentCluster.independent_count.desc()).limit(100))
    return {
        "analysis_id": analysis.id,
        "aspects": [{"name": a.name, "display": a.display_name, "product_key": a.product_key, "origin": a.origin,
                     "community": a.community, "community_sentiment": a.community_sentiment, "reviewer": a.reviewer,
                     "reviewer_stance": a.reviewer_stance, "agreement": a.agreement,
                     "confidence": a.confidence_label, "confidence_basis": a.confidence_basis,
                     "evidence_keys": a.evidence_keys, "synonyms": a.synonyms} for a in aspects],
        "conflicts": [{"aspect": c.aspect_name, "product_key": c.product_key, "type": c.conflict_type,
                       "description": c.description, "side_a": c.side_a, "side_b": c.side_b, "severity": c.severity}
                      for c in conflicts],
        "clusters": [{"key": c.cluster_key, "aspect": c.aspect_name, "product_key": c.product_key,
                      "sentiment": c.sentiment, "size": c.size, "independent_count": c.independent_count,
                      "representative_text": c.representative_text, "cohesion": c.cohesion, "languages": c.languages}
                     for c in clusters],
    }


@router.get("/videos/{video_id}/comments", tags=["video"])
def get_comments(video_id: str, analysis_id: str | None = None, relevant_only: bool = True,
                 sentiment: str | None = Query(None, pattern="^(positive|negative|neutral|mixed)$"),
                 aspect: str | None = Query(None, max_length=64), language: str | None = Query(None, max_length=16),
                 sort: str = Query("score", pattern="^(score|likes|recent)$"),
                 limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                 session: Session = Depends(get_db)) -> dict[str, Any]:
    _check_video_id(video_id)
    analysis = latest_analysis(session, video_id, analysis_id)
    stmt = (select(CommentAnalysis, Comment).join(Comment, Comment.id == CommentAnalysis.comment_id)
            .where(CommentAnalysis.analysis_id == analysis.id))
    if relevant_only:
        stmt = stmt.where(CommentAnalysis.is_relevant.is_(True))
    if language:
        stmt = stmt.where(CommentAnalysis.language == language)
    order = {"score": CommentAnalysis.final_score.desc(), "likes": Comment.like_count.desc(),
             "recent": Comment.published_at.desc()}[sort]
    rows = session.execute(stmt.order_by(order)).all()
    evidence_keys = dict(session.execute(select(Evidence.comment_id, Evidence.key).where(
        Evidence.analysis_id == analysis.id, Evidence.source == "comment")).all())
    items = []
    for ca, c in rows:
        aspects = (ca.features or {}).get("aspects", {})
        if aspect and aspect not in aspects:
            continue
        if sentiment and not ((aspect and aspects.get(aspect, {}).get("label") == sentiment) or
                              (not aspect and ca.overall_sentiment == sentiment)):
            continue
        items.append({
            "comment_id": c.id, "text": c.text, "like_count": c.like_count, "reply_count": c.reply_count,
            "published_at": c.published_at, "is_reply": c.is_reply, "parent_id": c.parent_id,
            "url": comment_url(video_id, c.id), "language": ca.language, "comment_type": ca.comment_type,
            "is_relevant": ca.is_relevant, "is_spam": ca.is_spam, "is_duplicate": ca.is_duplicate,
            "score": ca.final_score, "rank": ca.rank, "experience": ca.experience_label,
            "usage_duration_days": ca.usage_duration_days, "overall_sentiment": ca.overall_sentiment,
            "aspects": aspects, "signals": ca.authenticity_signals, "product_keys": ca.product_keys,
            "evidence_key": evidence_keys.get(c.id),
        })
    return {"analysis_id": analysis.id, "total": len(items), "items": items[offset:offset + limit]}


@router.get("/videos/{video_id}/transcript", tags=["video"])
def get_transcript(video_id: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    _check_video_id(video_id)
    video = session.get(Video, video_id)
    if video is None:
        raise NotFoundError("Video not found.")
    segments = session.scalars(select(TranscriptSegment).where(TranscriptSegment.video_id == video_id)
                               .order_by(TranscriptSegment.segment_index))
    return {"video_id": video_id, "status": video.transcript_status, "provider": video.transcript_provider,
            "language": video.transcript_language, "auto_generated": video.transcript_is_generated,
            "note": video.transcript_note,
            "segments": [{"index": s.segment_index, "start": s.start_time, "end": s.end_time, "text": s.text,
                          "timestamp": format_timestamp(s.start_time), "url": watch_url(video_id, s.start_time)}
                         for s in segments]}


@router.post("/videos/{video_id}/transcript", tags=["video"], dependencies=[Depends(rate_limit("analyze"))])
def upload_transcript(video_id: str, body: TranscriptUpload, session: Session = Depends(get_db),
                      settings: Settings = Depends(settings_dep)) -> dict[str, Any]:
    """Supply a transcript (JSON segments, SRT or VTT) when captions are unavailable. It is stored
    as an external transcript; re-run the analysis with refresh=true to use it."""
    _check_video_id(video_id)
    try:
        segments, lang = parse_uploaded_transcript(body.content, body.format)
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValidationFailedError(f"Could not parse the transcript: {exc}") from exc
    segments = normalise_segments(segments)
    if not segments:
        raise ValidationFailedError("The transcript contains no timed segments.")
    if len(segments) > 20000:
        raise ValidationFailedError("The transcript is too long.")
    folder = Path(settings.data_dir) / "transcripts"
    folder.mkdir(parents=True, exist_ok=True)
    payload = {"language": body.language or lang,
               "segments": [{"start": s.start, "end": s.end, "text": s.text} for s in segments]}
    (folder / f"{video_id}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    video = session.get(Video, video_id)
    if video is not None:
        video.transcript_status = "not_fetched"  # force the next analysis to pick up the upload
        session.commit()
    return {"video_id": video_id, "segments": len(segments), "stored_as": "external",
            "next_step": "POST /api/analyze with refresh=true"}


@router.get("/videos/{video_id}/evidence", tags=["video"])
def get_evidence(video_id: str, analysis_id: str | None = None, keys: str | None = Query(None, max_length=2000),
                 source: str | None = Query(None, pattern="^(transcript|description|comment)$"),
                 aspect: str | None = Query(None, max_length=64),
                 sentiment: str | None = Query(None, pattern="^(positive|negative|neutral|mixed|claim)$"),
                 limit: int = Query(100, ge=1, le=500), session: Session = Depends(get_db)) -> dict[str, Any]:
    _check_video_id(video_id)
    analysis = latest_analysis(session, video_id, analysis_id)
    ctx = load_context(session, analysis.id)
    wanted = [k.strip() for k in keys.split(",")] if keys else None
    items = []
    for key, e in ctx.evidence.items():
        if wanted is not None and key not in wanted:
            continue
        if source and e.source != source:
            continue
        if aspect and not any(a["aspect"] == aspect and (not sentiment or a["sentiment"] == sentiment)
                              for a in e.aspects):
            continue
        items.append(e.to_public())
    items.sort(key=lambda e: (wanted.index(e["key"]) if wanted and e["key"] in wanted else 0))
    return {"analysis_id": analysis.id, "items": items[:limit]}


@router.post("/videos/{video_id}/chat", response_model=ChatResponse, tags=["chat"],
             dependencies=[Depends(rate_limit("chat"))])
def chat(video_id: str, body: ChatRequest, analysis_id: str | None = None, session: Session = Depends(get_db),
         settings: Settings = Depends(settings_dep)) -> ChatResponse:
    _check_video_id(video_id)
    analysis = latest_analysis(session, video_id, analysis_id)
    ctx = load_context(session, analysis.id)
    embedding = (analysis.stats or {}).get("embedding", {})
    if embedding.get("provider") == "hashing":
        embedder = HashingEmbedder()
    else:
        embedder, _fallback = base_embedder(settings)
    result = answer_question(session, ctx, body.question, body.language, settings, embedder)
    return ChatResponse(**result)


@router.get("/videos/{video_id}/metrics", tags=["developer"], dependencies=[Depends(require_admin)])
def get_metrics(video_id: str, analysis_id: str | None = None, session: Session = Depends(get_db)) -> dict[str, Any]:
    """Developer observability: stage timings, counts, cache hits, LLM latency/tokens, config."""
    _check_video_id(video_id)
    analysis = latest_analysis(session, video_id, analysis_id)
    summaries = session.execute(select(Summary.language, Summary.method, Summary.provider, Summary.model,
                                       Summary.generation_ms, Summary.validation)
                                .where(Summary.analysis_id == analysis.id)).all()
    return {"analysis_id": analysis.id, "metrics": analysis.metrics, "config": analysis.config_snapshot,
            "summaries": [dict(r._mapping) for r in summaries],
            "jobs": session.scalar(select(func.count(Job.id)).where(Job.video_id == video_id))}
