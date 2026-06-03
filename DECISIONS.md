# Architecture Decision Records

This document explains the key technology choices made during design and the tradeoffs considered.

---

## 1. FastAPI

**Chosen over:** Flask, Django REST Framework, Litestar

**Why:**
- **Async-native.** FastAPI is built on Starlette and runs on an asyncio event loop. Every database call, Gemini API call, and webhook delivery can be properly awaited without blocking the thread pool.
- **Type-driven validation.** Request bodies, query params, and path params are declared as Pydantic models. FastAPI generates a 422 response automatically for any violation, and the global `RequestValidationError` handler wraps it in the unified envelope.
- **Zero-cost OpenAPI.** Interactive docs at `/docs` come for free from the Pydantic schemas — no separate spec maintenance.
- **Lightweight dependency injection.** The `Depends()` system handles DB sessions, auth, and per-request context cleanly without a heavyweight IoC container.

**Tradeoffs:**
- FastAPI's `BaseHTTPMiddleware` wraps the ASGI body in a way that can interact subtly with streaming responses. This project uses standard JSON responses, so the impact is zero.
- Django's ORM, admin panel, and batteries-included ecosystem are absent. Acceptable because this is a focused API service, not a general web application.

---

## 2. SQLite + SQLAlchemy async

**Chosen over:** PostgreSQL, MySQL

**Why:**
- **Zero infrastructure.** SQLite runs inside the process with no network round-trip, no Docker container, and no connection pool to size. For a portfolio service or single-node deployment this removes a significant operational burden.
- **Full SQL semantics.** SQLAlchemy's async dialect (`aiosqlite`) provides full async query support with the same ORM layer that would be used against PostgreSQL — meaning a migration to Postgres requires only changing `DATABASE_URL`, not rewriting queries.
- **Alembic migrations.** The schema is managed with Alembic so structural changes are version-controlled. The `render_as_batch=True` option handles SQLite's limited `ALTER TABLE` support transparently.

**Tradeoffs:**
- SQLite does not support concurrent writes. Under load with multiple Uvicorn workers, write contention would cause `SQLITE_BUSY` errors. The `--workers 1` guidance in the README reflects this.
- SQLite stores `DATETIME` as text internally; SQLAlchemy handles the serialisation correctly, but date-range queries on large datasets are slower than on a native timestamp column in PostgreSQL.
- **Migration path:** Switching to PostgreSQL means changing `DATABASE_URL` to a `postgresql+asyncpg://` URL and removing `render_as_batch=True` from `alembic/env.py`. No model or query changes are needed.

---

## 3. Google Gemini (`gemini-2.0-flash`)

**Chosen over:** OpenAI GPT-4o, Anthropic Claude, local Llama models

**Why:**
- **Native JSON mode.** Setting `response_mime_type="application/json"` in `generation_config` instructs Gemini to produce only valid JSON. This eliminates the most common failure mode of structured-output extraction: malformed JSON with markdown fences, trailing commas, or mixed prose.
- **`gemini-2.0-flash` speed.** The Flash variant has substantially lower latency than the Pro variant, which matters for a synchronous `/analyze` endpoint that the user is waiting on.
- **System instruction support.** The model accepts a separate `system_instruction` parameter rather than prepending the system prompt to the user turn. This keeps the token accounting clean and makes the anti-hallucination rules more authoritative.
- **Generous free tier.** For a portfolio project, the Gemini API free tier is sufficient without requiring billing setup.

**Tradeoffs:**
- The `google-generativeai` SDK is synchronous. The async workaround (`asyncio.to_thread`) works correctly for the event loop but adds a thread per analysis request. For high concurrency, replacing with the `google-genai` SDK's native async client would be preferable.
- Gemini has no guaranteed SLA on the free tier. Production deployments should add retry logic with exponential backoff around the `generate_content` call.
- The structured output schema is enforced only through prompt instruction and response parsing — not via a JSON Schema constraint sent to the API. Pydantic validation of the response (`_GeminiOutput.model_validate`) is the safety net.

---

## 4. JWT over session-based auth

**Chosen over:** Server-side sessions (Redis/database-backed), API keys, OAuth2

**Why:**
- **Stateless.** No session store is required. The token carries the `user_id` and `email` claims, signed with `SECRET_KEY`. Verification is a local HMAC check with no database round-trip.
- **Matches the async, single-node deployment model.** Session stores require either sticky sessions (load-balancer coupling) or a shared store (Redis). Both add infrastructure that is unnecessary at this scale.
- **Standard tooling.** `python-jose` handles signing and verification. FastAPI's `HTTPBearer` scheme extracts the token from the `Authorization` header with one line.

**Tradeoffs:**
- JWTs cannot be revoked before expiry without maintaining a deny-list (which reintroduces a store). For this service, the 30-minute expiry window is the accepted tradeoff.
- Rotating the `SECRET_KEY` invalidates all outstanding tokens. A production system would use key-ID (`kid`) rotation.
- Passwords are hashed with `bcrypt` directly (no `passlib` intermediary) to avoid the known compatibility issues between `passlib 1.7.4` and `bcrypt ≥ 4.0`.

---

## 5. APScheduler over Celery

**Chosen over:** Celery + Redis, RQ, Dramatiq, cron jobs

**Why:**
- **No broker.** Celery requires a message broker (Redis or RabbitMQ) and a separate worker process. APScheduler's `AsyncIOScheduler` runs inside the FastAPI process on the existing event loop — zero additional infrastructure.
- **Asyncio-native.** Job functions are plain `async def` coroutines. They can `await` the SQLAlchemy session and `httpx` HTTP calls without wrapping in `run_in_executor`.
- **Sufficient for the use-case.** The overdue reminder job runs every 30 minutes and processes a small result set. It does not need Celery's task queue, retry queues, rate-limiting, or distributed worker model.

**Tradeoffs:**
- In a multi-worker Uvicorn deployment, every worker process starts its own `AsyncIOScheduler`. All workers would query for overdue items concurrently and potentially deliver duplicate reminders. The `--workers 1` requirement in the README is the direct consequence of this.
- APScheduler jobs have no built-in retry queue. If the webhook call fails, the item is not written to `ReminderHistory`, so it will be retried on the next 30-minute tick — which is intentional but means at-most-one delivery per tick, not guaranteed delivery.
- **Migration path to Celery:** Replace `start_scheduler` / `stop_scheduler` in `lifespan` with a Celery beat schedule. The job function body in `reminder_service.py` remains unchanged.

---

## 6. `httpx` for webhook delivery

**Chosen over:** `aiohttp`, `requests`, `urllib`

**Why:**
- `httpx` is the async HTTP client already in the dependency tree (it is a test dependency for `httpx.AsyncClient`). Using it for webhook delivery adds zero new packages.
- `httpx.AsyncClient` used as a context manager (`async with`) ensures the connection is closed after each delivery, which is correct for a low-frequency scheduler job.
- Separate exception types (`HTTPStatusError` for 4xx/5xx, `RequestError` for network failures) allow precise log messages without catching a single broad `Exception`.
