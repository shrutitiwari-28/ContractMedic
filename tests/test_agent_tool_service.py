from __future__ import annotations

import json
from pathlib import Path

from backend.app.models.agent_models import ToolInvocation
from backend.app.models.agent_state import StepExecutionStatus
from backend.app.services.ai_provider_service import MockAIProvider
from backend.app.services.agent_tool_service import AgentToolExecutionService


def test_inspect_and_detect_mismatches_tools(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8")

    svc = AgentToolExecutionService()
    insp = svc.execute(
        ToolInvocation(
            session_id="sess_63",
            step_id="task_1",
            tool_name="inspect_repository",
            arguments={"repo_path": str(tmp_path)},
        )
    )
    assert insp.success is True
    assert insp.status == StepExecutionStatus.SUCCEEDED
    assert insp.duration_ms >= 0.0

    det = svc.execute(
        ToolInvocation(
            session_id="sess_63",
            step_id="task_2",
            tool_name="detect_mismatches",
            arguments={"contracts": []},
        )
    )
    assert det.success is True
    assert det.output["mismatch_count"] == 0


def test_approval_gated_tool_waits_without_approval_and_unregistered_fails() -> None:
    provider = MockAIProvider({"text": json.dumps({"root_cause": "test"})})
    svc = AgentToolExecutionService(provider=provider)

    waiting = svc.execute(
        ToolInvocation(
            session_id="sess_63",
            step_id="task_7",
            tool_name="apply_approved_patch",
            arguments={"approved": False},
        )
    )
    assert waiting.success is False
    assert waiting.status == StepExecutionStatus.WAITING_FOR_APPROVAL

    missing = svc.execute(
        ToolInvocation(
            session_id="sess_63",
            step_id="task_99",
            tool_name="unknown_tool",
            arguments={},
        )
    )
    assert missing.success is False
    assert missing.status == StepExecutionStatus.FAILED