"""Error taxonomy.

Two families matter to callers. An ``InvalidRequest`` will fail the same way
every time, so it is never retried. A ``TransientFailure`` may succeed on a
later attempt, so the caller retries it a bounded number of times.
"""

from __future__ import annotations


class AgentError(Exception):
    """Base class. ``code`` is a stable reason code that is safe to log."""

    code = "ERROR"

    def __init__(self, message: str = "", *, code: str | None = None) -> None:
        if code:
            self.code = code
        super().__init__(message or self.code)


class InvalidRequest(AgentError):
    code = "INVALID_REQUEST"


class TransientFailure(AgentError):
    code = "TRANSIENT_FAILURE"


class AccessDenied(InvalidRequest):
    code = "ACCESS_DENIED"


class NotFound(InvalidRequest):
    code = "NOT_FOUND"


class BudgetExceeded(AgentError):
    """A run hit one of its caps (steps, retries, tokens, time or spend)."""

    code = "BUDGET_EXCEEDED"


class MalformedOutput(AgentError):
    """The model did not produce output that satisfies the output contract."""

    code = "MALFORMED_OUTPUT"


class ExecutionRefused(AgentError):
    """The executor refused to apply an effect. ``code`` says why."""

    code = "EXECUTION_REFUSED"
