from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.action_item import ActionItem, ActionItemStatus, VALID_TRANSITIONS
from app.models.meeting import Meeting
from app.models.user import User
from app.routers.deps import get_current_user
from app.schemas.action_items import (
    ActionItemResponse,
    CreateActionItemGlobalRequest,
    CreateActionItemRequest,
    UpdateActionItemRequest,
    UpdateStatusRequest,
)
from app.schemas.common import APIResponse

# ── meeting-nested routes (/api/meetings/{id}/action-items) ─────────────────
router = APIRouter(prefix="/api/meetings", tags=["action_items"])

# ── top-level routes (/api/action-items) ─────────────────────────────────────
global_router = APIRouter(prefix="/api/action-items", tags=["action_items"])


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #


async def _get_owned_meeting(db: AsyncSession, meeting_id: int, user_id: int) -> Meeting:
    result = await db.execute(
        select(Meeting).where(Meeting.id == meeting_id, Meeting.user_id == user_id)
    )
    meeting = result.scalar_one_or_none()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return meeting


async def _get_owned_item(db: AsyncSession, item_id: int, current_user_id: int) -> ActionItem:
    """Fetch an action item, verifying ownership via user_id or linked meeting."""
    result = await db.execute(
        select(ActionItem)
        .outerjoin(Meeting, ActionItem.meeting_id == Meeting.id)
        .where(ActionItem.id == item_id)
        .where(
            or_(
                ActionItem.user_id == current_user_id,
                Meeting.user_id == current_user_id,
            )
        )
    )
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Action item not found")
    return item


# --------------------------------------------------------------------------- #
# Meeting-nested endpoints
# --------------------------------------------------------------------------- #


@router.post("/{meeting_id}/action-items")
async def create_nested_action_item(
    request: Request,
    meeting_id: int,
    body: CreateActionItemRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id
    await _get_owned_meeting(db, meeting_id, current_user.id)

    item = ActionItem(
        meeting_id=meeting_id,
        user_id=current_user.id,
        task=body.task,
        assignee=body.assignee,
        status=body.status,
        due_date=body.due_date,
        created_at=datetime.utcnow(),
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return APIResponse.ok(trace_id, ActionItemResponse.model_validate(item))


@router.get("/{meeting_id}/action-items")
async def list_nested_action_items(
    request: Request,
    meeting_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id
    await _get_owned_meeting(db, meeting_id, current_user.id)

    result = await db.execute(select(ActionItem).where(ActionItem.meeting_id == meeting_id))
    items = result.scalars().all()
    return APIResponse.ok(trace_id, [ActionItemResponse.model_validate(i) for i in items])


@router.patch("/{meeting_id}/action-items/{item_id}")
async def update_nested_action_item(
    request: Request,
    meeting_id: int,
    item_id: int,
    body: UpdateActionItemRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id
    await _get_owned_meeting(db, meeting_id, current_user.id)

    result = await db.execute(
        select(ActionItem).where(ActionItem.id == item_id, ActionItem.meeting_id == meeting_id)
    )
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Action item not found")

    for field, value in body.model_dump(exclude_none=True).items():
        setattr(item, field, value)

    await db.commit()
    await db.refresh(item)
    return APIResponse.ok(trace_id, ActionItemResponse.model_validate(item))


# --------------------------------------------------------------------------- #
# Top-level endpoints
# --------------------------------------------------------------------------- #


@global_router.post("")
async def create_action_item(
    request: Request,
    body: CreateActionItemGlobalRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id

    if body.meeting_id is not None:
        await _get_owned_meeting(db, body.meeting_id, current_user.id)

    item = ActionItem(
        meeting_id=body.meeting_id,
        user_id=current_user.id,
        task=body.task,
        assignee=body.assignee,
        status=ActionItemStatus.PENDING,
        due_date=body.due_date,
        created_at=datetime.utcnow(),
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return APIResponse.ok(trace_id, ActionItemResponse.model_validate(item))


@global_router.get("")
async def list_action_items(
    request: Request,
    status: Optional[ActionItemStatus] = None,
    assignee: Optional[str] = None,
    meeting_id: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id

    stmt = (
        select(ActionItem)
        .outerjoin(Meeting, ActionItem.meeting_id == Meeting.id)
        .where(
            or_(
                ActionItem.user_id == current_user.id,
                Meeting.user_id == current_user.id,
            )
        )
    )

    if status is not None:
        stmt = stmt.where(ActionItem.status == status)
    if assignee is not None:
        stmt = stmt.where(ActionItem.assignee == assignee)
    if meeting_id is not None:
        stmt = stmt.where(ActionItem.meeting_id == meeting_id)

    result = await db.execute(stmt.order_by(ActionItem.created_at.desc()))
    items = result.scalars().all()
    return APIResponse.ok(trace_id, [ActionItemResponse.model_validate(i) for i in items])


@global_router.patch("/{item_id}/status")
async def update_action_item_status(
    request: Request,
    item_id: int,
    body: UpdateStatusRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> APIResponse:
    trace_id = request.state.trace_id
    item = await _get_owned_item(db, item_id, current_user.id)

    allowed = VALID_TRANSITIONS[item.status]
    if body.status not in allowed:
        if not allowed:
            raise HTTPException(
                status_code=422,
                detail=f"Status '{item.status}' is terminal and cannot be changed",
            )
        raise HTTPException(
            status_code=422,
            detail=(
                f"Invalid transition {item.status} → {body.status}. "
                f"Allowed: {[s.value for s in allowed]}"
            ),
        )

    item.status = body.status
    await db.commit()
    await db.refresh(item)
    return APIResponse.ok(trace_id, ActionItemResponse.model_validate(item))
