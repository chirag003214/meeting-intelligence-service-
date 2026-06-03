# Testing Guide

This document provides a complete curl-based test matrix covering every endpoint. Run the commands in order — later sections depend on the token and IDs produced earlier.

**Prerequisites:**
```bash
# Terminal 1: Start the server
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# Terminal 2: Run the test commands below
export BASE="http://localhost:8000"
```

---

## 1. Auth Flow

### 1.1 Register

**Valid — new user:**
```bash
curl -s -X POST $BASE/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "alice@example.com", "password": "securepassword"}' | python -m json.tool
```

Expected `200`:
```json
{
  "traceId": "...",
  "success": true,
  "data": {"id": 1, "email": "alice@example.com"},
  "error": null
}
```

**Invalid — duplicate email:**
```bash
curl -s -X POST $BASE/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "alice@example.com", "password": "securepassword"}' | python -m json.tool
```

Expected `400`:
```json
{"traceId": "...", "success": false, "data": null, "error": "Email already registered"}
```

**Invalid — bad email format:**
```bash
curl -s -X POST $BASE/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "not-an-email", "password": "securepassword"}' | python -m json.tool
```

Expected `422`:
```json
{"traceId": "...", "success": false, "data": null, "error": "body.email: value is not a valid email address"}
```

**Invalid — password too short (< 8 chars):**
```bash
curl -s -X POST $BASE/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "bob@example.com", "password": "short"}' | python -m json.tool
```

Expected `422`:
```json
{"traceId": "...", "success": false, "data": null, "error": "body.password: String should have at least 8 characters"}
```

---

### 1.2 Login and Capture Token

```bash
export TOKEN=$(curl -s -X POST $BASE/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "alice@example.com", "password": "securepassword"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['data']['access_token'])")

echo "Token: $TOKEN"
```

**Invalid credentials:**
```bash
curl -s -X POST $BASE/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "alice@example.com", "password": "wrongpassword"}' | python -m json.tool
```

Expected `401`:
```json
{"traceId": "...", "success": false, "data": null, "error": "Invalid credentials"}
```

---

## 2. Meeting CRUD

### 2.1 Create Meeting

**Valid:**
```bash
curl -s -X POST $BASE/api/meetings \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "title": "Sprint 12 Review",
    "participants": ["alice@example.com", "bob@example.com"],
    "meeting_date": "2026-06-03T10:00:00",
    "transcript": [
      {"timestamp": "00:00:30", "speaker": "Alice", "text": "Let us begin the sprint review."},
      {"timestamp": "00:01:15", "speaker": "Bob", "text": "We completed 8 of 10 story points."},
      {"timestamp": "00:02:00", "speaker": "Alice", "text": "Bob needs to finish the auth module by Friday."},
      {"timestamp": "00:03:10", "speaker": "Bob", "text": "Agreed. I will also write the unit tests."}
    ]
  }' | python -m json.tool
```

Capture meeting ID:
```bash
export MEETING_ID=$(curl -s -X POST $BASE/api/meetings \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "title": "Sprint 12 Review",
    "participants": ["alice@example.com"],
    "meeting_date": "2026-06-03T10:00:00",
    "transcript": [
      {"timestamp": "00:00:30", "speaker": "Alice", "text": "Let us begin."},
      {"timestamp": "00:01:15", "speaker": "Bob", "text": "Bob to fix the login bug by Friday."}
    ]
  }' | python -c "import sys,json; print(json.load(sys.stdin)['data']['id'])")
echo "Meeting ID: $MEETING_ID"
```

**Invalid — blank title:**
```bash
curl -s -X POST $BASE/api/meetings \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"title": "   ", "participants": ["a@example.com"], "meeting_date": "2026-06-03T10:00:00", "transcript": [{"timestamp": "00:01", "speaker": "A", "text": "Hi"}]}' \
  | python -m json.tool
```

Expected `422`.

**Invalid — empty participants:**
```bash
curl -s -X POST $BASE/api/meetings \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"title": "T", "participants": [], "meeting_date": "2026-06-03T10:00:00", "transcript": [{"timestamp": "00:01", "speaker": "A", "text": "Hi"}]}' \
  | python -m json.tool
```

Expected `422`:
```json
{"traceId": "...", "success": false, "data": null, "error": "body.participants: participants list cannot be empty"}
```

**Invalid — bad email in participants:**
```bash
curl -s -X POST $BASE/api/meetings \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"title": "T", "participants": ["not-an-email"], "meeting_date": "2026-06-03T10:00:00", "transcript": [{"timestamp": "00:01", "speaker": "A", "text": "Hi"}]}' \
  | python -m json.tool
```

Expected `422`.

