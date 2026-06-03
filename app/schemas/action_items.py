from datetime import datetime
from typing import Optional

from pydantic import BaseModel

from app.models.action_item import ActionItemStatus
from app.schemas.common import NonBlankStr


class CreateActionItemRequest(BaseModel):
    """Used for meeting-nested POST /api/meetings/{id}/action-items."""

    task: NonBlankStr
    assignee: NonBlankStr
    status: ActionItemStatus = ActionItemStatus.PENDING
    due_date: Optional[datetime] = None


class CreateActionItemGlobalRequest(BaseModel):
    """Used for top-level POST /api/action-items (meetingId optional)."""

    task: NonBlankStr
    assignee: NonBlankStr
    due_date: Optional[datetime] = None
    meeting_id: Optional[int] = None


class UpdateActionItemRequest(BaseModel):
    """Full field update for meeting-nested PATCH."""

    status: Optional[ActionItemStatus] = None
    task: Optional[NonBlankStr] = None
    assignee: Optional[NonBlankStr] = None
    due_date: Optional[datetime] = None


class UpdateStatusRequest(BaseModel):
    """Status-only update with transition validation for PATCH /api/action-items/:id/status."""

    status: ActionItemStatus


class ActionItemResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    meeting_id: Optional[int] = None
    user_id: Optional[int] = None
    task: str
    assignee: str
    status: ActionItemStatus
    due_date: Optional[datetime] = None
    created_at: datetime
