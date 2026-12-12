from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Set, Tuple


NON_RETRYABLE_ERROR_MARKERS: Tuple[str, ...] = (
    "invalid input",
    "forbidden",
    "unregistered tool",
    "approval required",
    "permissionerror",
    "valueerror",
)


@dataclass
class RetryPolicy:
    max_retries: int = 2
    base_delay_seconds: float = 0.01
    max_delay_seconds: float = 0.5
    backoff_multiplier: float = 2.0


@dataclass
class ResilientCallOutcome:
    success: bool
    result: Any = None
    error: Optional[str] = None
    attempts: int = 1
    timed_out: bool = False
    cancelled: bool = False
    fallback_used: bool = False
    details: Dict[str, Any] = field(default_factory=dict)


class AgentResilienceService:
    def __init__(
        self,
        retry_policy: Optional[RetryPolicy] = None,
        default_session_timeout_seconds: float = 300.0,
    ) -> None:
        self.retry_policy = retry_policy or RetryPolicy()
        self.default_session_timeout_seconds = default_session_timeout_seconds
        self._cancelled_sessions: Set[str] = set()
        self._session_start_times: Dict[str, float] = {}

    def start_session_timer(self, session_id: str, timeout_seconds: Optional[float] = None) -> float:
        now = time.monotonic()
        self._session_start_times[session_id] = now
        return timeout_seconds if timeout_seconds is not None else self.default_session_timeout_seconds

    def request_cancellation(self, session_id: str) -> None:
        self._cancelled_sessions.add(session_id)

    def clear_cancellation(self, session_id: str) -> None:
        self._cancelled_sessions.discard(session_id)

    def is_cancelled(self, session_id: str) -> bool:
        return session_id in self._cancelled_sessions

    def is_session_timed_out(self, session_id: str, timeout_seconds: Optional[float] = None) -> bool:
        start = self._session_start_times.get(session_id)
        if start is None:
            return False
        limit = timeout_seconds if timeout_seconds is not None else self.default_session_timeout_seconds
        return (time.monotonic() - start) > limit

    @staticmethod
    def is_retryable_error(error_message: str) -> bool:
        lower = (error_message or "").lower()
        return not any(marker in lower for marker in NON_RETRYABLE_ERROR_MARKERS)

    def run_with_resilience(
        self,
        session_id: str,
        fn: Callable[[], Any],
        timeout_seconds: Optional[float] = None,
        session_timeout_seconds: Optional[float] = None,
        fallback_fn: Optional[Callable[[], Any]] = None,
        retry_policy: Optional[RetryPolicy] = None,
    ) -> ResilientCallOutcome:
        if self.is_cancelled(session_id):
            return ResilientCallOutcome(
                success=False,
                cancelled=True,
                error=f"Session '{session_id}' was cancelled before task execution.",
            )

        if self.is_session_timed_out(session_id, timeout_seconds=session_timeout_seconds):
            return ResilientCallOutcome(
                success=False,
                timed_out=True,
                error=f"Session '{session_id}' exceeded overall session timeout.",
            )

        policy = retry_policy or self.retry_policy
        tool_limit = timeout_seconds if timeout_seconds is not None else 30.0
        attempts = 0
        last_error = ""

        while True:
            if self.is_cancelled(session_id):
                return ResilientCallOutcome(
                    success=False,
                    cancelled=True,
                    attempts=attempts,
                    error=f"Session '{session_id}' was cancelled.",
                )

            attempts += 1
            call_start = time.monotonic()
            try:
                value = fn()
                elapsed = time.monotonic() - call_start
                if elapsed > tool_limit:
                    last_error = f"Tool execution exceeded timeout ({elapsed:.3f}s > {tool_limit}s)."
                    if fallback_fn is not None:
                        fb_val = fallback_fn()
                        return ResilientCallOutcome(
                            success=True,
                            result=fb_val,
                            attempts=attempts,
                            timed_out=True,
                            fallback_used=True,
                            error=last_error,
                        )
                    return ResilientCallOutcome(
                        success=False,
                        attempts=attempts,
                        timed_out=True,
                        error=last_error,
                    )

                return ResilientCallOutcome(
                    success=True,
                    result=value,
                    attempts=attempts,
                )
            except Exception as exc:
                last_error = str(exc) or exc.__class__.__name__
                can_retry = attempts <= policy.max_retries and self.is_retryable_error(last_error)
                if not can_retry:
                    if fallback_fn is not None:
                        try:
                            fb_val = fallback_fn()
                            return ResilientCallOutcome(
                                success=True,
                                result=fb_val,
                                attempts=attempts,
                                fallback_used=True,
                                error=last_error,
                            )
                        except Exception as fb_exc:
                            last_error = f"{last_error}; fallback failed: {fb_exc}"
                    return ResilientCallOutcome(
                        success=False,
                        attempts=attempts,
                        error=last_error,
                    )

                delay = min(
                    policy.max_delay_seconds,
                    policy.base_delay_seconds * (policy.backoff_multiplier ** (attempts - 1)),
                )
                time.sleep(delay)