**Invalid — blank transcript speaker:**
```bash
curl -s -X POST $BASE/api/meetings \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"title": "T", "participants": ["a@example.com"], "meeting_date": "2026-06-03T10:00:00", "transcript": [{"timestamp": "00:01", "speaker": "", "text": "Hi"}]}' \
  | python -m json.tool
```

Expected `422`.

**Unauthenticated:**
```bash
curl -s -X POST $BASE/api/meetings \
  -H "Content-Type: application/json" \
  -d '{"title": "T", "participants": ["a@example.com"], "meeting_date": "2026-06-03T10:00:00", "transcript": [{"timestamp": "00:01", "speaker": "A", "text": "Hi"}]}' \
  | python -m json.tool
```

Expected `401`.

---

### 2.2 Get Meeting by ID

**Valid:**
```bash
curl -s $BASE/api/meetings/$MEETING_ID \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

Response includes `transcripts` array and `insights` array (the initial summary generated on create).

**Not found:**
```bash
curl -s $BASE/api/meetings/99999 \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

Expected `404`:
```json
{"traceId": "...", "success": false, "data": null, "error": "Meeting not found"}
```

---

### 2.3 List Meetings (Paginated)

```bash
curl -s "$BASE/api/meetings?page=1&page_size=5" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

Expected response shape:
```json
{
  "traceId": "...",
  "success": true,
  "data": {
    "totalCount": 1,
    "totalPages": 1,
    "currentPage": 1,
    "items": [...]
  },
  "error": null
}
```

---

## 3. AI Analysis

### 3.1 Analyze Meeting

Requires `GEMINI_API_KEY` set in `.env`.

```bash
curl -s -X POST $BASE/api/meetings/$MEETING_ID/analyze \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

Expected `200` — `data.insights` contains SUMMARY and ACTION_ITEM entries, each with `citations` referencing exact transcript timestamps. `data.actionItems` contains auto-created `ActionItem` records.

**Without Gemini API key configured:**
```bash
# Unset the key and restart the server, then:
curl -s -X POST $BASE/api/meetings/$MEETING_ID/analyze \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

Expected `503`:
```json
{"traceId": "...", "success": false, "data": null, "error": "Gemini API key not configured"}
```

**Meeting not owned by caller:**
```bash
curl -s -X POST $BASE/api/meetings/99999/analyze \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

Expected `404`.

---

## 4. Action Items — Meeting-scoped

### 4.1 Create Action Item Under Meeting

**Valid:**
```bash
curl -s -X POST $BASE/api/meetings/$MEETING_ID/action-items \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "task": "Write unit tests for auth module",
    "assignee": "Bob",
    "due_date": "2026-06-10T09:00:00"
  }' | python -m json.tool
```

Capture action item ID:
```bash
export ITEM_ID=$(curl -s -X POST $BASE/api/meetings/$MEETING_ID/action-items \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"task": "Deploy to staging", "assignee": "Alice"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['data']['id'])")
echo "Item ID: $ITEM_ID"
```

**Invalid — blank task:**
```bash
curl -s -X POST $BASE/api/meetings/$MEETING_ID/action-items \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"task": "   ", "assignee": "Bob"}' | python -m json.tool
```

Expected `422`.

---

### 4.2 List Action Items for Meeting

```bash
curl -s $BASE/api/meetings/$MEETING_ID/action-items \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

---

### 4.3 Update Action Item (Full Field Update)

```bash
curl -s -X PATCH $BASE/api/meetings/$MEETING_ID/action-items/$ITEM_ID \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"task": "Deploy to staging and smoke test", "assignee": "Alice"}' | python -m json.tool
```

**Invalid — blank assignee:**
```bash
curl -s -X PATCH $BASE/api/meetings/$MEETING_ID/action-items/$ITEM_ID \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"assignee": "  "}' | python -m json.tool
```

Expected `422`.

---

## 5. Action Items — Global / Top-level

### 5.1 Create Standalone Action Item

**Without meeting:**
```bash
export STANDALONE_ID=$(curl -s -X POST $BASE/api/action-items \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "task": "Renew SSL certificate",
    "assignee": "Alice",
    "due_date": "2026-06-01T00:00:00"
  }' | python -c "import sys,json; print(json.load(sys.stdin)['data']['id'])")
echo "Standalone ID: $STANDALONE_ID"
```

**With optional meeting link:**
```bash
curl -s -X POST $BASE/api/action-items \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d "{\"task\": \"Review PR\", \"assignee\": \"Bob\", \"meeting_id\": $MEETING_ID}" | python -m json.tool
```

---

### 5.2 List Action Items With Filters

**All items:**
```bash
curl -s $BASE/api/action-items \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

