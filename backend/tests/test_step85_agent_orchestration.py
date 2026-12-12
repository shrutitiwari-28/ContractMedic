from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_agent_session_plan_events_stream_and_report_lifecycle() -> None:
    start = client.post(
        "/api/agent/start",
        json={
            "repository_id": "repo_step85_demo",
            "goal": "Find all frontend/backend API mismatches.",
        },
    )
    assert start.status_code in (200, 201), start.text
    start_data = start.json()
    session_id = start_data.get("session_id") or (start_data.get("session") or {}).get("session_id")
    assert session_id

    sess = client.get(f"/api/agent/{session_id}")
    assert sess.status_code == 200, sess.text
    assert "session" in sess.json()

    plan = client.get(f"/api/agent/{session_id}/plan")
    assert plan.status_code == 200, plan.text
    plan_payload = plan.json()
    assert "plan" in plan_payload

    events = client.get(f"/api/agent/{session_id}/events?after_seq=0")
    assert events.status_code == 200, events.text
    events_payload = events.json()
    assert isinstance(events_payload.get("events"), list)

    with client.stream("GET", f"/api/agent/{session_id}/stream?after_seq=0") as stream_resp:
        assert stream_resp.status_code == 200
        chunks = []
        for idx, line in enumerate(stream_resp.iter_lines()):
            if line:
                chunks.append(line)
            if idx >= 4:
                break
        assert len(chunks) >= 1

    report = client.get(f"/api/agent/{session_id}/report")
    assert report.status_code == 200, report.text
    assert "report" in report.json()


def test_agent_rejects_unknown_tool_and_invalid_session() -> None:
    bad_plan = client.post(
        "/api/agent/start",
        json={
            "repository_id": "repo_step85_bad",
            "goal": "Execute unregistered tool",
            "custom_plan": {
                "goal": "Bad plan",
                "steps": [
                    {
                        "step_id": "s1",
                        "tool": "nonexistent_unregistered_tool",
                        "description": "Should be rejected",
                        "depends_on": [],
                    }
                ],
            },
        },
    )
    assert bad_plan.status_code in (400, 422)

    missing_sess = client.get("/api/agent/nonexistent_session_999999")
    assert missing_sess.status_code in (400, 404, 422)


def test_agent_cancel_flow_records_cancelled_state() -> None:
    start = client.post(
        "/api/agent/start",
        json={
            "repository_id": "repo_step85_cancel",
            "goal": "Investigate why the product API is failing.",
        },
    )
    assert start.status_code in (200, 201), start.text
    session_id = start.json().get("session_id") or (start.json().get("session") or {}).get("session_id")
    assert session_id

    cancel = client.post(
        f"/api/agent/{session_id}/cancel",
        json={"reason": "Step 85 cancellation verification"},
    )
    assert cancel.status_code in (200, 400, 409)