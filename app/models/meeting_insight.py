from __future__ import annotations

import enum
from typing import TYPE_CHECKING, Any

from sqlalchemy import Enum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.database import Base

if TYPE_CHECKING:
    from app.models.meeting import Meeting


class InsightType(str, enum.Enum):
    SUMMARY = "SUMMARY"
    ACTION_ITEM = "ACTION_ITEM"


class MeetingInsight(Base):
    __tablename__ = "meeting_insights"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    meeting_id: Mapped[int] = mapped_column(Integer, ForeignKey("meetings.id"), nullable=False)
    type: Mapped[InsightType] = mapped_column(Enum(InsightType), nullable=False)
    content: Mapped[str] = mapped_column(String, nullable=False)
    citations: Mapped[Any | None] = mapped_column(JSON, nullable=True)

    meeting: Mapped[Meeting] = relationship("Meeting", back_populates="insights")
