from __future__ import annotations

import pytest

from backend.app.models.agent_models import (
    AgentPlan,
    AgentRequest,
    AgentSession,
    ExecutionEvent,
    FinalAgentResponse,
    PlanStep,
    ToolInvocation,
    ToolResult,
)
from backend.app.models.agent_state import (
    AgentExecutionState,
    InvalidStateTransitionError,
    StepExecutionStatus,
)


def test_session_creation_unique_ids_and_lifecycle_transitions() -> None:
    s1 = AgentSession(repository_id="repo_shopflow", user_request="Inspect and fix mismatches")
    s2 = AgentSession(repository_id="repo_shopflow", user_request="Inspect and fix mismatches")
    assert s1.session_id != s2.session_id
    assert s1.state == AgentExecutionState.CREATED

    s1.transition_to(AgentExecutionState.PLANNING, current_step="plan_init")
    s1.transition_to(AgentExecutionState.READY)
    s1.transition_to(AgentExecutionState.RUNNING, current_step="task_1")
    s1.transition_to(AgentExecutionState.WAITING_FOR_APPROVAL, current_step="task_7")
    s1.transition_to(AgentExecutionState.RUNNING, current_step="task_8")
    s1.transition_to(
        AgentExecutionState.COMPLETED,
        current_step=None,
        summary_updates={"mismatches_found": 3, "patches_applied": 1},
    )
    assert s1.state == AgentExecutionState.COMPLETED
    assert s1.execution_summary["mismatches_found"] == 3


def test_invalid_state_transition_rejected() -> None:
    session = AgentSession(repository_id="repo_1", user_request="Check contracts")
    with pytest.raises(InvalidStateTransitionError):
        session.transition_to(AgentExecutionState.COMPLETED)

    session.transition_to(AgentExecutionState.PLANNING)
    session.transition_to(AgentExecutionState.READY)
    session.transition_to(AgentExecutionState.RUNNING)
    session.transition_to(AgentExecutionState.FAILED)
    with pytest.raises(InvalidStateTransitionError):
        session.transition_to(AgentExecutionState.RUNNING)


def test_models_survive_json_serialization_roundtrip() -> None:
    req = AgentRequest(repository_id="repo_demo", goal="Inspect repo and propose repairs")
    step = PlanStep(step_id="task_1", tool="inspect_repository", depends_on=[])
    plan = AgentPlan(session_id="sess_1", goal=req.goal, steps=[step])
    inv = ToolInvocation(session_id="sess_1", step_id="task_1", tool_name="inspect_repository")
    res = ToolResult(
        invocation_id=inv.invocation_id,
        step_id="task_1",
        tool_name="inspect_repository",
        success=True,
        status=StepExecutionStatus.SUCCEEDED,
        output={"files_scanned": 12},
    )
    evt = ExecutionEvent(
        session_id="sess_1",
        step_id="task_1",
        event_type="STEP_COMPLETED",
        status="SUCCEEDED",
        message="Repository inspection completed",
    )
    session = AgentSession(
        session_id="sess_1",
        repository_id="repo_demo",
        user_request=req.goal,
        plan=plan,
    )
    final = FinalAgentResponse(
        session_id=session.session_id,
        repository_id=session.repository_id,
        final_state=AgentExecutionState.COMPLETED,
        goal=req.goal,
        summary="Completed cleanly",
        completed_steps=["task_1"],
        events=[evt],
    )

    restored_session = AgentSession.model_validate_json(session.model_dump_json())
    restored_final = FinalAgentResponse.model_validate_json(final.model_dump_json())
    assert restored_session.session_id == "sess_1"
    assert restored_session.plan is not None and len(restored_session.plan.steps) == 1
    assert restored_final.events[0].event_id == evt.event_id
    assert res.output["files_scanned"] == 12