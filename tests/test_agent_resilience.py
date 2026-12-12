from __future__ import annotations

import time

from backend.app.services.agent_resilience_service import AgentResilienceService, RetryPolicy


def test_retries_transient_error_and_uses_fallback_when_exhausted() -> None:
    svc = AgentResilienceService(retry_policy=RetryPolicy(max_retries=2, base_delay_seconds=0.001))

    flaky_calls = {"count": 0}

    def flaky() -> str:
        flaky_calls["count"] += 1
        if flaky_calls["count"] < 2:
            raise TimeoutError("Temporary provider timeout")
        return "recovered"

    ok = svc.run_with_resilience("sess_67a", flaky)
    assert ok.success is True
    assert ok.attempts == 2
    assert ok.result == "recovered"

    def always_quota_exceeded() -> str:
        raise RuntimeError("AI quota exceeded")

    fb = svc.run_with_resilience(
        "sess_67a",
        always_quota_exceeded,
        fallback_fn=lambda: {"deterministic_mode": True},
    )
    assert fb.success is True
    assert fb.fallback_used is True
    assert fb.result == {"deterministic_mode": True}


def test_timeout_and_cancellation_stop_safely() -> None:
    svc = AgentResilienceService(retry_policy=RetryPolicy(max_retries=1, base_delay_seconds=0.001))

    def slow_fn() -> str:
        time.sleep(0.03)
        return "too_late"

    timed = svc.run_with_resilience("sess_67b", slow_fn, timeout_seconds=0.005)
    assert timed.success is False
    assert timed.timed_out is True

    svc.request_cancellation("sess_67b")
    cancelled = svc.run_with_resilience("sess_67b", lambda: "should_not_run")
    assert cancelled.success is False
    assert cancelled.cancelled is True