from __future__ import annotations

from datetime import datetime, timedelta

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import not_, select

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.action_item import ActionItem, ActionItemStatus
from app.models.reminder_history import ReminderHistory
from app.utils.logger import logger

_scheduler = AsyncIOScheduler()

_LOG_CTX = {"method": "SCHEDULER", "path": "/reminders/check", "status": "-"}

# --------------------------------------------------------------------------- #
# Core job
# --------------------------------------------------------------------------- #


async def _check_overdue_reminders() -> None:
    now = datetime.utcnow()
    cutoff_24h = now - timedelta(hours=24)

    recent_reminded = (
        select(ReminderHistory.id)
        .where(ReminderHistory.action_item_id == ActionItem.id)
        .where(ReminderHistory.sent_at > cutoff_24h)
        .correlate(ActionItem)
        .exists()
    )

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(ActionItem)
            .where(ActionItem.status != ActionItemStatus.COMPLETED)
            .where(ActionItem.due_date.isnot(None))
            .where(ActionItem.due_date < now)
            .where(not_(recent_reminded))
        )
        overdue = result.scalars().all()

        if not overdue:
            logger.info("Reminder check: no overdue items found", extra=_LOG_CTX)
            return

        logger.info(f"Reminder check: {len(overdue)} overdue item(s) to notify", extra=_LOG_CTX)

        for item in overdue:
            due_str = item.due_date.strftime("%Y-%m-%d %H:%M UTC")  # type: ignore[union-attr]
            payload = {
                "content": (
                    f"⚠️ OVERDUE: {item.task} | "
                    f"Assigned: {item.assignee} | "
                    f"Due: {due_str}"
                )
            }

            channel = await _deliver(item.id, payload)
            if channel is None:
                continue  # delivery failed; do not log to history so it retries next cycle

            reminder = ReminderHistory(
                action_item_id=item.id,
                sent_at=datetime.utcnow(),
                channel=channel,
            )
            db.add(reminder)

        await db.commit()


async def _deliver(item_id: int, payload: dict) -> str | None:
    """
    Send the reminder payload.

    Returns the channel name on success, None on failure (so no ReminderHistory
    row is written and the item will be retried on the next scheduler tick).
    """
    if not settings.WEBHOOK_URL:
        logger.info(
            f"[console] action_item_id={item_id} — {payload['content']}",
            extra=_LOG_CTX,
        )
        return "console"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(settings.WEBHOOK_URL, json=payload)
            response.raise_for_status()
        logger.info(
            f"Webhook delivered for action_item_id={item_id} (HTTP {response.status_code})",
            extra=_LOG_CTX,
        )
        return "webhook"
    except httpx.HTTPStatusError as exc:
        logger.warning(
            f"Webhook HTTP error for action_item_id={item_id}: "
            f"{exc.response.status_code} — {exc.response.text[:200]}",
            extra=_LOG_CTX,
        )
    except httpx.RequestError as exc:
        logger.warning(
            f"Webhook request error for action_item_id={item_id}: {exc}",
            extra=_LOG_CTX,
        )
    return None


# --------------------------------------------------------------------------- #
# Scheduler lifecycle
# --------------------------------------------------------------------------- #


def start_scheduler() -> None:
    _scheduler.add_job(
        _check_overdue_reminders,
        trigger="interval",
        minutes=30,
        id="overdue_reminders",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info("Reminder scheduler started (interval: 30 min)", extra=_LOG_CTX)


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Reminder scheduler stopped", extra=_LOG_CTX)
