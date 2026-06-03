import logging
from contextvars import ContextVar

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="no-trace")


class _TraceFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        trace_id = trace_id_var.get("no-trace")
        method = getattr(record, "method", "-")
        path = getattr(record, "path", "-")
        status = getattr(record, "status", "-")
        timestamp = self.formatTime(record, "%Y-%m-%dT%H:%M:%S")
        return f"[{timestamp}] [{trace_id}] [{method}] [{path}] [{status}] - {record.getMessage()}"


def _build_logger() -> logging.Logger:
    log = logging.getLogger("meeting_intelligence")
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_TraceFormatter())
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    return log


logger = _build_logger()
