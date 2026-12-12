from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from backend.app.services.ai_provider_service import MockAIProvider
from backend.app.services.autonomous_repair_service import (
    execute_approved_repair_workflow,
    propose_repair_workflow,
)
from backend.app.services.repair_history_service import RepairHistoryService


client = TestClient(app)


def test_agent_workflow_without_external_ai_provider() -> None:
    start = client.post(
        "/api/agent/start",
        json={
            "repository_id": "repo_step88_deterministic",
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


def test_invalid_ai_json_falls_back_safely_without_crashing(tmp_path: Path) -> None:
    target = tmp_path / "routes.py"
    target.write_text("def endpoint():\n    return {'count': '1'}\n", encoding="utf-8")

    malformed_provider = MockAIProvider({"text": "not-json-{{{"})
    history = RepairHistoryService(tmp_path / "hist.sqlite")
    finding = {
        "issue_id": "ISSUE-FB-88",
        "issue": "TYPE_MISMATCH",
        "endpoint": "/api/items",
        "target_file": "routes.py",
    }

    result = propose_repair_workflow(tmp_path, finding, malformed_provider, history=history)
    assert isinstance(result, dict)
    assert "patch_proposal" in result


def test_missing_snippet_patch_cannot_silently_succeed(tmp_path: Path) -> None:
    target = tmp_path / "routes.py"
    original = "def endpoint():\n    return {'count': '1'}\n"
    target.write_text(original, encoding="utf-8")

    history = RepairHistoryService(tmp_path / "hist_unsafe.sqlite")
    unsafe_proposal = {
        "patch_id": "PATCH-UNSAFE-88",
        "issue_id": "ISSUE-FB-88",
        "target_file": "routes.py",
        "original_snippet": "THIS_STRING_DOES_NOT_EXIST_IN_FILE",
        "replacement_snippet": "def hacked(): pass",
    }

    outcome = execute_approved_repair_workflow(
        tmp_path,
        finding={"issue_id": "ISSUE-FB-88", "endpoint": "/api/items"},
        patch_proposal=unsafe_proposal,
        approved=True,
        history=history,
    )
    assert target.read_text(encoding="utf-8") == original
    assert outcome.get("stage") != "APPLIED" or outcome.get("applied") is not True