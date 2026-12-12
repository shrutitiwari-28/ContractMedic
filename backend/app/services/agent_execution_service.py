from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from backend.app.models.agent_models import (
    AgentPlan,
    AgentRequest,
    AgentSession,
    PlanStep,
    ToolInvocation,
    ToolResult,
)
from backend.app.models.agent_state import (
    AgentExecutionState,
    StepExecutionStatus,
)
from backend.app.services.agent_plan_validator import validate_agent_plan
from backend.app.services.agent_planner_service import DEFAULT_MAX_PLAN_STEPS, build_execution_plan
from backend.app.services.agent_tool_service import AgentToolExecutionService


@dataclass
class ExecutionEngineOutcome:
    session: AgentSession
    results: Dict[str, ToolResult] = field(default_factory=dict)
    stopped_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session": self.session.model_dump(),
            "results": {k: v.model_dump() for k, v in self.results.items()},
            "stopped_reason": self.stopped_reason,
        }


class AgentExecutionEngine:
    def __init__(
        self,
        tool_service: Optional[AgentToolExecutionService] = None,
        max_steps: int = DEFAULT_MAX_PLAN_STEPS,
    ) -> None:
        self.tool_service = tool_service or AgentToolExecutionService()
        self.max_steps = max_steps
        self._results_by_session: Dict[str, Dict[str, ToolResult]] = {}

    def _dependencies_met(self, step: PlanStep, step_map: Dict[str, PlanStep]) -> bool:
        return all(
            dep_id in step_map and step_map[dep_id].status == StepExecutionStatus.SUCCEEDED
            for dep_id in step.depends_on
        )

    def _has_failed_dependency(self, step: PlanStep, step_map: Dict[str, PlanStep]) -> bool:
        return any(
            dep_id in step_map
            and step_map[dep_id].status
            in {
                StepExecutionStatus.FAILED,
                StepExecutionStatus.CANCELLED,
                StepExecutionStatus.TIMED_OUT,
            }
            for dep_id in step.depends_on
        )

    def _build_step_arguments(
        self,
        session: AgentSession,
        step: PlanStep,
        shared_context: Dict[str, Any],
    ) -> Dict[str, Any]:
        args: Dict[str, Any] = dict(step.inputs or {})
        args.setdefault("session_id", session.session_id)
        args.setdefault("repository_id", session.repository_id)
        if "repo_path" in shared_context and "repo_path" not in args:
            args["repo_path"] = shared_context["repo_path"]
        if "contracts" in shared_context and "contracts" not in args:
            args["contracts"] = shared_context["contracts"]
        if "mismatches" in shared_context and "mismatches" not in args:
            args["mismatches"] = shared_context["mismatches"]
        if "finding" not in args and shared_context.get("mismatches"):
            args["finding"] = shared_context["mismatches"][0]
        if "patch_proposal" in shared_context and "patch_proposal" not in args:
            args["patch_proposal"] = shared_context["patch_proposal"]
        if "pre_patch_report" in shared_context and "pre_patch_report" not in args:
            args["pre_patch_report"] = shared_context["pre_patch_report"]
        return args

    def _update_shared_context(self, shared_context: Dict[str, Any], result: ToolResult) -> None:
        if not result.success or not isinstance(result.output, dict):
            return
        for key in (
            "repo_path",
            "contracts",
            "mismatches",
            "root_cause",
            "recommendation",
            "patch_proposal",
            "pre_patch_report",
            "verification",
            "report",
        ):
            if key in result.output:
                shared_context[key] = result.output[key]

    def run_session(
        self,
        request: AgentRequest,
        plan: Optional[AgentPlan] = None,
        approved_steps: Optional[Set[str]] = None,
        shared_context: Optional[Dict[str, Any]] = None,
    ) -> ExecutionEngineOutcome:
        approved_set: Set[str] = set(approved_steps or set())
        ctx: Dict[str, Any] = dict(shared_context or {})
        if request.repo_path and "repo_path" not in ctx:
            ctx["repo_path"] = request.repo_path

        session = AgentSession(
            repository_id=request.repository_id,
            user_request=request.goal,
            execution_summary={"shared_context": ctx},
        )
        session.transition_to(AgentExecutionState.PLANNING, current_step="planning")

        active_plan = plan or build_execution_plan(request, max_steps=min(request.max_steps, self.max_steps))
        active_plan.session_id = session.session_id

        validation = validate_agent_plan(active_plan, max_steps=min(request.max_steps, self.max_steps))
        if not validation.valid:
            session.transition_to(
                AgentExecutionState.FAILED,
                current_step="plan_validation",
                summary_updates={"validation_error": validation.reason or "Invalid plan"},
            )
            return ExecutionEngineOutcome(session=session, stopped_reason=validation.reason)

        session.plan = active_plan
        session.transition_to(AgentExecutionState.READY)
        session.transition_to(AgentExecutionState.RUNNING)

        results = self._results_by_session.setdefault(session.session_id, {})
        step_map: Dict[str, PlanStep] = {s.step_id: s for s in active_plan.steps}
        executed_count = 0
        paused_for_approval = False
        stopped_reason: Optional[str] = None

        while executed_count < min(request.max_steps, self.max_steps):
            for step in active_plan.steps:
                if step.status == StepExecutionStatus.PENDING and self._has_failed_dependency(step, step_map):
                    step.status = StepExecutionStatus.BLOCKED

            eligible = [
                s
                for s in active_plan.steps
                if s.status in {StepExecutionStatus.PENDING, StepExecutionStatus.WAITING_FOR_APPROVAL}
                and not self._has_failed_dependency(s, step_map)
                and self._dependencies_met(s, step_map)
            ]
            if not eligible:
                break

            step = eligible[0]
            executed_count += 1
            session.current_plan_step = step.step_id
            step.status = StepExecutionStatus.RUNNING

            is_approved = (step.step_id in approved_set) or bool(step.inputs.get("approved", False))
            step_args = self._build_step_arguments(session, step, ctx)

            invocation = ToolInvocation(
                session_id=session.session_id,
                step_id=step.step_id,
                tool_name=step.tool,
                arguments=step_args,
                approved=is_approved,
            )
            tool_res = self.tool_service.execute(invocation)
            results[step.step_id] = tool_res

            if tool_res.status == StepExecutionStatus.WAITING_FOR_APPROVAL:
                step.status = StepExecutionStatus.WAITING_FOR_APPROVAL
                session.pending_approval_step_id = step.step_id
                paused_for_approval = True
                stopped_reason = f"Approval required for step '{step.step_id}' ({step.tool})."
                break

            if tool_res.success and tool_res.status == StepExecutionStatus.SUCCEEDED:
                step.status = StepExecutionStatus.SUCCEEDED
                self._update_shared_context(ctx, tool_res)
            else:
                step.status = tool_res.status if tool_res.status in {
                    StepExecutionStatus.FAILED,
                    StepExecutionStatus.CANCELLED,
                    StepExecutionStatus.TIMED_OUT,
                } else StepExecutionStatus.FAILED
                stopped_reason = tool_res.error or f"Step '{step.step_id}' failed."
                break

        for step in active_plan.steps:
            if step.status == StepExecutionStatus.PENDING and self._has_failed_dependency(step, step_map):
                step.status = StepExecutionStatus.BLOCKED

        session.execution_summary["shared_context"] = ctx
        session.execution_summary["executed_steps"] = executed_count

        if paused_for_approval:
            session.transition_to(
                AgentExecutionState.WAITING_FOR_APPROVAL,
                current_step=session.pending_approval_step_id,
            )
        elif all(s.status == StepExecutionStatus.SUCCEEDED for s in active_plan.steps):
            session.current_plan_step = None
            session.transition_to(AgentExecutionState.COMPLETED)
        elif any(s.status == StepExecutionStatus.SUCCEEDED for s in active_plan.steps):
            session.transition_to(AgentExecutionState.PARTIALLY_COMPLETED)
        else:
            session.transition_to(AgentExecutionState.FAILED)

        return ExecutionEngineOutcome(session=session, results=results, stopped_reason=stopped_reason)

    def resume_with_approval(
        self,
        session: AgentSession,
        approve_step_ids: Optional[List[str]] = None,
    ) -> ExecutionEngineOutcome:
        if session.plan is None:
            raise ValueError("Session has no plan to resume.")

        approved_set: Set[str] = set(approve_step_ids or [])
        if session.pending_approval_step_id:
            approved_set.add(session.pending_approval_step_id)
            for s in session.plan.steps:
                if s.status == StepExecutionStatus.WAITING_FOR_APPROVAL:
                    approved_set.add(s.step_id)

        session.transition_to(AgentExecutionState.RUNNING)
        session.pending_approval_step_id = None

        ctx = dict(session.execution_summary.get("shared_context") or {})
        results = self._results_by_session.setdefault(session.session_id, {})
        step_map: Dict[str, PlanStep] = {s.step_id: s for s in session.plan.steps}
        paused_for_approval = False
        stopped_reason: Optional[str] = None

        for step in session.plan.steps:
            if step.status == StepExecutionStatus.SUCCEEDED:
                continue
            if self._has_failed_dependency(step, step_map):
                step.status = StepExecutionStatus.BLOCKED
                continue
            if not self._dependencies_met(step, step_map):
                continue

            session.current_plan_step = step.step_id
            step.status = StepExecutionStatus.RUNNING
            is_approved = (step.step_id in approved_set) or bool(step.inputs.get("approved", False))
            step_args = self._build_step_arguments(session, step, ctx)

            invocation = ToolInvocation(
                session_id=session.session_id,
                step_id=step.step_id,
                tool_name=step.tool,
                arguments=step_args,
                approved=is_approved,
            )
            tool_res = self.tool_service.execute(invocation)
            results[step.step_id] = tool_res

            if tool_res.status == StepExecutionStatus.WAITING_FOR_APPROVAL:
                step.status = StepExecutionStatus.WAITING_FOR_APPROVAL
                session.pending_approval_step_id = step.step_id
                paused_for_approval = True
                stopped_reason = f"Approval required for step '{step.step_id}' ({step.tool})."
                break

            if tool_res.success and tool_res.status == StepExecutionStatus.SUCCEEDED:
                step.status = StepExecutionStatus.SUCCEEDED
                self._update_shared_context(ctx, tool_res)
            else:
                step.status = StepExecutionStatus.FAILED
                stopped_reason = tool_res.error or f"Step '{step.step_id}' failed."
                break

        session.execution_summary["shared_context"] = ctx

        if paused_for_approval:
            session.transition_to(
                AgentExecutionState.WAITING_FOR_APPROVAL,
                current_step=session.pending_approval_step_id,
            )
        elif all(s.status == StepExecutionStatus.SUCCEEDED for s in session.plan.steps):
            session.current_plan_step = None
            session.transition_to(AgentExecutionState.COMPLETED)
        elif any(s.status == StepExecutionStatus.SUCCEEDED for s in session.plan.steps):
            session.transition_to(AgentExecutionState.PARTIALLY_COMPLETED)
        else:
            session.transition_to(AgentExecutionState.FAILED)

        return ExecutionEngineOutcome(session=session, results=results, stopped_reason=stopped_reason)