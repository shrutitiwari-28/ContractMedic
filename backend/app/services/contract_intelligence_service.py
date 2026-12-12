from __future__ import annotations

from typing import Any, Dict, List

from backend.app.services.field_comparator_service import compare_matched_fields
from backend.app.services.param_checker_service import check_matched_params
from backend.app.services.route_matcher_service import match_routes
from backend.app.services.unified_contract_service import UnifiedEndpointContract


_SEVERITY_ORDER = {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "LOW": 3,
}


def run_contract_intelligence(contracts: List[UnifiedEndpointContract]) -> Dict[str, Any]:
    route_out = match_routes(contracts)
    matched_pairs = route_out["matched_pairs"]
    route_issues = [item.to_dict() for item in route_out["route_issues"]]
    param_issues = [item.to_dict() for item in check_matched_params(matched_pairs)]
    field_issues = [item.to_dict() for item in compare_matched_fields(matched_pairs)]

    all_findings = route_issues + param_issues + field_issues
    all_findings.sort(
        key=lambda f: (
            _SEVERITY_ORDER.get(str(f.get("severity", "LOW")).upper(), 99),
            str(f.get("endpoint", "")),
            str(f.get("issue", "")),
        )
    )

    by_issue: Dict[str, int] = {}
    by_severity: Dict[str, int] = {}
    for finding in all_findings:
        issue_key = str(finding.get("issue", "UNKNOWN"))
        sev_key = str(finding.get("severity", "LOW")).upper()
        by_issue[issue_key] = by_issue.get(issue_key, 0) + 1
        by_severity[sev_key] = by_severity.get(sev_key, 0) + 1

    endpoints_inspected = len({c.normalized_path for c in contracts})

    summary = {
        "total_endpoints_inspected": endpoints_inspected,
        "matched_endpoints": len(matched_pairs),
        "total_mismatches": len(all_findings),
        "critical_issues": by_severity.get("CRITICAL", 0),
        "high_issues": by_severity.get("HIGH", 0),
        "by_issue": by_issue,
        "by_severity": by_severity,
    }

    return {
        "findings": all_findings,
        "summary": summary,
        "matched_count": len(matched_pairs),
    }