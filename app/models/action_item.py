from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.meeting import Meeting
    from app.models.reminder_history import ReminderHistory


class ActionItemStatus(str, enum.Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


# Allowed transitions: COMPLETED is terminal — once done, cannot be re-opened.
VALID_TRANSITIONS: dict[ActionItemStatus, frozenset[ActionItemStatus]] = {
    ActionItemStatus.PENDING: frozenset({ActionItemStatus.IN_PROGRESS, ActionItemStatus.COMPLETED}),
    ActionItemStatus.IN_PROGRESS: frozenset({ActionItemStatus.PENDING, ActionItemStatus.COMPLETED}),
    ActionItemStatus.COMPLETED: frozenset(),
}


class ActionItem(Base):
    __tablename__ = "action_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # nullable so items can exist without a meeting (standalone creation)
    meeting_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("meetings.id"), nullable=True)
    # set for all items so ownership queries don't need a meeting join
    user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    task: Mapped[str] = mapped_column(String, nullable=False)
    assignee: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[ActionItemStatus] = mapped_column(
        Enum(ActionItemStatus), default=ActionItemStatus.PENDING, nullable=False
    )
    due_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    meeting: Mapped[Meeting | None] = relationship("Meeting", back_populates="action_items")
    reminder_history: Mapped[list[ReminderHistory]] = relationship(
        "ReminderHistory", back_populates="action_item"
    )
