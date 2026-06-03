import math

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.routers.deps import get_current_user
from app.schemas.action_items import ActionItemResponse
from app.schemas.common import APIResponse
from app.schemas.meetings import (
    AnalyzeResponse,
    CreateMeetingRequest,
    InsightResponse,
    MeetingDetailResponse,
    MeetingResponse,
    PaginatedMeetingsResponse,
)
from app.services import ai_service, meeting_service

router = APIRouter(prefix="/api/meetings", tags=["meetings"])


@router.post("")
async def create_meeting(
    request: Request,
    body: CreateMeetingRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id
    meeting = await meeting_service.create_meeting(db, body, current_user.id)
    await ai_service.generate_insights(db, meeting.id)
    full = await meeting_service.get_meeting_by_id(db, meeting.id, current_user.id)
    return APIResponse.ok(trace_id, MeetingDetailResponse.model_validate(full))


@router.get("")
async def list_meetings(
    request: Request,
    page: int = 1,
    page_size: int = 10,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id
    page = max(1, page)
    page_size = max(1, min(100, page_size))

    meetings, total = await meeting_service.list_meetings(db, current_user.id, page, page_size)
    total_pages = max(1, math.ceil(total / page_size))

    return APIResponse.ok(
        trace_id,
        PaginatedMeetingsResponse(
            totalCount=total,
            totalPages=total_pages,
            currentPage=page,
            items=[MeetingResponse.model_validate(m) for m in meetings],
        ),
    )


@router.post("/{meeting_id}/analyze")
async def analyze_meeting(
    request: Request,
    meeting_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id

    if not settings.GEMINI_API_KEY:
        raise HTTPException(status_code=503, detail="Gemini API key not configured")

    meeting = await meeting_service.get_meeting_by_id(db, meeting_id, current_user.id)
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")

    insights, action_items = await ai_service.analyze_meeting(db, meeting_id)

    return APIResponse.ok(
        trace_id,
        AnalyzeResponse(
            insights=[InsightResponse.model_validate(i) for i in insights],
            actionItems=[ActionItemResponse.model_validate(a) for a in action_items],
        ),
    )


@router.get("/{meeting_id}")
async def get_meeting(
    request: Request,
    meeting_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id
    meeting = await meeting_service.get_meeting_by_id(db, meeting_id, current_user.id)
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return APIResponse.ok(trace_id, MeetingDetailResponse.model_validate(meeting))
