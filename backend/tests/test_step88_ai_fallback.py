from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from backend.app.services.ai_provider_service import MockAIProvider
from backend.app.services.autonomous_repair_service import propose_repair_workflow
from backend.app.services.repair_history_service import RepairHistoryService


client = TestClient(app)


def test_agent_workflow_works_without_external_ai_provider() -> None:
    start = client.post(
        "/api/agent/start",
        json={
            "repository_id": "repo_step88_no_ai",
            "goal": "Find all frontend/backend API mismatches.",
        },
    )
    assert start.status_code in (200, 201), start.text
    body = start.json()
    session_id = body.get("session_id") or (body.get("session") or {}).get("session_id")
    assert session_id

    rep = client.get(f"/api/agent/{session_id}/report")
    assert rep.status_code == 200, rep.text
    assert "report" in rep.json()


def test_propose_repair_fallback_on_invalid_json_ai_response(tmp_path: Path) -> None:
    target = tmp_path / "routes.py"
    target.write_text("def endpoint():\n    return {'count': '1'}\n", encoding="utf-8")

    malformed_provider = MockAIProvider({"text": "{not valid json at all!!!"})
    history = RepairHistoryService(tmp_path / "hist.sqlite")
    finding = {
        "issue_id": "ISSUE-FB-01",
        "issue": "TYPE_MISMATCH",
        "endpoint": "/api/items",
        "target_file": "routes.py",
    }

    result = propose_repair_workflow(tmp_path, finding, malformed_provider, history=history)
    assert isinstance(result, dict)
    assert "patch_proposal" in result