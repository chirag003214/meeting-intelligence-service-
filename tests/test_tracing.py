"""
Tests for TracingMiddleware and TraceFormatter.

Covers:
- UUID4 generation when no X-Trace-ID header is supplied
- Caller-supplied trace ID is echoed back unchanged
- Trace ID flows from request header → request.state → response header → envelope traceId
- Error responses (422, 404) carry the trace ID in both header and envelope
- TraceFormatter embeds the active trace_id_var value in every log line
"""
import logging
import uuid

import pytest

from app.utils.logger import _TraceFormatter, trace_id_var


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _unique_email() -> str:
    return f"user-{uuid.uuid4().hex[:8]}@example.com"

def _reg_payload(email: str | None = None, password: str = "securepassword") -> dict:
    return {"email": email or _unique_email(), "password": password}


# ─────────────────────────────────────────────────────────────────────────────
# Middleware integration tests
# ─────────────────────────────────────────────────────────────────────────────

class TestTracingMiddleware:

    async def test_generates_uuid4_when_no_header_supplied(self, client):
        """Middleware produces a valid UUID4 X-Trace-ID when the request carries none."""
        response = await client.post("/api/auth/register", json=_reg_payload())
        assert "X-Trace-ID" in response.headers
        # Must parse as a valid UUID without raising
        parsed = uuid.UUID(response.headers["X-Trace-ID"])
        assert parsed.version == 4

    async def test_echoes_caller_trace_id(self, client):
        """Middleware reuses the caller's X-Trace-ID rather than generating a new one."""
        custom_id = f"caller-{uuid.uuid4()}"
        response = await client.post(
            "/api/auth/register",
            json=_reg_payload(),
            headers={"X-Trace-ID": custom_id},
        )
        assert response.headers["X-Trace-ID"] == custom_id

    async def test_trace_id_propagates_into_envelope(self, client):
        """The envelope traceId must equal the X-Trace-ID response header — both paths."""
        response = await client.post("/api/auth/register", json=_reg_payload())
        assert response.headers["X-Trace-ID"] == response.json()["traceId"]

    async def test_caller_trace_id_appears_in_envelope(self, client):
        """End-to-end: caller ID → request header → state → envelope body."""
        custom_id = f"e2e-{uuid.uuid4()}"
        response = await client.post(
            "/api/auth/register",
            json=_reg_payload(),
            headers={"X-Trace-ID": custom_id},
        )
        assert response.json()["traceId"] == custom_id

    async def test_trace_id_present_on_422_validation_error(self, client):
        """Validation errors (422) still carry the trace ID in header and envelope."""
        custom_id = f"val-{uuid.uuid4()}"
        response = await client.post(
            "/api/auth/register",
            json={"email": "not-an-email", "password": "short"},
            headers={"X-Trace-ID": custom_id},
        )
        assert response.status_code == 422
        assert response.headers.get("X-Trace-ID") == custom_id
        body = response.json()
        assert body["traceId"] == custom_id
        assert body["success"] is False
        assert body["data"] is None
        assert body["error"] is not None

    async def test_trace_id_present_on_404(self, client):
        """Unknown routes return 404 with trace ID in header and envelope."""
        custom_id = f"miss-{uuid.uuid4()}"
        response = await client.get(
            "/api/does-not-exist",
            headers={"X-Trace-ID": custom_id},
        )
        assert response.status_code == 404
        assert response.headers.get("X-Trace-ID") == custom_id
        body = response.json()
        assert body["traceId"] == custom_id
        assert body["success"] is False

    async def test_trace_id_present_on_401_unauthenticated(self, client):
        """Auth errors also propagate the trace ID correctly."""
        custom_id = f"auth-{uuid.uuid4()}"
        response = await client.get(
            "/api/meetings",
            headers={"X-Trace-ID": custom_id},
        )
        assert response.status_code == 401
        assert response.headers.get("X-Trace-ID") == custom_id
        assert response.json()["traceId"] == custom_id


# ─────────────────────────────────────────────────────────────────────────────
# TraceFormatter unit tests
# ─────────────────────────────────────────────────────────────────────────────

def _make_record(msg: str = "test message") -> logging.LogRecord:
    record = logging.LogRecord(
        name="meeting_intelligence",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg=msg,
        args=(),
        exc_info=None,
    )
    record.method = "GET"
    record.path = "/ping"
    record.status = 200
    return record


class TestTraceFormatter:

    def test_embeds_active_trace_id(self):
        """Formatter reads trace_id_var and embeds it in the formatted log line."""
        formatter = _TraceFormatter()
        sentinel = f"fmt-trace-{uuid.uuid4()}"
        token = trace_id_var.set(sentinel)
        try:
            formatted = formatter.format(_make_record("hello"))
        finally:
            trace_id_var.reset(token)

        assert f"[{sentinel}]" in formatted
        assert "hello" in formatted

    def test_embeds_method_path_status(self):
        """Formatter includes method, path, and status code from the log record extras."""
        formatter = _TraceFormatter()
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg="handled", args=(), exc_info=None,
        )
        record.method = "POST"
        record.path = "/api/meetings"
        record.status = 201

        token = trace_id_var.set("any-trace")
        try:
            formatted = formatter.format(record)
        finally:
            trace_id_var.reset(token)

        assert "[POST]" in formatted
        assert "[/api/meetings]" in formatted
        assert "[201]" in formatted

    def test_falls_back_to_no_trace_when_var_at_default(self):
        """When trace_id_var holds its default value, formatter outputs [no-trace]."""
        formatter = _TraceFormatter()
        # Force the ContextVar to its default by setting it to the literal default
        token = trace_id_var.set("no-trace")
        try:
            formatted = formatter.format(_make_record("background"))
        finally:
            trace_id_var.reset(token)

        assert "[no-trace]" in formatted
        assert "background" in formatted

    def test_different_requests_produce_different_trace_ids(self):
        """Two concurrent-style calls with different trace IDs format independently."""
        formatter = _TraceFormatter()
        id_a, id_b = f"a-{uuid.uuid4()}", f"b-{uuid.uuid4()}"

        token_a = trace_id_var.set(id_a)
        formatted_a = formatter.format(_make_record("first"))
        trace_id_var.reset(token_a)

        token_b = trace_id_var.set(id_b)
        formatted_b = formatter.format(_make_record("second"))
        trace_id_var.reset(token_b)

        assert id_a in formatted_a and id_b not in formatted_a
        assert id_b in formatted_b and id_a not in formatted_b
