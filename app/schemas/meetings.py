from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, EmailStr, field_validator

from app.models.action_item import ActionItemStatus
from app.models.meeting_insight import InsightType
from app.schemas.action_items import ActionItemResponse
from app.schemas.common import NonBlankStr


class TranscriptEntry(BaseModel):
    timestamp: NonBlankStr
    speaker: NonBlankStr
    text: NonBlankStr


class CreateMeetingRequest(BaseModel):
    title: NonBlankStr
    participants: list[EmailStr]
    meeting_date: datetime
    transcript: list[TranscriptEntry]

    @field_validator("participants")
    @classmethod
    def participants_not_empty(cls, v: list) -> list:
        if not v:
            raise ValueError("participants list cannot be empty")
        return v

    @field_validator("transcript")
    @classmethod
    def transcript_not_empty(cls, v: list) -> list:
        if not v:
            raise ValueError("transcript cannot be empty")
        return v


class TranscriptResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    meeting_id: int
    timestamp: str
    speaker: str
    text: str


class InsightResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    meeting_id: int
    type: InsightType
    content: str
    citations: Optional[Any] = None


class MeetingResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    title: str
    meeting_date: datetime
    created_at: datetime
    user_id: int


class MeetingDetailResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    title: str
    meeting_date: datetime
    created_at: datetime
    user_id: int
    transcripts: list[TranscriptResponse] = []
    insights: list[InsightResponse] = []


class PaginatedMeetingsResponse(BaseModel):
    totalCount: int
    totalPages: int
    currentPage: int
    items: list[MeetingResponse]


class AnalyzeResponse(BaseModel):
    insights: list[InsightResponse]
    actionItems: list[ActionItemResponse]
