from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from backend.app.models.agent_models import AgentPlan, PlanStep
from backend.app.services.agent_planner_service import ALLOWED_PLANNER_TOOLS, DEFAULT_MAX_PLAN_STEPS


FORBIDDEN_TOOLS: Set[str] = {
    "execute_arbitrary_script",
    "run_shell",
    "exec_code",
    "eval_expression",
    "delete_repository",
    "drop_database",
    "bypass_approval",
}

FORBIDDEN_INPUT_KEYS: Set[str] = {
    "shell",
    "command",
    "cmd",
    "script",
    "exec",
    "eval",
    "bypass_approval",
    "force_unapproved",
}

APPROVAL_REQUIRED_TOOLS: Set[str] = {
    "apply_approved_patch",
}


@dataclass
class PlanValidationResult:
    valid: bool
    status: str  # "valid" | "rejected"
    reason: Optional[str] = None
    invalid_tool: Optional[str] = None
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "valid": self.valid,
            "status": self.status,
            "errors": self.errors,
        }
        if self.reason:
            payload["reason"] = self.reason
        if self.invalid_tool:
            payload["invalid_tool"] = self.invalid_tool
        return payload


def _has_cycle(steps: List[PlanStep]) -> bool:
    adj: Dict[str, List[str]] = {s.step_id: [] for s in steps}
    for s in steps:
        for dep in s.depends_on:
            if dep in adj:
                adj[dep].append(s.step_id)

    # 0 = unvisited, 1 = visiting, 2 = visited
    state: Dict[str, int] = {s.step_id: 0 for s in steps}

    def dfs(node_id: str) -> bool:
        state[node_id] = 1
        for nxt in adj.get(node_id, []):
            if state.get(nxt) == 1:
                return True
            if state.get(nxt) == 0 and dfs(nxt):
                return True
        state[node_id] = 2
        return False

    return any(state[s.step_id] == 0 and dfs(s.step_id) for s in steps)


def validate_agent_plan(
    plan: AgentPlan,
    allowed_tools: Optional[Set[str]] = None,
    max_steps: int = DEFAULT_MAX_PLAN_STEPS,
) -> PlanValidationResult:
    permitted = allowed_tools if allowed_tools is not None else ALLOWED_PLANNER_TOOLS
    errors: List[str] = []
    invalid_tool: Optional[str] = None

    if not plan.steps:
        return PlanValidationResult(
            valid=False,
            status="rejected",
            reason="Plan contains no steps.",
            errors=["Plan must include at least one step."],
        )

    if len(plan.steps) > max_steps:
        return PlanValidationResult(
            valid=False,
            status="rejected",
            reason=f"Plan exceeds maximum allowed step limit ({len(plan.steps)} > {max_steps}).",
            errors=[f"Step count {len(plan.steps)} exceeds max_steps={max_steps}."],
        )

    seen_ids: Set[str] = set()
    for step in plan.steps:
        sid = (step.step_id or "").strip()
        if not sid:
            errors.append("Step ID must be a non-empty string.")
        elif sid in seen_ids:
            errors.append(f"Duplicate step_id detected: '{sid}'.")
        else:
            seen_ids.add(sid)

        tool_name = (step.tool or "").strip()
        if tool_name in FORBIDDEN_TOOLS:
            invalid_tool = tool_name
            errors.append(f"Forbidden operation requested: '{tool_name}'.")
        elif tool_name not in permitted:
            if invalid_tool is None:
                invalid_tool = tool_name
            errors.append(f"Unregistered tool requested: '{tool_name}'.")

        if not isinstance(step.inputs, dict):
            errors.append(f"Step '{sid}' inputs must be a dictionary.")
        else:
            bad_keys = sorted(set(step.inputs.keys()) & FORBIDDEN_INPUT_KEYS)
            if bad_keys:
                errors.append(f"Step '{sid}' contains forbidden input keys: {bad_keys}.")

        if tool_name in APPROVAL_REQUIRED_TOOLS and not step.requires_approval:
            errors.append(f"Step '{sid}' using '{tool_name}' must declare requires_approval=True.")

    for step in plan.steps:
        for dep in step.depends_on:
            if dep == step.step_id:
                errors.append(f"Step '{step.step_id}' cannot depend on itself.")
            elif dep not in seen_ids:
                errors.append(f"Step '{step.step_id}' depends on unknown step '{dep}'.")

    if not any("Duplicate step_id" in e or "unknown step" in e or "depend on itself" in e for e in errors):
        if _has_cycle(plan.steps):
            errors.append("Circular dependency detected in execution plan.")

    if errors:
        reason = (
            "Unregistered tool requested."
            if invalid_tool and invalid_tool not in FORBIDDEN_TOOLS
            else errors[0]
        )
        return PlanValidationResult(
            valid=False,
            status="rejected",
            reason=reason,
            invalid_tool=invalid_tool,
            errors=errors,
        )

    return PlanValidationResult(valid=True, status="valid", errors=[])