from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class RepairComparisonResult:
    issue_id: str
    patch_id: str
    outcome: str  # "IMPROVED" | "RESOLVED" | "NO_CHANGE" | "REGRESSED"
    before_summary: Dict[str, Any] = field(default_factory=dict)
    after_summary: Dict[str, Any] = field(default_factory=dict)
    delta: Dict[str, Any] = field(default_factory=dict)
    diff_summary: Dict[str, Any] = field(default_factory=dict)
    test_summary: Dict[str, Any] = field(default_factory=dict)
    highlights: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "patch_id": self.patch_id,
            "outcome": self.outcome,
            "before_summary": self.before_summary,
            "after_summary": self.after_summary,
            "delta": self.delta,
            "diff_summary": self.diff_summary,
            "test_summary": self.test_summary,
            "highlights": self.highlights,
        }


def _extract_mismatches(report: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(report, dict):
        return []
    mismatches = report.get("mismatches")
    if isinstance(mismatches, list):
        return [m for m in mismatches if isinstance(m, dict)]
    return []


def build_repair_comparison(
    issue_id: str,
    patch_id: str = "PATCH-UNKNOWN",
    pre_patch_report: Optional[Dict[str, Any]] = None,
    post_patch_report: Optional[Dict[str, Any]] = None,
    patch_proposal: Optional[Dict[str, Any]] = None,
    application_record: Optional[Dict[str, Any]] = None,
    verification_result: Optional[Dict[str, Any]] = None,
    test_run_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    before_list = _extract_mismatches(pre_patch_report)
    after_list = _extract_mismatches(post_patch_report)

    before_count = len(before_list)
    after_count = len(after_list)
    mismatch_delta = after_count - before_count  # negative means fewer mismatches

    target_present_after = any(
        str(m.get("issue_id") or m.get("id") or "") == issue_id for m in after_list
    )
    if isinstance(verification_result, dict) and "target_issue_resolved" in verification_result:
        target_resolved = bool(verification_result["target_issue_resolved"])
    else:
        target_resolved = not target_present_after

    new_regressions = (
        verification_result.get("newly_introduced_mismatches")
        if isinstance(verification_result, dict) and isinstance(verification_result.get("newly_introduced_mismatches"), list)
        else []
    )
    test_passed = bool(test_run_result.get("passed")) if isinstance(test_run_result, dict) and "passed" in test_run_result else None

    if new_regressions or (test_passed is False):
        outcome = "REGRESSED"
    elif target_resolved and after_count == 0:
        outcome = "RESOLVED"
    elif target_resolved or mismatch_delta < 0:
        outcome = "IMPROVED"
    else:
        outcome = "NO_CHANGE"

    target_file = (
        (application_record or {}).get("target_file")
        or (patch_proposal or {}).get("target_file")
        or "unknown"
    )
    unified_diff = str((patch_proposal or {}).get("unified_diff") or "")
    added_lines = sum(1 for ln in unified_diff.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    removed_lines = sum(1 for ln in unified_diff.splitlines() if ln.startswith("-") and not ln.startswith("---"))

    before_summary = {
        "mismatch_count": before_count,
        "target_issue_present": not target_resolved,
    }
    after_summary = {
        "mismatch_count": after_count,
        "target_issue_resolved": target_resolved,
        "patch_status": (application_record or {}).get("status") or (patch_proposal or {}).get("status") or "UNKNOWN",
    }
    delta = {
        "mismatch_count_change": mismatch_delta,
        "new_regressions_count": len(new_regressions),
    }
    diff_summary = {
        "target_file": target_file,
        "added_lines": added_lines,
        "removed_lines": removed_lines,
        "has_diff": bool(unified_diff.strip()),
    }
    test_summary = {
        "executed": isinstance(test_run_result, dict) and bool(test_run_result),
        "passed": test_passed,
        "status": (test_run_result or {}).get("status") if isinstance(test_run_result, dict) else None,
        "passed_count": (test_run_result or {}).get("passed_count", 0) if isinstance(test_run_result, dict) else 0,
        "failed_count": (test_run_result or {}).get("failed_count", 0) if isinstance(test_run_result, dict) else 0,
    }

    highlights: List[str] = [
        f"Mismatches changed from {before_count} to {after_count} (delta: {mismatch_delta:+d}).",
        f"Target issue {issue_id} resolved: {target_resolved}.",
    ]
    if target_file != "unknown":
        highlights.append(f"Modified {target_file} (+{added_lines} / -{removed_lines} diff lines).")
    if test_summary["executed"]:
        highlights.append(f"Regression test status: {test_summary['status']} (passed={test_passed}).")

    return RepairComparisonResult(
        issue_id=issue_id,
        patch_id=patch_id,
        outcome=outcome,
        before_summary=before_summary,
        after_summary=after_summary,
        delta=delta,
        diff_summary=diff_summary,
        test_summary=test_summary,
        highlights=highlights,
    ).to_dict()