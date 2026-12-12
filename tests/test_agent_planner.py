from __future__ import annotations

from backend.app.models.agent_models import AgentRequest
from backend.app.services.agent_planner_service import (
    ALLOWED_PLANNER_TOOLS,
    DEFAULT_MAX_PLAN_STEPS,
    build_execution_plan,
)


def test_deterministic_plan_without_ai_has_valid_dependencies() -> None:
    req = AgentRequest(
        repository_id="repo_shopflow",
        goal="Inspect my React and FastAPI repository, identify API mismatches and propose repairs.",
    )
    plan = build_execution_plan(req, provider=None)
    assert plan.goal == req.goal
    assert len(plan.steps) >= 4

    seen_ids = set()
    for step in plan.steps:
        assert step.tool in ALLOWED_PLANNER_TOOLS
        for dep in step.depends_on:
            assert dep in seen_ids, f"Dependency {dep} appeared after {step.step_id}"
        seen_ids.add(step.step_id)


def test_plan_enforces_step_cap_and_approval_flag() -> None:
    req = AgentRequest(
        repository_id="repo_shopflow",
        goal="Inspect repository, fix API mismatches, and verify repairs.",
        max_steps=200,
    )
    plan = build_execution_plan(req, provider=None)
    assert len(plan.steps) <= DEFAULT_MAX_PLAN_STEPS
    approval_steps = [s for s in plan.steps if s.tool in {"request_approval", "apply_approved_patch"}]
    assert approval_steps and all(s.requires_approval for s in approval_steps)