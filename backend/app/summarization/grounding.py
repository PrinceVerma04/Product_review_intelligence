"""Output validation for LLM-written summaries and chat answers.

A claim survives only if:
* it cites at least one evidence id that exists in this analysis (and was shown to the model);
* every number it states appears in its cited evidence or in the system-computed statistics;
* it contains no secret-looking strings or configured secret values;
* its ``source_type`` matches what it cites (fixed up from the citations when it does not).
Dropped claims are recorded in the validation report so faithfulness can be audited.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.logging import redact
from app.summarization.context import ReportContext

ID_RE = re.compile(r"\b([TCD]\d{1,4})\b")
NUM_RE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)(?![\w.])")
SECRET_RE = re.compile(r"\b(sk-[A-Za-z0-9_\-]{10,}|sk-ant-[A-Za-z0-9_\-]{10,}|AIza[0-9A-Za-z_\-]{20,}|gsk_[A-Za-z0-9]{10,})")
_SECTIONS = ["quick_summary", "key_positives", "key_negatives", "reviewer_perspective", "community_perspective",
             "common_experiences", "conflicts", "aspect_notes"]


@dataclass
class ValidationReport:
    kept: int = 0
    dropped: list[dict] = field(default_factory=list)
    fixed_source_types: int = 0

    def as_dict(self) -> dict:
        return {"kept": self.kept, "dropped": self.dropped, "dropped_count": len(self.dropped),
                "fixed_source_types": self.fixed_source_types}


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM_RE.findall(text or "")}


def _contains_secret(text: str, secrets: list[str]) -> bool:
    if SECRET_RE.search(text or ""):
        return True
    return any(s and s in text for s in secrets)


def _infer_source(ids: list[str]) -> str:
    has_t = any(i.startswith("T") for i in ids)
    has_c = any(i.startswith("C") for i in ids)
    has_d = any(i.startswith("D") for i in ids)
    if has_t and has_c:
        return "combined"
    if has_t:
        return "reviewer"
    if has_c:
        return "community"
    return "product_info" if has_d else "community"


def validate_claim(item: dict, ctx: ReportContext, shown: set[str], allowed_numbers: set[str],
                   secrets: list[str], report: ValidationReport, section: str,
                   known_aspects: set[str]) -> dict | None:
    text = str(item.get("text", "")).strip()
    if not text:
        return None
    raw_ids = item.get("evidence_ids") or []
    if isinstance(raw_ids, str):
        raw_ids = ID_RE.findall(raw_ids)
    ids = [i.strip().strip("[]") for i in raw_ids if isinstance(i, str)]
    ids += ID_RE.findall(text)  # inline citations like "(C12)"
    ids = [i for i in dict.fromkeys(ids) if i in ctx.evidence and (not shown or i in shown)]
    if not ids:
        report.dropped.append({"section": section, "reason": "no_valid_citation", "text": redact(text)[:200]})
        return None
    if _contains_secret(text, secrets):
        report.dropped.append({"section": section, "reason": "secret_like_content", "text": "[redacted]"})
        return None
    cited_text = " ".join(ctx.evidence[i].text for i in ids)
    cited_numbers = _numbers(cited_text) | allowed_numbers | {"0", "1"}
    unsupported = [n for n in _numbers(ID_RE.sub("", text)) if n not in cited_numbers]
    if unsupported:
        report.dropped.append({"section": section, "reason": "unsupported_number", "numbers": unsupported[:5],
                               "text": redact(text)[:200]})
        return None
    out = {"text": ID_RE.sub("", text).replace("()", "").replace("[]", "").strip(" ;,") or text,
           "evidence_ids": ids}
    aspect = str(item.get("aspect") or "").strip().lower().replace(" ", "_")
    out["aspect"] = aspect if aspect in known_aspects else None
    if "source_type" in item:
        declared = item.get("source_type")
        inferred = _infer_source(ids)
        needs = {"reviewer": "T", "community": "C", "product_info": "D"}
        if declared == "combined":
            ok = any(i.startswith("T") for i in ids) and any(i.startswith("C") for i in ids)
        else:
            ok = declared in needs and any(i.startswith(needs[declared]) for i in ids)
        if not ok:
            report.fixed_source_types += 1
            declared = inferred
        out["source_type"] = declared
    report.kept += 1
    return out


def validate_summary(raw: dict, ctx: ReportContext, shown_keys: list[str], allowed_numbers: set[str],
                     secrets: list[str], max_items: int) -> tuple[dict, ValidationReport]:
    report = ValidationReport()
    shown = set(shown_keys)
    known_aspects = {a.name for a in ctx.aspects}
    out: dict = {}
    for section in _SECTIONS:
        items = raw.get(section) or []
        if isinstance(items, dict):
            items = [items]
        if isinstance(items, str):
            items = [{"text": items, "evidence_ids": ID_RE.findall(items)}]
        cleaned = []
        limit = 5 if section == "quick_summary" else max_items
        for item in items[: limit * 2]:
            if isinstance(item, str):
                item = {"text": item, "evidence_ids": ID_RE.findall(item)}
            if not isinstance(item, dict):
                continue
            v = validate_claim(item, ctx, shown, allowed_numbers, secrets, report, section, known_aspects)
            if v:
                cleaned.append(v)
            if len(cleaned) >= limit:
                break
        out[section] = cleaned
    return out, report


def validate_chat_answer(raw: dict, ctx: ReportContext, shown_keys: list[str], secrets: list[str]) -> tuple[dict, bool]:
    answer = str(raw.get("answer", "")).strip()
    ids = [i for i in (raw.get("evidence_ids") or []) if isinstance(i, str)]
    ids += ID_RE.findall(answer)
    shown = set(shown_keys)
    ids = [i for i in dict.fromkeys(ids) if i in ctx.evidence and i in shown]
    if not answer or _contains_secret(answer, secrets):
        return {"answer": "", "evidence_ids": [], "insufficient_evidence": True}, False
    insufficient = bool(raw.get("insufficient_evidence")) or not ids
    return {"answer": answer, "evidence_ids": ids, "insufficient_evidence": insufficient}, True
