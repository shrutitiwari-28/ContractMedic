from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from backend.app.models.agent_state import (
    AgentExecutionState,
    StepExecutionStatus,
    validate_state_transition,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class AgentRequest(BaseModel):
    request_id: str = Field(default_factory=lambda: _new_id("req"))
    repository_id: str
    repo_path: Optional[str] = None
    goal: str
    auto_approve_safe_reads: bool = True
    use_mock_ai: bool = False
    max_steps: int = 20
    metadata: Dict[str, Any] = Field(default_factory=dict)


class PlanStep(BaseModel):
    step_id: str
    tool: str
    description: str = ""
    depends_on: List[str] = Field(default_factory=list)
    inputs: Dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    timeout_seconds: float = 30.0
    status: StepExecutionStatus = StepExecutionStatus.PENDING


class AgentPlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: _new_id("plan"))
    session_id: Optional[str] = None
    goal: str
    steps: List[PlanStep] = Field(default_factory=list)
    created_at: str = Field(default_factory=_utc_now_iso)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ToolInvocation(BaseModel):
    invocation_id: str = Field(default_factory=lambda: _new_id("inv"))
    session_id: str
    step_id: str
    tool_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    approved: bool = False
    actor: str = "agent_orchestrator"
    timestamp: str = Field(default_factory=_utc_now_iso)


class ToolResult(BaseModel):
    invocation_id: str
    step_id: str
    tool_name: str
    success: bool
    status: StepExecutionStatus
    output: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    duration_ms: float = 0.0
    completed_at: str = Field(default_factory=_utc_now_iso)


class ExecutionEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: _new_id("evt"))
    session_id: str
    step_id: Optional[str] = None
    event_type: str
    status: str
    message: str
    output_ref: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=_utc_now_iso)


class AgentSession(BaseModel):
    session_id: str = Field(default_factory=lambda: _new_id("sess"))
    repository_id: str
    user_request: str
    state: AgentExecutionState = AgentExecutionState.CREATED
    created_at: str = Field(default_factory=_utc_now_iso)
    updated_at: str = Field(default_factory=_utc_now_iso)
    current_plan_step: Optional[str] = None
    execution_summary: Dict[str, Any] = Field(default_factory=dict)
    plan: Optional[AgentPlan] = None
    pending_approval_step_id: Optional[str] = None

    def transition_to(
        self,
        next_state: AgentExecutionState | str,
        current_step: Optional[str] = None,
        summary_updates: Optional[Dict[str, Any]] = None,
    ) -> "AgentSession":
        validated = validate_state_transition(self.state, next_state)
        self.state = validated
        if current_step is not None:
            self.current_plan_step = current_step
        if summary_updates:
            self.execution_summary.update(summary_updates)
        self.updated_at = _utc_now_iso()
        return self


class FinalAgentResponse(BaseModel):
    session_id: str
    repository_id: str
    final_state: AgentExecutionState
    goal: str
    summary: str
    completed_steps: List[str] = Field(default_factory=list)
    failed_steps: List[str] = Field(default_factory=list)
    artifacts: Dict[str, Any] = Field(default_factory=dict)
    events: List[ExecutionEvent] = Field(default_factory=list)
    generated_at: str = Field(default_factory=_utc_now_iso)