**Filter by status:**
```bash
curl -s "$BASE/api/action-items?status=PENDING" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

**Filter by assignee:**
```bash
curl -s "$BASE/api/action-items?assignee=Alice" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

**Filter by meeting:**
```bash
curl -s "$BASE/api/action-items?meeting_id=$MEETING_ID" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

**Combined filters:**
```bash
curl -s "$BASE/api/action-items?status=PENDING&assignee=Bob" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
```

---

## 6. Status Transitions

Valid transitions: `PENDING → IN_PROGRESS`, `PENDING → COMPLETED`, `IN_PROGRESS → PENDING`, `IN_PROGRESS → COMPLETED`. `COMPLETED` is terminal.

### 6.1 PENDING → IN_PROGRESS (valid)

```bash
curl -s -X PATCH $BASE/api/action-items/$STANDALONE_ID/status \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"status": "IN_PROGRESS"}' | python -m json.tool
```

Expected `200` with `"status": "IN_PROGRESS"`.

### 6.2 IN_PROGRESS → COMPLETED (valid)

```bash
curl -s -X PATCH $BASE/api/action-items/$STANDALONE_ID/status \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"status": "COMPLETED"}' | python -m json.tool
```

Expected `200` with `"status": "COMPLETED"`.

### 6.3 COMPLETED → IN_PROGRESS (invalid — terminal state)

```bash
curl -s -X PATCH $BASE/api/action-items/$STANDALONE_ID/status \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"status": "IN_PROGRESS"}' | python -m json.tool
```

Expected `422`:
```json
{
  "traceId": "...",
  "success": false,
  "data": null,
  "error": "Status 'COMPLETED' is terminal and cannot be changed"
}
```

### 6.4 Invalid status value

```bash
curl -s -X PATCH $BASE/api/action-items/$STANDALONE_ID/status \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"status": "DONE"}' | python -m json.tool
```

Expected `422` — Pydantic enum validation failure.

---

## 7. Tracing

### 7.1 Verify trace ID echoed from request

```bash
curl -s -X POST $BASE/api/auth/login \
  -H "Content-Type: application/json" \
  -H "X-Trace-ID: my-custom-trace-001" \
  -d '{"email": "alice@example.com", "password": "securepassword"}' \
  -i | grep -E "X-Trace-ID|traceId"
```

Expected: `X-Trace-ID: my-custom-trace-001` in headers and `"traceId": "my-custom-trace-001"` in body.

### 7.2 Verify trace ID generated when absent

```bash
curl -s $BASE/api/meetings \
  -H "Authorization: Bearer $TOKEN" -i | grep "X-Trace-ID"
```

Expected: a UUID4 in the `X-Trace-ID` header that also appears in the response body's `traceId`.

---

## 8. Run the Automated Test Suite

```bash
pytest -v tests/
```

Expected output (all passing):
```
tests/test_tracing.py::TestTracingMiddleware::test_generates_uuid4_when_no_header_supplied PASSED
tests/test_tracing.py::TestTracingMiddleware::test_echoes_caller_trace_id PASSED
tests/test_tracing.py::TestTracingMiddleware::test_trace_id_propagates_into_envelope PASSED
tests/test_tracing.py::TestTracingMiddleware::test_caller_trace_id_appears_in_envelope PASSED
tests/test_tracing.py::TestTracingMiddleware::test_trace_id_present_on_422_validation_error PASSED
tests/test_tracing.py::TestTracingMiddleware::test_trace_id_present_on_404 PASSED
tests/test_tracing.py::TestTracingMiddleware::test_trace_id_present_on_401_unauthenticated PASSED
tests/test_tracing.py::TestTraceFormatter::test_embeds_active_trace_id PASSED
tests/test_tracing.py::TestTraceFormatter::test_embeds_method_path_status PASSED
tests/test_tracing.py::TestTraceFormatter::test_falls_back_to_no_trace_when_var_at_default PASSED
tests/test_tracing.py::TestTraceFormatter::test_different_requests_produce_different_trace_ids PASSED
tests/test_validation.py::TestTranscriptEntry::... PASSED (5 tests)
tests/test_validation.py::TestCreateMeetingRequest::... PASSED (9 tests)
tests/test_validation.py::TestCreateActionItemRequest::... PASSED (3 tests)
tests/test_validation.py::TestCreateActionItemGlobalRequest::... PASSED (2 tests)
tests/test_validation.py::TestUpdateActionItemRequest::... PASSED (4 tests)
tests/test_validation.py::TestRegisterRequest::... PASSED (3 tests)
tests/test_validation.py::TestValidationErrorHTTPEnvelope::... PASSED (5 tests)
```
