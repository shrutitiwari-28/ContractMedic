from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from backend.app.services.ai_provider_service import AIProvider
from backend.app.services.patch_application_service import apply_patch_proposal
from backend.app.services.patch_generation_service import generate_code_patch
from backend.app.services.patch_verification_service import verify_patched_repository
from backend.app.services.regression_test_runner_service import run_regression_test
from backend.app.services.regression_test_service import generate_regression_test
from backend.app.services.repair_comparison_service import build_repair_comparison
from backend.app.services.repair_history_service import RepairHistoryService
from backend.app.services.repair_recommendation_service import recommend_repair
from backend.app.services.root_cause_service import analyze_root_cause
from backend.app.services.source_evidence_service import get_finding_evidence


@dataclass
class RepairWorkflowResult:
    issue_id: str
    stage: str  # "PROPOSED" | "APPROVAL_REQUIRED" | "COMPLETED" | "REJECTED" | "ROLLED_BACK"
    ok: bool
    evidence: Dict[str, Any] = field(default_factory=dict)
    root_cause: Dict[str, Any] = field(default_factory=dict)
    recommendation: Dict[str, Any] = field(default_factory=dict)
    patch_proposal: Dict[str, Any] = field(default_factory=dict)
    regression_test: Dict[str, Any] = field(default_factory=dict)
    application: Dict[str, Any] = field(default_factory=dict)
    verification: Dict[str, Any] = field(default_factory=dict)
    test_run: Dict[str, Any] = field(default_factory=dict)
    comparison: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "stage": self.stage,
            "ok": self.ok,
            "evidence": self.evidence,
            "root_cause": self.root_cause,
            "recommendation": self.recommendation,
            "patch_proposal": self.patch_proposal,
            "regression_test": self.regression_test,
            "application": self.application,
            "verification": self.verification,
            "test_run": self.test_run,
            "comparison": self.comparison,
        }


def _default_repo_inspector(_repo_root: Path) -> Dict[str, Any]:
    return {"mismatches": []}


def propose_repair_workflow(
    repo_root: Path,
    finding: Dict[str, Any],
    provider: AIProvider,
    history: Optional[RepairHistoryService] = None,
    actor: str = "autonomous_agent",
) -> Dict[str, Any]:
    issue_id = str(finding.get("issue_id") or finding.get("id") or "ISSUE-001")
    evidence = get_finding_evidence(repo_root, finding)
    root_cause = analyze_root_cause(finding, provider, repo_root=repo_root, evidence=evidence)
    recommendation = recommend_repair(
        finding,
        provider,
        repo_root=repo_root,
        evidence=evidence,
        root_cause=root_cause,
    )
    patch_proposal = generate_code_patch(
        finding,
        provider,
        repo_root=repo_root,
        evidence=evidence,
        recommendation=recommendation,
    )
    regression_test = generate_regression_test(
        finding,
        provider,
        repo_root=repo_root,
        evidence=evidence,
        patch_proposal=patch_proposal,
    )

    patch_id = str(patch_proposal.get("patch_id") or "PATCH-UNKNOWN")
    patch_ok = patch_proposal.get("status") == "PROPOSED"

    if history is not None:
        history.record_event(
            issue_id=issue_id,
            patch_id=patch_id,
            event_type="REPAIR_PROPOSED",
            status="PROPOSED" if patch_ok else "PROPOSAL_INCOMPLETE",
            payload={
                "target_file": patch_proposal.get("target_file"),
                "recommended_action": recommendation.get("recommended_action"),
                "test_name": regression_test.get("test_name"),
            },
            actor=actor,
        )

    return RepairWorkflowResult(
        issue_id=issue_id,
        stage="PROPOSED",
        ok=patch_ok,
        evidence=evidence,
        root_cause=root_cause,
        recommendation=recommendation,
        patch_proposal=patch_proposal,
        regression_test=regression_test,
    ).to_dict()


