from typing import Annotated, Any, Optional

from pydantic import BaseModel, StringConstraints

# Reusable annotated type: strips surrounding whitespace, then rejects empty result.
NonBlankStr = Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]


class APIResponse(BaseModel):
    traceId: str
    success: bool
    data: Optional[Any] = None
    error: Optional[str] = None

    @classmethod
    def ok(cls, trace_id: str, data: Any = None) -> "APIResponse":
        return cls(traceId=trace_id, success=True, data=data)

    @classmethod
    def fail(cls, trace_id: str, error: str) -> "APIResponse":
        return cls(traceId=trace_id, success=False, error=error)
