from __future__ import annotations

from pathlib import Path

from backend.app.models.agent_models import AgentPlan, AgentRequest, PlanStep
from backend.app.models.agent_state import AgentExecutionState, StepExecutionStatus
from backend.app.services.agent_execution_service import AgentExecutionEngine
from backend.app.services.agent_tool_service import AgentToolExecutionService


def test_dependency_order_and_approval_pause_then_resume(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "app.py").write_text("VALUE = '1'\n", encoding="utf-8")

    order: list[str] = []

    def inspect_fn(args: dict) -> dict:
        order.append("inspect_repository")
        return {"repo_path": args["repo_path"], "inspected": True}

    def apply_fn(args: dict) -> dict:
        order.append("apply_approved_patch")
        return {"application": {"status": "APPLIED"}}

    tool_svc = AgentToolExecutionService(
        extra_handlers={
            "inspect_repository": inspect_fn,
            "apply_approved_patch": apply_fn,
        }
    )
    engine = AgentExecutionEngine(tool_service=tool_svc)

    plan = AgentPlan(
        goal="Inspect and apply approved change",
        steps=[
            PlanStep(step_id="t1", tool="inspect_repository", depends_on=[]),
            PlanStep(step_id="t2", tool="apply_approved_patch", depends_on=["t1"], requires_approval=True),
        ],
    )
    req = AgentRequest(repository_id="repo_64", repo_path=str(tmp_path), goal=plan.goal)

    paused = engine.run_session(req, plan=plan)
    assert paused.session.state == AgentExecutionState.WAITING_FOR_APPROVAL
    assert order == ["inspect_repository"]
    assert paused.session.plan is not None
    assert paused.session.plan.steps[1].status == StepExecutionStatus.WAITING_FOR_APPROVAL

    resumed = engine.resume_with_approval(paused.session, approve_step_ids=["t2"])
    assert resumed.session.state == AgentExecutionState.COMPLETED
    assert order == ["inspect_repository", "apply_approved_patch"]


def test_failed_step_blocks_downstream_without_fake_success(tmp_path: Path) -> None:
    def boom(_args: dict) -> dict:
        raise RuntimeError("Simulated tool failure")

    tool_svc = AgentToolExecutionService(extra_handlers={"inspect_repository": boom})
    engine = AgentExecutionEngine(tool_service=tool_svc)

    plan = AgentPlan(
        goal="Failure propagation test",
        steps=[
            PlanStep(step_id="t1", tool="inspect_repository", depends_on=[]),
            PlanStep(step_id="t2", tool="generate_report", depends_on=["t1"]),
        ],
    )
    req = AgentRequest(repository_id="repo_64", repo_path=str(tmp_path), goal=plan.goal)
    outcome = engine.run_session(req, plan=plan)
    assert outcome.session.state == AgentExecutionState.FAILED
    assert outcome.session.plan is not None
    assert outcome.session.plan.steps[0].status == StepExecutionStatus.FAILED
    assert outcome.session.plan.steps[1].status == StepExecutionStatus.BLOCKED