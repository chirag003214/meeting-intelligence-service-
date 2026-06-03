from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.action_item import ActionItem
    from app.models.meeting_insight import MeetingInsight
    from app.models.transcript import Transcript
    from app.models.user import User


class Meeting(Base):
    __tablename__ = "meetings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    meeting_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)

    user: Mapped[User] = relationship("User", back_populates="meetings")
    transcripts: Mapped[list[Transcript]] = relationship("Transcript", back_populates="meeting")
    action_items: Mapped[list[ActionItem]] = relationship("ActionItem", back_populates="meeting")
    insights: Mapped[list[MeetingInsight]] = relationship("MeetingInsight", back_populates="meeting")
