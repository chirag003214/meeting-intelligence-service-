# Meeting Intelligence Service

A FastAPI service that ingests meeting transcripts, runs AI-powered analysis via Google Gemini, extracts action items with citation-validated timestamps, and delivers overdue reminders via webhook.

---

## Environment Variables

Copy `.env.example` to `.env` and fill in every value before starting.

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | No | `sqlite+aiosqlite:///./meeting_intelligence.db` | Async SQLAlchemy connection string |
| `SECRET_KEY` | **Yes** | `change-me-in-production` | HMAC key for JWT signing — use a long random string in production |
| `ALGORITHM` | No | `HS256` | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `30` | JWT lifetime in minutes |
| `GEMINI_API_KEY` | Yes (for `/analyze`) | `""` | Google AI Studio API key — obtain from [aistudio.google.com](https://aistudio.google.com) |
| `WEBHOOK_URL` | No | `""` | Discord or Slack incoming webhook URL for overdue reminders; if empty, reminders are logged to stdout |

---

## Install

```bash
# 1. Create and activate a virtual environment (recommended)
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy env file and edit
cp .env.example .env
```

---

## Database Setup

```bash
# Apply all migrations (creates meeting_intelligence.db on first run)
alembic upgrade head
```

---

## Run

```bash
# Development (auto-reload)
uvicorn app.main:app --reload --port 8000

# Production
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

> **Note on workers:** The background reminder scheduler runs inside the process. Use `--workers 1` to avoid multiple scheduler instances sending duplicate reminders. For multi-worker production deployments, move the scheduler to a dedicated worker process.

Interactive docs are available at [http://localhost:8000/docs](http://localhost:8000/docs).

---

## Run Tests

```bash
pip install -r requirements.txt   # includes pytest, pytest-asyncio
pytest -v
```

---

## API Reference

Every response follows the unified envelope:

```json
{
  "traceId": "uuid-v4",
  "success": true,
  "data": {},
  "error": null
}
```

The `X-Trace-ID` request header is echoed in the response. If absent, a UUID4 is generated.

### Authentication

| Method | Path | Auth | Description |
|--------|------|:----:|-------------|
| `POST` | `/api/auth/register` | — | Register a new user (`email`, `password` ≥ 8 chars) |
| `POST` | `/api/auth/login` | — | Login; returns a Bearer JWT in `data.access_token` |

### Meetings

| Method | Path | Auth | Description |
|--------|------|:----:|-------------|
| `POST` | `/api/meetings` | ✓ | Create a meeting; accepts `title`, `participants` (email list), `meeting_date` (ISO 8601), `transcript` (array of `{timestamp, speaker, text}`). Generates a basic summary insight immediately. |
| `GET` | `/api/meetings` | ✓ | List meetings, paginated. Query params: `page` (default 1), `page_size` (default 10, max 100). Response includes `totalCount`, `totalPages`, `currentPage`. |
| `GET` | `/api/meetings/{id}` | ✓ | Fetch a single meeting with full transcript and AI insights. |
| `POST` | `/api/meetings/{id}/analyze` | ✓ | Run Gemini-powered analysis. Replaces existing insights with AI-extracted summary points and action items. Each insight includes `citations` referencing exact transcript timestamps. Requires `GEMINI_API_KEY`. |

### Action Items — Meeting-scoped

| Method | Path | Auth | Description |
|--------|------|:----:|-------------|
| `POST` | `/api/meetings/{id}/action-items` | ✓ | Create a manual action item under a meeting. Fields: `task`, `assignee`, `status` (default `PENDING`), `due_date`. |
| `GET` | `/api/meetings/{id}/action-items` | ✓ | List all action items for a specific meeting. |
| `PATCH` | `/api/meetings/{id}/action-items/{item_id}` | ✓ | Update any field of an action item (`task`, `assignee`, `status`, `due_date`). |

### Action Items — Global

| Method | Path | Auth | Description |
|--------|------|:----:|-------------|
| `POST` | `/api/action-items` | ✓ | Create a standalone action item. `meeting_id` is optional. |
| `GET` | `/api/action-items` | ✓ | List action items owned by the current user. Optional query params: `status`, `assignee`, `meeting_id`. |
| `PATCH` | `/api/action-items/{id}/status` | ✓ | Transition status. Enforces state machine: `PENDING`→`IN_PROGRESS`/`COMPLETED`, `IN_PROGRESS`→`PENDING`/`COMPLETED`. `COMPLETED` is terminal. Returns 422 for invalid transitions. |

### Status Codes

| Code | Meaning |
|------|---------|
| `200` | Success |
| `400` | Business logic error (e.g. duplicate email) |
| `401` | Missing or invalid Bearer token |
| `404` | Resource not found or not owned by caller |
| `422` | Validation error — `error` field contains a human-readable description |
| `503` | External dependency unavailable (e.g. `GEMINI_API_KEY` not set) |
| `500` | Unhandled server error — safe message returned, full trace logged |
