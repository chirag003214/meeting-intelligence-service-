import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import app.models  # noqa: F401 — registers all ORM models with SQLAlchemy metadata
from app.middleware.tracing import TracingMiddleware
from app.routers import action_items, auth, meetings
from app.services.reminder_service import start_scheduler, stop_scheduler

_log = logging.getLogger("meeting_intelligence")


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_scheduler()
    yield
    stop_scheduler()


application = FastAPI(title="Meeting Intelligence Service", version="1.0.0", lifespan=lifespan)
application.add_middleware(TracingMiddleware)
application.include_router(auth.router)
application.include_router(meetings.router)
application.include_router(action_items.router)
application.include_router(action_items.global_router)


@application.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", "unknown")
    return JSONResponse(
        status_code=exc.status_code,
        content={"traceId": trace_id, "success": False, "data": None, "error": exc.detail},
    )


@application.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", "unknown")
    # Build one readable string per failing field, e.g. "body.title: Value error, must not be blank"
    errors = [
        f"{'.'.join(str(loc) for loc in e['loc'])}: {e['msg']}"
        for e in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={"traceId": trace_id, "success": False, "data": None, "error": "; ".join(errors)},
    )


@application.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", "unknown")
    _log.exception(
        "Unhandled exception",
        exc_info=exc,
        extra={"method": request.method, "path": request.url.path, "status": 500},
    )
    return JSONResponse(
        status_code=500,
        content={"traceId": trace_id, "success": False, "data": None, "error": "Internal server error"},
    )


app = application
