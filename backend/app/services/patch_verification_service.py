from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.app.services.contract_intelligence_service import run_contract_intelligence
from backend.app.services.patch_application_service import rollback_patch


InspectorFn = Callable[[Path], Dict[str, Any]]


@dataclass
class PatchVerificationResult:
    patch_id: str
    issue_id: str
    status: str  # "VERIFIED_RESOLVED" | "PARTIAL_OR_UNRESOLVED" | "REGRESSION_DETECTED" | "ROLLED_BACK"
    target_issue_resolved: bool
    before_mismatch_count: int
    after_mismatch_count: int
    newly_introduced_mismatches: List[Dict[str, Any]] = field(default_factory=list)
    remaining_mismatches: List[Dict[str, Any]] = field(default_factory=list)
    rollback_result: Optional[Dict[str, Any]] = None
    post_report: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "patch_id": self.patch_id,
            "issue_id": self.issue_id,
            "status": self.status,
            "target_issue_resolved": self.target_issue_resolved,
            "before_mismatch_count": self.before_mismatch_count,
            "after_mismatch_count": self.after_mismatch_count,
            "newly_introduced_mismatches": self.newly_introduced_mismatches,
            "remaining_mismatches": self.remaining_mismatches,
            "rollback_result": self.rollback_result,
            "post_report": self.post_report,
        }


def _finding_signature(finding: Dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(finding.get("issue") or "").upper(),
        str(finding.get("method") or "").upper(),
        str(finding.get("endpoint") or ""),
        str(finding.get("field") or finding.get("field_name") or ""),
    )


def _extract_mismatches(report: Dict[str, Any]) -> List[Dict[str, Any]]:
    items = report.get("mismatches")
    if isinstance(items, list):
        return [m for m in items if isinstance(m, dict)]
    return []


def verify_patched_repository(
    repo_root: Path,
    issue_id: str,
    patch_id: str = "PATCH-UNKNOWN",
    pre_patch_report: Optional[Dict[str, Any]] = None,
    application_record: Optional[Dict[str, Any]] = None,
    auto_rollback_on_regression: bool = False,
    inspector: Optional[InspectorFn] = None,
) -> Dict[str, Any]:
    run_inspector = inspector or run_contract_intelligence
    post_report = run_inspector(repo_root)

    before_mismatches = _extract_mismatches(pre_patch_report or {})
    after_mismatches = _extract_mismatches(post_report)

    before_sigs = [_finding_signature(m) for m in before_mismatches]
    after_sigs = [_finding_signature(m) for m in after_mismatches]

    before_count_by_sig: Dict[tuple[str, str, str, str], int] = {}
    for sig in before_sigs:
        before_count_by_sig[sig] = before_count_by_sig.get(sig, 0) + 1

    seen_after_by_sig: Dict[tuple[str, str, str, str], int] = {}
    new_regressions: List[Dict[str, Any]] = []
    remaining: List[Dict[str, Any]] = []

    for m in after_mismatches:
        sig = _finding_signature(m)
        seen_after_by_sig[sig] = seen_after_by_sig.get(sig, 0) + 1
        if seen_after_by_sig[sig] > before_count_by_sig.get(sig, 0):
            new_regressions.append(m)
        else:
            remaining.append(m)

    target_present = any(
        str(m.get("issue_id") or m.get("id") or "") == issue_id for m in after_mismatches
    )
    if not target_present and before_mismatches:
        # Also check if all mismatches for the target endpoint/field disappeared when issue_id wasn't echoed
        target_findings = [
            m for m in before_mismatches if str(m.get("issue_id") or m.get("id") or "") == issue_id
        ]
        if target_findings:
            target_sigs = {_finding_signature(m) for m in target_findings}
            target_present = any(_finding_signature(m) in target_sigs for m in after_mismatches)

    target_resolved = not target_present

    if new_regressions:
        status = "REGRESSION_DETECTED"
    elif target_resolved:
        status = "VERIFIED_RESOLVED"
    else:
        status = "PARTIAL_OR_UNRESOLVED"

    rollback_info: Optional[Dict[str, Any]] = None
    if status == "REGRESSION_DETECTED" and auto_rollback_on_regression and application_record:
        rollback_info = rollback_patch(repo_root, application_record)
        if rollback_info.get("status") == "ROLLED_BACK":
            status = "ROLLED_BACK"

    return PatchVerificationResult(
        patch_id=patch_id,
        issue_id=issue_id,
        status=status,
        target_issue_resolved=target_resolved,
        before_mismatch_count=len(before_mismatches),
        after_mismatch_count=len(after_mismatches),
        newly_introduced_mismatches=new_regressions,
        remaining_mismatches=remaining,
        rollback_result=rollback_info,
        post_report=post_report,
    ).to_dict()