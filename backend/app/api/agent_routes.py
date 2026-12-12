from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.app.models.agent_models import (
    AgentPlan,
    AgentRequest,
    AgentSession,
    FinalAgentResponse,
)
from backend.app.models.agent_state import AgentExecutionState, StepExecutionStatus

def _status_name(val: object) -> str:
    return val.value if hasattr(val, "value") else str(val)

from backend.app.services.agent_context_service import AgentContextService
from backend.app.services.agent_event_service import AgentEventService
from backend.app.services.agent_execution_service import AgentExecutionEngine
from backend.app.services.agent_permission_service import AgentPermissionService
from backend.app.services.agent_plan_validator import validate_agent_plan
from backend.app.services.agent_planner_service import build_execution_plan
from backend.app.services.agent_resilience_service import AgentResilienceService
from backend.app.services.agent_tool_service import AgentToolExecutionService


router = APIRouter(prefix="/api/agent", tags=["agent"])


class StartAgentRequest(BaseModel):
    repository_id: str = Field(..., min_length=1)
    repo_path: Optional[str] = None
    goal: str = Field(..., min_length=1)
    template_name: Optional[str] = None
    max_steps: int = 12
    use_mock_ai: bool = False
    custom_plan: Optional[Dict[str, Any]] = None


class ApproveAgentRequest(BaseModel):
    approval_id: str = Field(..., min_length=1)
    patch_id: str = Field(..., min_length=1)
    patch_proposal: Dict[str, Any] = Field(default_factory=dict)
    approved_by: str = Field(..., min_length=1)
    step_ids: List[str] = Field(default_factory=list)
    ttl_seconds: int = 3600
    resume_after_approval: bool = True


class CancelAgentRequest(BaseModel):
    reason: str = "Cancelled by user."


class ResumeAgentRequest(BaseModel):
    approve_step_ids: List[str] = Field(default_factory=list)
    approval_id: Optional[str] = None
    patch_proposal: Optional[Dict[str, Any]] = None
    actor: str = "human_reviewer"


