from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.services.ai_provider_service import AIProvider, MockAIProvider
from backend.app.services.autonomous_repair_service import (
    execute_approved_repair_workflow,
    propose_repair_workflow,
)
from backend.app.services.patch_application_service import rollback_patch
from backend.app.services.providers.primary_provider import PrimaryAIProvider
from backend.app.services.repair_history_service import RepairHistoryService


router = APIRouter(prefix="/api/repairs", tags=["repairs"])


def _resolve_repo_root(repo_path: Optional[str]) -> Path:
    root = Path(repo_path).resolve() if repo_path else Path.cwd().resolve()
    if not root.exists() or not root.is_dir():
        raise HTTPException(status_code=400, detail=f"Invalid repository path: {repo_path}")
    return root


def _build_provider(use_mock: bool = False) -> AIProvider:
    if use_mock:
        return MockAIProvider()
    return PrimaryAIProvider()


class ProposeRepairRequest(BaseModel):
    repo_path: Optional[str] = None
    finding: Dict[str, Any] = Field(default_factory=dict)
    use_mock_ai: bool = False
    actor: str = "autonomous_agent"


class ApproveApplyRepairRequest(BaseModel):
    repo_path: Optional[str] = None
    finding: Dict[str, Any] = Field(default_factory=dict)
    patch_proposal: Dict[str, Any] = Field(default_factory=dict)
    regression_test: Optional[Dict[str, Any]] = None
    pre_patch_report: Optional[Dict[str, Any]] = None
    approved: bool = False
    auto_rollback_on_regression: bool = True
    actor: str = "human_reviewer"


class RollbackRepairRequest(BaseModel):
    repo_path: Optional[str] = None
    issue_id: str = "ISSUE-UNKNOWN"
    patch_id: str = "PATCH-UNKNOWN"
    target_file: str
    previous_content: str
    actor: str = "human_reviewer"


@router.post("/propose")
def propose_repair(req: ProposeRepairRequest) -> Dict[str, Any]:
    repo_root = _resolve_repo_root(req.repo_path)
    if not req.finding:
        raise HTTPException(status_code=400, detail="finding payload is required.")
    provider = _build_provider(use_mock=req.use_mock_ai)
    history = RepairHistoryService()
    return propose_repair_workflow(
        repo_root=repo_root,
        finding=req.finding,
        provider=provider,
        history=history,
        actor=req.actor,
    )


@router.post("/approve-and-apply")
def approve_and_apply_repair(req: ApproveApplyRepairRequest) -> Dict[str, Any]:
    repo_root = _resolve_repo_root(req.repo_path)
    if not req.patch_proposal:
        raise HTTPException(status_code=400, detail="patch_proposal payload is required.")
    history = RepairHistoryService()
    return execute_approved_repair_workflow(
        repo_root=repo_root,
        finding=req.finding,
        patch_proposal=req.patch_proposal,
        approved=req.approved,
        pre_patch_report=req.pre_patch_report,
        regression_test=req.regression_test,
        auto_rollback_on_regression=req.auto_rollback_on_regression,
        history=history,
        actor=req.actor,
    )


@router.post("/rollback")
def rollback_repair_patch(req: RollbackRepairRequest) -> Dict[str, Any]:
    repo_root = _resolve_repo_root(req.repo_path)
    history = RepairHistoryService()
    result = rollback_patch(
        repo_root=repo_root,
        application_result={
            "patch_id": req.patch_id,
            "issue_id": req.issue_id,
            "target_file": req.target_file,
            "previous_content": req.previous_content,
        },
    )
    history.record_event(
        issue_id=req.issue_id,
        patch_id=req.patch_id,
        event_type="REPAIR_ROLLBACK",
        status=str(result.get("status") or "ROLLED_BACK"),
        payload={"target_file": req.target_file, "error_code": result.get("error_code")},
        actor=req.actor,
    )
    return result


@router.get("/history")
def get_repair_history(
    issue_id: Optional[str] = None,
    patch_id: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    history = RepairHistoryService()
    if patch_id:
        return history.get_patch_trail(patch_id)
    events: List[Dict[str, Any]] = history.list_events(issue_id=issue_id, limit=limit)
    return {"count": len(events), "events": events}