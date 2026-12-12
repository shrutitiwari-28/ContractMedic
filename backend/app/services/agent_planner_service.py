from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from backend.app.models.agent_models import AgentPlan, AgentRequest, PlanStep
from backend.app.models.agent_state import StepExecutionStatus
from backend.app.services.ai_provider_service import AIProvider


DEFAULT_MAX_PLAN_STEPS = 12
ALLOWED_PLANNER_TOOLS = {
    "inspect_repository",
    "extract_contracts",
    "detect_mismatches",
    "analyze_root_causes",
    "propose_repairs",
    "generate_patch",
    "request_approval",
    "apply_approved_patch",
    "verify_repair",
    "generate_report",
}

WORKFLOW_TEMPLATES: Dict[str, List[Dict[str, Any]]] = {
    "inspect_only": [
        {
            "step_id": "task_1",
            "tool": "inspect_repository",
            "description": "Inspect repository structure and source files",
            "depends_on": [],
            "requires_approval": False,
        },
        {
            "step_id": "task_2",
            "tool": "extract_contracts",
            "description": "Extract backend and frontend API contracts",
            "depends_on": ["task_1"],
            "requires_approval": False,
        },
        {
            "step_id": "task_3",
            "tool": "detect_mismatches",
            "description": "Run deterministic contract mismatch detection",
            "depends_on": ["task_2"],
            "requires_approval": False,
        },
        {
            "step_id": "task_4",
            "tool": "generate_report",
            "description": "Generate contract inspection summary report",
            "depends_on": ["task_3"],
            "requires_approval": False,
        },
    ],
    "inspect_and_repair": [
        {
            "step_id": "task_1",
            "tool": "inspect_repository",
            "description": "Inspect repository structure and source files",
            "depends_on": [],
            "requires_approval": False,
        },
        {
            "step_id": "task_2",
            "tool": "extract_contracts",
            "description": "Extract backend and frontend API contracts",
            "depends_on": ["task_1"],
            "requires_approval": False,
        },
        {
            "step_id": "task_3",
            "tool": "detect_mismatches",
            "description": "Run deterministic contract mismatch detection",
            "depends_on": ["task_2"],
            "requires_approval": False,
        },
        {
            "step_id": "task_4",
            "tool": "analyze_root_causes",
            "description": "Analyze root causes of detected mismatches",
            "depends_on": ["task_3"],
            "requires_approval": False,
        },
        {
            "step_id": "task_5",
            "tool": "propose_repairs",
            "description": "Generate repair proposals without modifying files",
            "depends_on": ["task_4"],
            "requires_approval": False,
        },
    ],
    "full_repair_with_verification": [
        {
            "step_id": "task_1",
            "tool": "inspect_repository",
            "description": "Inspect repository structure and source files",
            "depends_on": [],
            "requires_approval": False,
        },
        {
            "step_id": "task_2",
            "tool": "extract_contracts",
            "description": "Extract backend and frontend API contracts",
            "depends_on": ["task_1"],
            "requires_approval": False,
        },
        {
            "step_id": "task_3",
            "tool": "detect_mismatches",
            "description": "Run deterministic contract mismatch detection",
            "depends_on": ["task_2"],
            "requires_approval": False,
        },
        {
            "step_id": "task_4",
            "tool": "analyze_root_causes",
            "description": "Analyze root causes of detected mismatches",
            "depends_on": ["task_3"],
            "requires_approval": False,
        },
        {
            "step_id": "task_5",
            "tool": "generate_patch",
            "description": "Generate targeted code patch proposal",
            "depends_on": ["task_4"],
            "requires_approval": False,
        },
        {
            "step_id": "task_6",
            "tool": "request_approval",
            "description": "Pause for explicit human approval before mutating files",
            "depends_on": ["task_5"],
            "requires_approval": True,
        },
        {
            "step_id": "task_7",
            "tool": "apply_approved_patch",
            "description": "Apply approved patch to repository",
            "depends_on": ["task_6"],
            "requires_approval": True,
        },
        {
            "step_id": "task_8",
            "tool": "verify_repair",
            "description": "Re-inspect repository and verify mismatch resolution",
            "depends_on": ["task_7"],
            "requires_approval": False,
        },
        {
            "step_id": "task_9",
            "tool": "generate_report",
            "description": "Generate final repair and verification report",
            "depends_on": ["task_8"],
            "requires_approval": False,
        },
    ],
}