class AgentOrchestratorController:
    def __init__(
        self,
        engine: Optional[AgentExecutionEngine] = None,
        context_service: Optional[AgentContextService] = None,
        event_service: Optional[AgentEventService] = None,
        resilience_service: Optional[AgentResilienceService] = None,
        permission_service: Optional[AgentPermissionService] = None,
    ) -> None:
        self.engine = engine or AgentExecutionEngine()
        self.context_service = context_service or AgentContextService()
        self.event_service = event_service or AgentEventService()
        self.resilience_service = resilience_service or AgentResilienceService()
        self.permission_service = permission_service or AgentPermissionService()
        self.sessions: Dict[str, AgentSession] = {}
        self.reports: Dict[str, FinalAgentResponse] = {}

    def _get_session_or_404(self, session_id: str) -> AgentSession:
        session = self.sessions.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Agent session '{session_id}' not found.")
        return session

    def _build_final_report(self, session: AgentSession, summary: Optional[str] = None) -> FinalAgentResponse:
        completed_steps: List[str] = []
        failed_steps: List[str] = []
        if session.plan is not None:
            for step in session.plan.steps:
                st_name = _status_name(step.status)
                if st_name == "SUCCEEDED":
                    completed_steps.append(step.step_id)
                elif st_name in {"FAILED", "CANCELLED", "TIMED_OUT"}:
                    failed_steps.append(step.step_id)

        events_raw = self.event_service.get_events(session.session_id)
        from backend.app.models.agent_models import ExecutionEvent

        parsed_events = [
            ExecutionEvent(
                event_id=e["event_id"],
                session_id=e["session_id"],
                step_id=e.get("step_id"),
                event_type=e["event_type"],
                status=e["status"],
                message=e["message"],
                output_ref=e.get("output_ref"),
                payload=e.get("payload") or {},
                timestamp=e["timestamp"],
            )
            for e in events_raw
        ]

        report = FinalAgentResponse(
            session_id=session.session_id,
            repository_id=session.repository_id,
            final_state=session.state,
            goal=session.user_request,
            summary=summary or f"Session '{session.session_id}' in state {session.state.value}.",
            completed_steps=completed_steps,
            failed_steps=failed_steps,
            artifacts=dict(session.execution_summary),
            events=parsed_events,
        )
        self.reports[session.session_id] = report
        return report

    def start_session(self, req: StartAgentRequest) -> Dict[str, Any]:
        agent_req = AgentRequest(
            repository_id=req.repository_id,
            repo_path=req.repo_path,
            goal=req.goal,
            max_steps=req.max_steps,
            use_mock_ai=req.use_mock_ai,
        )

        if req.custom_plan is not None:
            plan = AgentPlan.model_validate(req.custom_plan)
        else:
            plan = build_execution_plan(
                agent_req,
                template_name=req.template_name,
                max_steps=req.max_steps,
            )

        validation = validate_agent_plan(plan, max_steps=req.max_steps)
        if not validation.valid:
            raise HTTPException(
                status_code=400,
                detail={
                    "status": validation.status,
                    "reason": validation.reason,
                    "invalid_tool": validation.invalid_tool,
                    "errors": validation.errors,
                },
            )

        outcome = self.engine.run_session(agent_req, plan=plan)
        session = outcome.session
        self.sessions[session.session_id] = session
        self.resilience_service.start_session_timer(session.session_id)

        self.event_service.record_event(
            session_id=session.session_id,
            event_type="SESSION_STARTED",
            status=session.state.value,
            message=f"Agent session started for repository '{session.repository_id}'.",
            payload={"goal": session.user_request, "step_count": len(plan.steps)},
        )
        for step in (session.plan.steps if session.plan else []):
            self.event_service.record_event(
                session_id=session.session_id,
                step_id=step.step_id,
                event_type=f"STEP_{step.status.value}",
                status=step.status.value,
                message=f"Step '{step.step_id}' ({step.tool}) -> {step.status.value}",
            )

        self.context_service.save_session_context(
            session_id=session.session_id,
            repository_id=session.repository_id,
            context=dict(session.execution_summary),
            repo_path=req.repo_path,
        )
        report = self._build_final_report(session, summary=outcome.stopped_reason)

        return {
            "session": session.model_dump(),
            "plan": session.plan.model_dump() if session.plan else None,
            "stopped_reason": outcome.stopped_reason,
            "report": report.model_dump(),
        }

    def get_session(self, session_id: str) -> Dict[str, Any]:
        session = self._get_session_or_404(session_id)
        return {"session": session.model_dump()}

    def get_plan(self, session_id: str) -> Dict[str, Any]:
        session = self._get_session_or_404(session_id)
        return {
            "session_id": session.session_id,
            "plan": session.plan.model_dump() if session.plan else None,
        }

    def get_events(self, session_id: str, after_seq: int = 0) -> Dict[str, Any]:
        self._get_session_or_404(session_id)
        events = self.event_service.get_events(session_id, after_seq=after_seq)
        return {"session_id": session_id, "count": len(events), "events": events}

    def approve_and_optionally_resume(self, session_id: str, req: ApproveAgentRequest) -> Dict[str, Any]:
        session = self._get_session_or_404(session_id)
        try:
            grant = self.permission_service.grant_human_approval(
                approval_id=req.approval_id,
                session_id=session_id,
                patch_id=req.patch_id,
                patch_proposal=req.patch_proposal,
                approved_by=req.approved_by,
                ttl_seconds=req.ttl_seconds,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        perm_check = self.permission_service.check_permission(
            session_id=session_id,
            action="apply_approved_patch",
            actor=req.approved_by,
            approval_id=req.approval_id,
            patch_proposal=req.patch_proposal,
        )
        if not perm_check.allowed:
            raise HTTPException(status_code=403, detail=perm_check.reason)

        self.event_service.record_event(
            session_id=session_id,
            step_id=session.pending_approval_step_id,
            event_type="APPROVAL_GRANTED",
            status="APPROVED",
            message=f"Human approval '{req.approval_id}' granted by '{req.approved_by}'.",
            payload={"patch_id": req.patch_id},
        )

        resumed_payload: Optional[Dict[str, Any]] = None
        if req.resume_after_approval and session.state == AgentExecutionState.WAITING_FOR_APPROVAL:
            resumed_payload = self.resume_session(
                session_id,
                ResumeAgentRequest(
                    approve_step_ids=req.step_ids,
                    approval_id=req.approval_id,
                    patch_proposal=req.patch_proposal,
                    actor=req.approved_by,
                ),
            )

        return {
            "approval": grant,
            "session": session.model_dump(),
            "resumed": resumed_payload,
        }

    def cancel_session(self, session_id: str, req: CancelAgentRequest) -> Dict[str, Any]:
        session = self._get_session_or_404(session_id)
        self.resilience_service.request_cancellation(session_id)

        if session.state not in {
            AgentExecutionState.COMPLETED,
            AgentExecutionState.FAILED,
            AgentExecutionState.CANCELLED,
            AgentExecutionState.TIMED_OUT,
            AgentExecutionState.PARTIALLY_COMPLETED,
        }:
            session.transition_to(
                AgentExecutionState.CANCELLED,
                summary_updates={"cancellation_reason": req.reason},
            )
        if session.plan is not None:
            for step in session.plan.steps:
                if _status_name(step.status) in {"PENDING", "WAITING_FOR_APPROVAL"}:
                    step.status = StepExecutionStatus.CANCELLED

        self.event_service.record_event(
            session_id=session_id,
            event_type="SESSION_CANCELLED",
            status="CANCELLED",
            message=req.reason,
        )
        report = self._build_final_report(session, summary=req.reason)
        return {"session": session.model_dump(), "report": report.model_dump()}

    def resume_session(self, session_id: str, req: ResumeAgentRequest) -> Dict[str, Any]:
        session = self._get_session_or_404(session_id)
        if self.resilience_service.is_cancelled(session_id):
            raise HTTPException(status_code=409, detail=f"Session '{session_id}' is cancelled.")

        if session.state == AgentExecutionState.WAITING_FOR_APPROVAL:
            if not req.approval_id:
                raise HTTPException(
                    status_code=403,
                    detail="Explicit human approval_id is required to resume from WAITING_FOR_APPROVAL.",
                )
            perm = self.permission_service.check_permission(
                session_id=session_id,
                action="apply_approved_patch",
                actor=req.actor,
                approval_id=req.approval_id,
                patch_proposal=req.patch_proposal,
            )
            if not perm.allowed:
                raise HTTPException(status_code=403, detail=perm.reason)

        outcome = self.engine.resume_with_approval(session, approve_step_ids=req.approve_step_ids)
        self.sessions[session_id] = outcome.session

        for step in (outcome.session.plan.steps if outcome.session.plan else []):
            self.event_service.record_event(
                session_id=session_id,
                step_id=step.step_id,
                event_type=f"STEP_{step.status.value}",
                status=step.status.value,
                message=f"Resumed step '{step.step_id}' ({step.tool}) -> {step.status.value}",
            )

        self.context_service.save_session_context(
            session_id=session_id,
            repository_id=outcome.session.repository_id,
            context=dict(outcome.session.execution_summary),
        )
        report = self._build_final_report(outcome.session, summary=outcome.stopped_reason)
        return {
            "session": outcome.session.model_dump(),
            "stopped_reason": outcome.stopped_reason,
            "report": report.model_dump(),
        }

    def get_report(self, session_id: str) -> Dict[str, Any]:
        session = self._get_session_or_404(session_id)
        report = self.reports.get(session_id) or self._build_final_report(session)
        return {"report": report.model_dump()}


orchestrator_controller = AgentOrchestratorController()


@router.post("/start")
def start_agent_session(req: StartAgentRequest) -> Dict[str, Any]:
    return orchestrator_controller.start_session(req)


@router.get("/{session_id}")
def get_agent_session(session_id: str) -> Dict[str, Any]:
    return orchestrator_controller.get_session(session_id)


@router.get("/{session_id}/plan")
def get_agent_plan(session_id: str) -> Dict[str, Any]:
    return orchestrator_controller.get_plan(session_id)


@router.get("/{session_id}/events")
def get_agent_events(session_id: str, after_seq: int = Query(default=0, ge=0)) -> Dict[str, Any]:
    return orchestrator_controller.get_events(session_id, after_seq=after_seq)


@router.get("/{session_id}/stream")
def stream_agent_events(session_id: str, after_seq: int = Query(default=0, ge=0)) -> StreamingResponse:
    orchestrator_controller._get_session_or_404(session_id)

    def _generator():
        for frame in orchestrator_controller.event_service.stream_sse_frames(session_id, after_seq=after_seq):
            yield frame

    return StreamingResponse(_generator(), media_type="text/event-stream")


@router.post("/{session_id}/approve")
def approve_agent_session(session_id: str, req: ApproveAgentRequest) -> Dict[str, Any]:
    return orchestrator_controller.approve_and_optionally_resume(session_id, req)


@router.post("/{session_id}/cancel")
def cancel_agent_session(session_id: str, req: CancelAgentRequest) -> Dict[str, Any]:
    return orchestrator_controller.cancel_session(session_id, req)


@router.post("/{session_id}/resume")
def resume_agent_session(session_id: str, req: ResumeAgentRequest) -> Dict[str, Any]:
    return orchestrator_controller.resume_session(session_id, req)


@router.get("/{session_id}/report")
def get_agent_report(session_id: str) -> Dict[str, Any]:
    return orchestrator_controller.get_report(session_id)