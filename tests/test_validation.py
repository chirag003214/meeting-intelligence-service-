"""
Validation tests — two layers:

1. Pydantic unit tests: schemas reject bad data and strip/normalise valid data.
2. HTTP integration tests: the 422 response is always wrapped in the standard envelope.
"""
import uuid
from datetime import datetime

import pytest
from pydantic import ValidationError

from app.schemas.action_items import (
    CreateActionItemGlobalRequest,
    CreateActionItemRequest,
    UpdateActionItemRequest,
)
from app.schemas.auth import RegisterRequest
from app.schemas.meetings import CreateMeetingRequest, TranscriptEntry


# ─────────────────────────────────────────────────────────────────────────────
# TranscriptEntry
# ─────────────────────────────────────────────────────────────────────────────

class TestTranscriptEntry:

    @pytest.mark.parametrize("timestamp", ["", "  ", "\t"])
    def test_rejects_blank_timestamp(self, timestamp):
        with pytest.raises(ValidationError, match="timestamp"):
            TranscriptEntry(timestamp=timestamp, speaker="Alice", text="Hello")

    @pytest.mark.parametrize("speaker", ["", "   "])
    def test_rejects_blank_speaker(self, speaker):
        with pytest.raises(ValidationError, match="speaker"):
            TranscriptEntry(timestamp="00:10", speaker=speaker, text="Hello")

    @pytest.mark.parametrize("text", ["", "\n"])
    def test_rejects_blank_text(self, text):
        with pytest.raises(ValidationError, match="text"):
            TranscriptEntry(timestamp="00:10", speaker="Alice", text=text)

    def test_strips_whitespace_on_all_fields(self):
        entry = TranscriptEntry(timestamp="  00:10  ", speaker="  Alice  ", text="  Hi  ")
        assert entry.timestamp == "00:10"
        assert entry.speaker == "Alice"
        assert entry.text == "Hi"

    def test_accepts_valid_entry(self):
        entry = TranscriptEntry(timestamp="00:10:30", speaker="Bob", text="Good morning")
        assert entry.speaker == "Bob"


# ─────────────────────────────────────────────────────────────────────────────
# CreateMeetingRequest
# ─────────────────────────────────────────────────────────────────────────────

class TestCreateMeetingRequest:

    _BASE = {
        "participants": ["a@example.com"],
        "meeting_date": datetime.now(),
        "transcript": [{"timestamp": "00:00", "speaker": "A", "text": "Hi"}],
    }

    def test_rejects_blank_title(self):
        with pytest.raises(ValidationError):
            CreateMeetingRequest(title="   ", **self._BASE)

    def test_strips_title(self):
        req = CreateMeetingRequest(title="  Sprint  ", **self._BASE)
        assert req.title == "Sprint"

    def test_rejects_empty_participants_list(self):
        with pytest.raises(ValidationError, match="participants"):
            CreateMeetingRequest(title="T", participants=[], meeting_date=datetime.now(),
                                 transcript=self._BASE["transcript"])

    def test_rejects_invalid_email_in_participants(self):
        with pytest.raises(ValidationError):
            CreateMeetingRequest(title="T", participants=["bad-email"], meeting_date=datetime.now(),
                                 transcript=self._BASE["transcript"])

    def test_rejects_empty_transcript_list(self):
        with pytest.raises(ValidationError, match="transcript"):
            CreateMeetingRequest(title="T", participants=["a@example.com"],
                                 meeting_date=datetime.now(), transcript=[])

    def test_rejects_non_iso8601_date(self):
        with pytest.raises(ValidationError):
            CreateMeetingRequest(title="T", participants=["a@example.com"],
                                 meeting_date="not-a-date",  # type: ignore[arg-type]
                                 transcript=self._BASE["transcript"])

    def test_parses_iso8601_string(self):
        req = CreateMeetingRequest(title="T", participants=["a@example.com"],
                                   meeting_date="2026-06-03T10:00:00",
                                   transcript=self._BASE["transcript"])
        assert req.meeting_date.year == 2026

    def test_valid_full_request(self):
        req = CreateMeetingRequest(
            title="Sprint Review",
            participants=["alice@example.com", "bob@example.com"],
            meeting_date="2026-06-03T10:00:00",
            transcript=[{"timestamp": "00:01", "speaker": "Alice", "text": "Let's begin"}],
        )
        assert req.title == "Sprint Review"
        assert len(req.participants) == 2

    def test_blank_transcript_fields_rejected(self):
        with pytest.raises(ValidationError):
            CreateMeetingRequest(
                title="T", participants=["a@example.com"], meeting_date=datetime.now(),
                transcript=[{"timestamp": "", "speaker": "A", "text": "Hi"}],
            )


# ─────────────────────────────────────────────────────────────────────────────
# ActionItem schemas
# ─────────────────────────────────────────────────────────────────────────────

