from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.action_item import ActionItem


class ReminderHistory(Base):
    __tablename__ = "reminder_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    action_item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("action_items.id"), nullable=False
    )
    sent_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    channel: Mapped[str] = mapped_column(String, nullable=False)

    action_item: Mapped[ActionItem] = relationship("ActionItem", back_populates="reminder_history")
