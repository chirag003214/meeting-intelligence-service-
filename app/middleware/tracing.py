import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.utils.logger import logger, trace_id_var


class TracingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        trace_id = request.headers.get("X-Trace-ID") or str(uuid.uuid4())
        token = trace_id_var.set(trace_id)
        request.state.trace_id = trace_id

        try:
            response: Response = await call_next(request)
        finally:
            # Always reset the ContextVar — even if call_next raises — to prevent
            # context leakage in the thread/task pool.
            trace_id_var.reset(token)

        response.headers["X-Trace-ID"] = trace_id
        logger.info(
            "request handled",
            extra={"method": request.method, "path": request.url.path, "status": response.status_code},
        )
        return response
