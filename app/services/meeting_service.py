import math
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.meeting import Meeting
from app.models.transcript import Transcript
from app.schemas.meetings import CreateMeetingRequest


async def create_meeting(db: AsyncSession, request: CreateMeetingRequest, user_id: int) -> Meeting:
    meeting = Meeting(
        title=request.title,
        meeting_date=request.meeting_date,
        created_at=datetime.utcnow(),
        user_id=user_id,
    )
    db.add(meeting)
    await db.flush()

    for entry in request.transcript:
        db.add(
            Transcript(
                meeting_id=meeting.id,
                timestamp=entry.timestamp,
                speaker=entry.speaker,
                text=entry.text,
            )
        )

    await db.commit()
    await db.refresh(meeting)
    return meeting


async def get_meeting_by_id(db: AsyncSession, meeting_id: int, user_id: int) -> Meeting | None:
    result = await db.execute(
        select(Meeting)
        .options(selectinload(Meeting.transcripts), selectinload(Meeting.insights))
        .where(Meeting.id == meeting_id, Meeting.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def list_meetings(
    db: AsyncSession, user_id: int, page: int, page_size: int
) -> tuple[list[Meeting], int]:
    total_result = await db.execute(
        select(func.count(Meeting.id)).where(Meeting.user_id == user_id)
    )
    total = total_result.scalar_one()

    result = await db.execute(
        select(Meeting)
        .where(Meeting.user_id == user_id)
        .order_by(Meeting.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(result.scalars().all()), total