class TestCreateActionItemRequest:

    @pytest.mark.parametrize("task", ["", "  "])
    def test_rejects_blank_task(self, task):
        with pytest.raises(ValidationError, match="task"):
            CreateActionItemRequest(task=task, assignee="Alice")

    @pytest.mark.parametrize("assignee", ["", "\t"])
    def test_rejects_blank_assignee(self, assignee):
        with pytest.raises(ValidationError, match="assignee"):
            CreateActionItemRequest(task="Fix bug", assignee=assignee)

    def test_strips_whitespace(self):
        req = CreateActionItemRequest(task="  Fix bug  ", assignee="  Alice  ")
        assert req.task == "Fix bug"
        assert req.assignee == "Alice"


class TestCreateActionItemGlobalRequest:

    def test_rejects_blank_task(self):
        with pytest.raises(ValidationError, match="task"):
            CreateActionItemGlobalRequest(task="", assignee="Bob")

    def test_meeting_id_is_optional(self):
        req = CreateActionItemGlobalRequest(task="Write docs", assignee="Carol")
        assert req.meeting_id is None


class TestUpdateActionItemRequest:

    def test_rejects_blank_task_when_explicitly_set(self):
        with pytest.raises(ValidationError, match="task"):
            UpdateActionItemRequest(task="   ")

    def test_rejects_blank_assignee_when_explicitly_set(self):
        with pytest.raises(ValidationError, match="assignee"):
            UpdateActionItemRequest(assignee="")

    def test_allows_none_task(self):
        req = UpdateActionItemRequest(task=None)
        assert req.task is None

    def test_allows_none_assignee(self):
        req = UpdateActionItemRequest(assignee=None)
        assert req.assignee is None

    def test_strips_task_when_valid(self):
        req = UpdateActionItemRequest(task="  Review PR  ")
        assert req.task == "Review PR"


# ─────────────────────────────────────────────────────────────────────────────
# RegisterRequest
# ─────────────────────────────────────────────────────────────────────────────

class TestRegisterRequest:

    def test_rejects_invalid_email(self):
        with pytest.raises(ValidationError):
            RegisterRequest(email="not-an-email", password="securepassword")

    def test_rejects_password_shorter_than_8_chars(self):
        with pytest.raises(ValidationError, match="password"):
            RegisterRequest(email="user@example.com", password="short")

    def test_accepts_exactly_8_char_password(self):
        req = RegisterRequest(email="user@example.com", password="12345678")
        assert req.email == "user@example.com"

    def test_valid_request(self):
        req = RegisterRequest(email="User@EXAMPLE.COM", password="verysecure")
        # EmailStr normalises to lowercase
        assert "@example.com" in req.email


# ─────────────────────────────────────────────────────────────────────────────
# HTTP integration: 422 envelope format
# ─────────────────────────────────────────────────────────────────────────────

class TestValidationErrorHTTPEnvelope:
    """Ensures validation errors return 422 inside the standard envelope."""

    async def test_invalid_email_returns_422_envelope(self, client):
        response = await client.post(
            "/api/auth/register",
            json={"email": "bad", "password": "securepassword"},
        )
        assert response.status_code == 422
        body = response.json()
        assert body["success"] is False
        assert "traceId" in body
        assert body["data"] is None
        assert isinstance(body["error"], str)
        assert len(body["error"]) > 0

    async def test_short_password_returns_422_envelope(self, client):
        response = await client.post(
            "/api/auth/register",
            json={"email": f"u-{uuid.uuid4().hex[:6]}@example.com", "password": "tiny"},
        )
        assert response.status_code == 422
        body = response.json()
        assert body["success"] is False
        assert "password" in body["error"]

    async def test_missing_required_field_returns_422(self, client):
        response = await client.post("/api/auth/login", json={"email": "x@example.com"})
        assert response.status_code == 422
        body = response.json()
        assert body["success"] is False
        assert "password" in body["error"]

    async def test_blank_meeting_title_returns_422(self, client):
        # Register and login first
        email = f"val-{uuid.uuid4().hex[:6]}@example.com"
        await client.post("/api/auth/register", json={"email": email, "password": "securepassword"})
        login_resp = await client.post("/api/auth/login", json={"email": email, "password": "securepassword"})
        token = login_resp.json()["data"]["access_token"]

        response = await client.post(
            "/api/meetings",
            json={
                "title": "   ",
                "participants": ["a@example.com"],
                "meeting_date": "2026-06-03T10:00:00",
                "transcript": [{"timestamp": "00:01", "speaker": "A", "text": "Hi"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 422
        body = response.json()
        assert body["success"] is False
        assert "traceId" in body

    async def test_404_for_nonexistent_resource_returns_envelope(self, client):
        email = f"404u-{uuid.uuid4().hex[:6]}@example.com"
        await client.post("/api/auth/register", json={"email": email, "password": "securepassword"})
        login_resp = await client.post("/api/auth/login", json={"email": email, "password": "securepassword"})
        token = login_resp.json()["data"]["access_token"]

        response = await client.get(
            "/api/meetings/99999",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404
        body = response.json()
        assert body["success"] is False
        assert body["error"] == "Meeting not found"
        assert "traceId" in body