def execute_approved_repair_workflow(
    repo_root: Path,
    finding: Dict[str, Any],
    patch_proposal: Dict[str, Any],
    approved: bool = False,
    pre_patch_report: Optional[Dict[str, Any]] = None,
    regression_test: Optional[Dict[str, Any]] = None,
    auto_rollback_on_regression: bool = True,
    inspector: Optional[Callable[[Path], Dict[str, Any]]] = None,
    history: Optional[RepairHistoryService] = None,
    actor: str = "human_reviewer",
) -> Dict[str, Any]:
    issue_id = str(finding.get("issue_id") or finding.get("id") or patch_proposal.get("issue_id") or "ISSUE-001")
    patch_id = str(patch_proposal.get("patch_id") or "PATCH-UNKNOWN")
    run_inspector = inspector or _default_repo_inspector
    baseline_report = pre_patch_report if isinstance(pre_patch_report, dict) else {"mismatches": [finding] if finding else []}

    if not approved:
        if history is not None:
            history.record_event(
                issue_id=issue_id,
                patch_id=patch_id,
                event_type="REPAIR_APPROVAL_CHECK",
                status="APPROVAL_REQUIRED",
                payload={"approved": False},
                actor=actor,
            )
        app_blocked = apply_patch_proposal(repo_root, patch_proposal, approved=False, approved_by=actor)
        return RepairWorkflowResult(
            issue_id=issue_id,
            stage="APPROVAL_REQUIRED",
            ok=False,
            patch_proposal=patch_proposal,
            regression_test=regression_test or {},
            application=app_blocked,
        ).to_dict()

    if history is not None:
        history.record_event(
            issue_id=issue_id,
            patch_id=patch_id,
            event_type="REPAIR_APPROVED",
            status="APPROVED",
            payload={"approved": True, "target_file": patch_proposal.get("target_file")},
            actor=actor,
        )

    app_result = apply_patch_proposal(repo_root, patch_proposal, approved=True, approved_by=actor)
    if app_result.get("status") != "APPLIED":
        if history is not None:
            history.record_event(
                issue_id=issue_id,
                patch_id=patch_id,
                event_type="REPAIR_APPLIED",
                status=str(app_result.get("status") or "REJECTED"),
                payload={"error_code": app_result.get("error_code")},
                actor=actor,
            )
        return RepairWorkflowResult(
            issue_id=issue_id,
            stage="REJECTED",
            ok=False,
            patch_proposal=patch_proposal,
            regression_test=regression_test or {},
            application=app_result,
        ).to_dict()

    if history is not None:
        history.record_event(
            issue_id=issue_id,
            patch_id=patch_id,
            event_type="REPAIR_APPLIED",
            status="APPLIED",
            payload={"target_file": app_result.get("target_file")},
            actor=actor,
        )

    verification = verify_patched_repository(
        repo_root=repo_root,
        issue_id=issue_id,
        patch_id=patch_id,
        pre_patch_report=baseline_report,
        application_record=app_result,
        auto_rollback_on_regression=auto_rollback_on_regression,
        inspector=run_inspector,
    )

    test_run: Dict[str, Any] = {}
    if isinstance(regression_test, dict) and (regression_test.get("test_code") or regression_test.get("test_file")):
        test_run = run_regression_test(repo_root, regression_test)

    comparison = build_repair_comparison(
        issue_id=issue_id,
        patch_id=patch_id,
        pre_patch_report=baseline_report,
        post_patch_report=verification.get("post_report"),
        patch_proposal=patch_proposal,
        application_record=app_result,
        verification_result=verification,
        test_run_result=test_run or None,
    )

    final_stage = "ROLLED_BACK" if verification.get("status") == "ROLLED_BACK" else "COMPLETED"
    workflow_ok = final_stage == "COMPLETED" and (not test_run or bool(test_run.get("passed")))

    if history is not None:
        history.record_event(
            issue_id=issue_id,
            patch_id=patch_id,
            event_type="REPAIR_VERIFIED",
            status=str(verification.get("status") or final_stage),
            payload={
                "outcome": comparison.get("outcome"),
                "target_issue_resolved": verification.get("target_issue_resolved"),
                "test_passed": test_run.get("passed") if test_run else None,
            },
            actor=actor,
        )

    return RepairWorkflowResult(
        issue_id=issue_id,
        stage=final_stage,
        ok=workflow_ok,
        patch_proposal=patch_proposal,
        regression_test=regression_test or {},
        application=app_result,
        verification=verification,
        test_run=test_run,
        comparison=comparison,
    ).to_dict()