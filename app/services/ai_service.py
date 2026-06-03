import asyncio
import json
from datetime import datetime
from typing import Any

import google.generativeai as genai
from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.action_item import ActionItem, ActionItemStatus
from app.models.meeting_insight import InsightType, MeetingInsight
from app.models.transcript import Transcript
from app.utils.logger import logger

# --------------------------------------------------------------------------- #
# Gemini prompt
# --------------------------------------------------------------------------- #

_SYSTEM_PROMPT = """\
You are a meeting analysis assistant. Given a meeting transcript, extract key summary points and action items.

ANTI-HALLUCINATION RULES (strictly enforced):
- Every citation timestamp MUST be copied CHARACTER-FOR-CHARACTER from the transcript provided.
- Do NOT invent, approximate, or paraphrase timestamps.
- If no exact matching timestamp exists for a statement, use an empty citations array.

Output ONLY valid JSON — no markdown fences, no commentary — in this exact structure:
{
  "summary": [
    {"text": "...", "citations": [{"timestamp": "..."}]}
  ],
  "actionItems": [
    {"task": "...", "assignee": "...", "dueDate": "YYYY-MM-DD or empty string", "citations": [{"timestamp": "..."}]}
  ]
}
"""

# --------------------------------------------------------------------------- #
# Internal Pydantic models for Gemini response validation
# --------------------------------------------------------------------------- #


class _Citation(BaseModel):
    timestamp: str


class _SummaryPoint(BaseModel):
    text: str
    citations: list[_Citation] = []


class _ActionItemExtract(BaseModel):
    task: str
    assignee: str
    dueDate: str = ""
    citations: list[_Citation] = []


class _GeminiOutput(BaseModel):
    summary: list[_SummaryPoint] = []
    actionItems: list[_ActionItemExtract] = []


# --------------------------------------------------------------------------- #
# Gemini model singleton
# --------------------------------------------------------------------------- #

_gemini_model: Any = None


def _get_model() -> Any:
    global _gemini_model
    if _gemini_model is None:
        genai.configure(api_key=settings.GEMINI_API_KEY)
        _gemini_model = genai.GenerativeModel(
            model_name="gemini-2.0-flash",
            generation_config={"response_mime_type": "application/json"},
            system_instruction=_SYSTEM_PROMPT,
        )
    return _gemini_model


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _parse_due_date(value: str) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _citations_valid(citations: list[_Citation], valid_ts: set[str]) -> tuple[bool, list[str]]:
    """Returns (all_valid, list_of_bad_timestamps)."""
    bad = [c.timestamp for c in citations if c.timestamp not in valid_ts]
    return (len(bad) == 0, bad)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #


async def generate_insights(db: AsyncSession, meeting_id: int) -> list[MeetingInsight]:
    """Quick summary created on meeting ingest (no LLM call)."""
    result = await db.execute(select(Transcript).where(Transcript.meeting_id == meeting_id))
    transcripts = list(result.scalars().all())

    if not transcripts:
        return []

    speakers = sorted(set(t.speaker for t in transcripts))
    summary = MeetingInsight(
        meeting_id=meeting_id,
        type=InsightType.SUMMARY,
        content=(
            f"Meeting has {len(transcripts)} transcript entries "
            f"from {len(speakers)} speaker(s): {', '.join(speakers)}."
        ),
        citations={"transcript_count": len(transcripts), "speakers": speakers},
    )
    db.add(summary)
    await db.commit()
    await db.refresh(summary)
    return [summary]


async def analyze_meeting(
    db: AsyncSession, meeting_id: int
) -> tuple[list[MeetingInsight], list[ActionItem]]:
    """
    Full Gemini-powered analysis. Replaces all existing insights for the meeting
    and appends new ActionItems derived from the AI output.

    Citation anti-hallucination: any insight whose citations reference a timestamp
    not present in the stored transcript records is logged as a warning and dropped.
    """
    # Load transcripts
    result = await db.execute(
        select(Transcript)
        .where(Transcript.meeting_id == meeting_id)
        .order_by(Transcript.timestamp)
    )
    transcripts = list(result.scalars().all())

    if not transcripts:
        logger.info(
            "analyze_meeting: no transcripts found, skipping",
            extra={"method": "-", "path": f"/meetings/{meeting_id}/analyze", "status": "-"},
        )
        return [], []

    valid_timestamps: set[str] = {t.timestamp for t in transcripts}
    transcript_text = "\n".join(f"[{t.timestamp}] {t.speaker}: {t.text}" for t in transcripts)

    # ------------------------------------------------------------------ #
    # Call Gemini (sync SDK wrapped in thread so we don't block the loop)
    # ------------------------------------------------------------------ #
    model = _get_model()
    user_prompt = f"Analyze this meeting transcript:\n\n{transcript_text}"

    try:
        raw = await asyncio.to_thread(model.generate_content, user_prompt)
        gemini_output = _GeminiOutput.model_validate(json.loads(raw.text))
    except (json.JSONDecodeError, ValidationError) as exc:
        logger.warning(
            f"analyze_meeting: failed to parse Gemini response — {exc}",
            extra={"method": "-", "path": f"/meetings/{meeting_id}/analyze", "status": "-"},
        )
        return [], []

    # ------------------------------------------------------------------ #
    # Replace existing insights with fresh AI-powered ones
    # ------------------------------------------------------------------ #
    await db.execute(delete(MeetingInsight).where(MeetingInsight.meeting_id == meeting_id))

    created_insights: list[MeetingInsight] = []
    created_items: list[ActionItem] = []

    # --- Summary points ---
    for point in gemini_output.summary:
        ok, bad = _citations_valid(point.citations, valid_timestamps)
        if not ok:
            logger.warning(
                f"analyze_meeting: dropping summary point — invalid timestamps {bad!r}: {point.text!r}",
                extra={"method": "-", "path": f"/meetings/{meeting_id}/analyze", "status": "-"},
            )
            continue

        insight = MeetingInsight(
            meeting_id=meeting_id,
            type=InsightType.SUMMARY,
            content=point.text,
            citations=[{"timestamp": c.timestamp} for c in point.citations],
        )
        db.add(insight)
        created_insights.append(insight)

    # --- Action items ---
    for item in gemini_output.actionItems:
        ok, bad = _citations_valid(item.citations, valid_timestamps)
        if not ok:
            logger.warning(
                f"analyze_meeting: dropping action item — invalid timestamps {bad!r}: {item.task!r}",
                extra={"method": "-", "path": f"/meetings/{meeting_id}/analyze", "status": "-"},
            )
            continue

        # Store as MeetingInsight with type ACTION_ITEM (for the insights table)
        insight = MeetingInsight(
            meeting_id=meeting_id,
            type=InsightType.ACTION_ITEM,
            content=item.task,
            citations=[{"timestamp": c.timestamp} for c in item.citations],
        )
        db.add(insight)
        created_insights.append(insight)

        # Also materialise as an ActionItem record
        action_item = ActionItem(
            meeting_id=meeting_id,
            task=item.task,
            assignee=item.assignee,
            status=ActionItemStatus.PENDING,
            due_date=_parse_due_date(item.dueDate),
            created_at=datetime.utcnow(),
        )
        db.add(action_item)
        created_items.append(action_item)

    await db.commit()

    for obj in [*created_insights, *created_items]:
        await db.refresh(obj)

    return created_insights, created_items