def select_template_name(goal: str) -> str:
    lower = (goal or "").lower()
    if any(tok in lower for tok in ("apply", "fix", "repair", "patch", "verify")):
        return "full_repair_with_verification"
    if any(tok in lower for tok in ("propose", "root cause", "explain", "recommend")):
        return "inspect_and_repair"
    return "inspect_only"


def _build_steps_from_specs(
    specs: List[Dict[str, Any]],
    max_steps: int,
) -> List[PlanStep]:
    bounded = specs[: max(1, min(max_steps, DEFAULT_MAX_PLAN_STEPS))]
    steps: List[PlanStep] = []
    valid_ids = set()

    for idx, raw in enumerate(bounded, start=1):
        tool = str(raw.get("tool") or "").strip()
        if tool not in ALLOWED_PLANNER_TOOLS:
            continue
        step_id = str(raw.get("step_id") or f"task_{idx}").strip()
        raw_deps = raw.get("depends_on") if isinstance(raw.get("depends_on"), list) else []
        deps = [str(d) for d in raw_deps if str(d) in valid_ids]
        if not deps and idx > 1 and valid_ids:
            deps = [sorted(valid_ids)[-1]]

        requires_approval = bool(raw.get("requires_approval")) or tool in {
            "request_approval",
            "apply_approved_patch",
        }
        steps.append(
            PlanStep(
                step_id=step_id,
                tool=tool,
                description=str(raw.get("description") or f"Execute {tool}"),
                depends_on=deps,
                inputs=dict(raw.get("inputs") or {}),
                requires_approval=requires_approval,
                status=StepExecutionStatus.PENDING,
            )
        )
        valid_ids.add(step_id)

    return steps


def build_execution_plan(
    request: AgentRequest,
    provider: Optional[AIProvider] = None,
    template_name: Optional[str] = None,
    max_steps: Optional[int] = None,
) -> AgentPlan:
    step_cap = max(1, min(max_steps or request.max_steps or DEFAULT_MAX_PLAN_STEPS, DEFAULT_MAX_PLAN_STEPS))
    chosen_template = template_name if template_name in WORKFLOW_TEMPLATES else select_template_name(request.goal)
    base_specs = WORKFLOW_TEMPLATES[chosen_template]
    steps = _build_steps_from_specs(base_specs, step_cap)

    planner_source = "deterministic_template"

    if provider is not None and not request.use_mock_ai:
        try:
            prompt = (
                "Return JSON with a 'steps' list using only tools from "
                f"{sorted(ALLOWED_PLANNER_TOOLS)} for goal: {request.goal}"
            )
            ai_out = provider.generate(prompt=prompt, system_prompt="You are a bounded planner.")
            raw_text = ai_out.get("text") if isinstance(ai_out, dict) else ""
            if isinstance(raw_text, str) and raw_text.strip().startswith("{"):
                parsed = json.loads(raw_text)
                if isinstance(parsed.get("steps"), list) and parsed["steps"]:
                    candidate_steps = _build_steps_from_specs(parsed["steps"], step_cap)
                    if len(candidate_steps) >= 2:
                        steps = candidate_steps
                        planner_source = "ai_enhanced"
        except Exception:
            planner_source = "deterministic_template"

    return AgentPlan(
        goal=request.goal,
        steps=steps,
        metadata={
            "repository_id": request.repository_id,
            "template": chosen_template,
            "planner_source": planner_source,
            "step_cap": step_cap,
        },
    )