from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.api.agent_routes import AgentOrchestratorController
from backend.app.main import app
from backend.app.models.agent_models import AgentPlan, PlanStep
from backend.app.services.agent_context_service import AgentContextService
from backend.app.services.agent_event_service import AgentEventService
from backend.app.services.agent_execution_service import AgentExecutionEngine
from backend.app.services.agent_permission_service import AgentPermissionService
from backend.app.services.agent_resilience_service import AgentResilienceService
from backend.app.services.agent_tool_service import AgentToolExecutionService


def test_rejects_invalid_plan_and_unknown_tool_via_api() -> None:
    client = TestClient(app)
    bad_plan = AgentPlan(
        goal="Invalid tool test",
        steps=[PlanStep(step_id="s1", tool="execute_arbitrary_script", depends_on=[])],
    ).model_dump()

    resp = client.post(
        "/api/agent/start",
        json={"repository_id": "repo_test", "goal": "Run bad tool", "custom_plan": bad_plan},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["invalid_tool"] == "execute_arbitrary_script"


def test_approval_gate_patch_hash_check_and_cancellation_flow(tmp_path: Path) -> None:
    applied_log: list[dict] = []

    def apply_patch_handler(args: dict) -> dict:
        applied_log.append(args)
        return {"application": {"status": "APPLIED"}}

    tool_svc = AgentToolExecutionService(extra_handlers={"apply_approved_patch": apply_patch_handler})
    engine = AgentExecutionEngine(tool_service=tool_svc)
    ctrl = AgentOrchestratorController(
        engine=engine,
        context_service=AgentContextService(tmp_path / "ctx.sqlite"),
        event_service=AgentEventService(tmp_path / "evt.sqlite"),
        resilience_service=AgentResilienceService(),
        permission_service=AgentPermissionService(tmp_path / "perm.sqlite"),
    )

    plan = AgentPlan(
        goal="Inspect and apply approved patch",
        steps=[
            PlanStep(step_id="task_1", tool="inspect_repository", depends_on=[]),
            PlanStep(
                step_id="task_2",
                tool="apply_approved_patch",
                depends_on=["task_1"],
                requires_approval=True,
            ),
        ],
    )

    from backend.app.api.agent_routes import ApproveAgentRequest, CancelAgentRequest, StartAgentRequest

    started = ctrl.start_session(
        StartAgentRequest(
            repository_id="repo_69",
            repo_path=str(tmp_path),
            goal=plan.goal,
            custom_plan=plan.model_dump(),
        )
    )
    sid = started["session"]["session_id"]
    assert started["session"]["state"] == "WAITING_FOR_APPROVAL"
    assert len(applied_log) == 0

    patch_obj = {"patch_id": "PATCH-69", "replacement_snippet": "price: float"}

    resumed = ctrl.approve_and_optionally_resume(
        sid,
        ApproveAgentRequest(
            approval_id="APR-69",
            patch_id="PATCH-69",
            patch_proposal=patch_obj,
            approved_by="shruti_reviewer",
            step_ids=["task_2"],
            resume_after_approval=True,
        ),
    )
    assert resumed["session"]["state"] == "COMPLETED"
    assert len(applied_log) == 1

    # Start a second session and cancel it cleanly
    started2 = ctrl.start_session(
        StartAgentRequest(
            repository_id="repo_69",
            repo_path=str(tmp_path),
            goal=plan.goal,
            custom_plan=plan.model_dump(),
        )
    )
    sid2 = started2["session"]["session_id"]
    cancelled = ctrl.cancel_session(sid2, CancelAgentRequest(reason="User stopped run"))
    assert cancelled["session"]["state"] == "CANCELLED"