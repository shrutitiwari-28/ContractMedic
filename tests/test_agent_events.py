from __future__ import annotations

from pathlib import Path

from backend.app.services.agent_event_service import AgentEventService


def test_events_ordered_failure_recorded_and_persisted_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "events.sqlite"
    svc1 = AgentEventService(db_file)

    e1 = svc1.record_event("sess_66", "SESSION_CREATED", "CREATED", "Agent session created")
    e2 = svc1.record_event("sess_66", "PLAN_GENERATED", "READY", "Execution plan generated", step_id="plan_1")
    e3 = svc1.record_failure_event("sess_66", "Mismatch detection failed", step_id="task_3", payload={"code": "ERR_3"})

    svc2 = AgentEventService(db_file)
    events = svc2.get_events("sess_66")
    assert [e["event_id"] for e in events] == [e1.event_id, e2.event_id, e3.event_id]
    assert events[2]["event_type"] == "TASK_FAILED"
    assert events[2]["status"] == "FAILED"

    sse_chunks = list(svc2.stream_sse_frames("sess_66"))
    assert len(sse_chunks) == 3
    assert "event: TASK_FAILED" in sse_chunks[2]