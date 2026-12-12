from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.api.agent_routes import (
    AgentOrchestratorController,
    ApproveAgentRequest,
    StartAgentRequest,
    orchestrator_controller,
)
from backend.app.main import app
from backend.app.models.agent_models import AgentPlan, PlanStep
from backend.app.services.agent_context_service import AgentContextService
from backend.app.services.agent_event_service import AgentEventService
from backend.app.services.agent_execution_service import AgentExecutionEngine
from backend.app.services.agent_permission_service import AgentPermissionService
from backend.app.services.agent_resilience_service import AgentResilienceService
from backend.app.services.agent_tool_service import AgentToolExecutionService


def test_full_agent_workflow_pause_approve_verify_report_and_sse(tmp_path: Path) -> None:
    (tmp_path / "backend" / "routes").mkdir(parents=True)
    target = tmp_path / "backend" / "routes" / "orders.py"
    target.write_text("class OrderOut:\n    total: str\n", encoding="utf-8")

    def gen_patch_fn(_args: dict) -> dict:
        return {
            "patch_proposal": {
                "patch_id": "PATCH-ORD-1",
                "target_file": "backend/routes/orders.py",
                "original_snippet": "    total: str",
                "replacement_snippet": "    total: float",
            }
        }

    def apply_patch_fn(args: dict) -> dict:
        proposal = args.get("patch_proposal") or {}
        src = target.read_text(encoding="utf-8")
        updated = src.replace(proposal["original_snippet"], proposal["replacement_snippet"], 1)
        target.write_text(updated, encoding="utf-8")
        return {"application": {"status": "APPLIED", "target_file": "backend/routes/orders.py"}}

    def verify_fn(_args: dict) -> dict:
        content = target.read_text(encoding="utf-8")
        return {"verification": {"status": "VERIFIED", "resolved": "    total: float" in content}}

    tool_svc = AgentToolExecutionService(
        extra_handlers={
            "generate_patch": gen_patch_fn,
            "apply_approved_patch": apply_patch_fn,
            "verify_repair": verify_fn,
        }
    )
    ctrl = AgentOrchestratorController(
        engine=AgentExecutionEngine(tool_service=tool_svc),
        context_service=AgentContextService(tmp_path / "e2e_ctx.sqlite"),
        event_service=AgentEventService(tmp_path / "e2e_evt.sqlite"),
        resilience_service=AgentResilienceService(),
        permission_service=AgentPermissionService(tmp_path / "e2e_perm.sqlite"),
    )

    plan = AgentPlan(
        goal="Inspect orders contract, generate patch, apply after approval, verify, and report",
        steps=[
            PlanStep(step_id="s1_inspect", tool="inspect_repository", depends_on=[]),
            PlanStep(step_id="s2_contracts", tool="extract_contracts", depends_on=["s1_inspect"]),
            PlanStep(step_id="s3_detect", tool="detect_mismatches", depends_on=["s2_contracts"]),
            PlanStep(step_id="s4_patch", tool="generate_patch", depends_on=["s3_detect"]),
            PlanStep(
                step_id="s5_apply",
                tool="apply_approved_patch",
                depends_on=["s4_patch"],
                requires_approval=True,
            ),
            PlanStep(step_id="s6_verify", tool="verify_repair", depends_on=["s5_apply"]),
            PlanStep(step_id="s7_report", tool="generate_report", depends_on=["s6_verify"]),
        ],
    )

    started = ctrl.start_session(
        StartAgentRequest(
            repository_id="repo_shopflow_e2e",
            repo_path=str(tmp_path),
            goal=plan.goal,
            custom_plan=plan.model_dump(),
        )
    )
    sid = started["session"]["session_id"]
    assert started["session"]["state"] == "WAITING_FOR_APPROVAL"
    assert "    total: str" in target.read_text(encoding="utf-8")

    patch_payload = {
        "patch_id": "PATCH-ORD-1",
        "target_file": "backend/routes/orders.py",
        "original_snippet": "    total: str",
        "replacement_snippet": "    total: float",
    }

    completed = ctrl.approve_and_optionally_resume(
        sid,
        ApproveAgentRequest(
            approval_id="APR-ORD-1",
            patch_id="PATCH-ORD-1",
            patch_proposal=patch_payload,
            approved_by="shruti_reviewer",
            step_ids=["s5_apply"],
            resume_after_approval=True,
        ),
    )
    assert completed["session"]["state"] == "COMPLETED"
    assert "    total: float" in target.read_text(encoding="utf-8")
    assert completed["resumed"]["report"]["completed_steps"] == [
        "s1_inspect",
        "s2_contracts",
        "s3_detect",
        "s4_patch",
        "s5_apply",
        "s6_verify",
        "s7_report",
    ]

    events = ctrl.get_events(sid)["events"]
    assert len(events) >= 7

    # Also verify FastAPI router mounts /api/agent/* cleanly
    client = TestClient(app)
    openapi_paths = client.get("/openapi.json").json().get("paths", {})
    for expected in [
        "/api/agent/start",
        "/api/agent/{session_id}",
        "/api/agent/{session_id}/plan",
        "/api/agent/{session_id}/events",
        "/api/agent/{session_id}/stream",
        "/api/agent/{session_id}/approve",
        "/api/agent/{session_id}/cancel",
        "/api/agent/{session_id}/resume",
        "/api/agent/{session_id}/report",
    ]:
        assert expected in openapi_paths, f"Missing route {expected}"
    assert orchestrator_controller is not None