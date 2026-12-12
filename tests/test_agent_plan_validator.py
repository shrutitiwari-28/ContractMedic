from __future__ import annotations

from backend.app.models.agent_models import AgentPlan, AgentRequest, PlanStep
from backend.app.services.agent_plan_validator import validate_agent_plan
from backend.app.services.agent_planner_service import build_execution_plan


def test_valid_planner_output_passes_validation() -> None:
    req = AgentRequest(repository_id="repo_shopflow", goal="Inspect repo, fix mismatches, and verify")
    plan = build_execution_plan(req, provider=None)
    result = validate_agent_plan(plan)
    assert result.valid is True
    assert result.status == "valid"
    assert result.errors == []


def test_unregistered_and_forbidden_tools_are_rejected() -> None:
    plan = AgentPlan(
        goal="Run arbitrary script",
        steps=[
            PlanStep(step_id="task_1", tool="execute_arbitrary_script", depends_on=[]),
        ],
    )
    result = validate_agent_plan(plan)
    assert result.valid is False
    assert result.status == "rejected"
    assert result.invalid_tool == "execute_arbitrary_script"


def test_circular_dependencies_are_rejected() -> None:
    plan = AgentPlan(
        goal="Cycle test",
        steps=[
            PlanStep(step_id="task_1", tool="inspect_repository", depends_on=["task_2"]),
            PlanStep(step_id="task_2", tool="extract_contracts", depends_on=["task_1"]),
        ],
    )
    result = validate_agent_plan(plan)
    assert result.valid is False
    assert any("Circular dependency" in err for err in result.errors)


def test_oversized_plan_and_invalid_inputs_are_rejected() -> None:
    oversized = AgentPlan(
        goal="Too many steps",
        steps=[
            PlanStep(step_id=f"task_{i}", tool="inspect_repository", depends_on=[])
            for i in range(1, 6)
        ],
    )
    res_size = validate_agent_plan(oversized, max_steps=3)
    assert res_size.valid is False
    assert any("exceeds" in err for err in res_size.errors)

    bad_input_plan = AgentPlan(
        goal="Forbidden input test",
        steps=[
            PlanStep(
                step_id="task_1",
                tool="inspect_repository",
                inputs={"command": "rm -rf /"},
            ),
        ],
    )
    res_input = validate_agent_plan(bad_input_plan)
    assert res_input.valid is False
    assert any("forbidden input keys" in err for err in res_input.errors)