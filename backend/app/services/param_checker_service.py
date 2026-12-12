from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple
from urllib.parse import parse_qs, urlparse

from backend.app.services.unified_contract_service import UnifiedEndpointContract, normalize_url_path


@dataclass
class ParamMismatchResult:
    issue: str  # "PARAM_MISMATCH"
    method: str
    endpoint: str
    severity: str  # "HIGH" | "MEDIUM" | "LOW"
    confidence: float
    field_name: str
    backend_location: str
    frontend_location: str
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue": self.issue,
            "endpoint": self.endpoint,
            "method": self.method,
            "field": self.field_name,
            "severity": self.severity,
            "confidence": self.confidence,
            "backend_location": self.backend_location,
            "frontend_location": self.frontend_location,
            "evidence": self.evidence,
        }


def _loc(contract: UnifiedEndpointContract) -> str:
    return f"{contract.file_path}:{contract.line_number}"


def _extract_url_query_params(raw_url: str) -> List[str]:
    if "?" not in raw_url:
        return []
    query_part = raw_url.split("?", 1)[1].split("#", 1)[0]
    parsed = parse_qs(query_part, keep_blank_values=True)
    return sorted(parsed.keys())


def check_matched_params(
    matched_pairs: List[Tuple[UnifiedEndpointContract, UnifiedEndpointContract]]
) -> List[ParamMismatchResult]:
    results: List[ParamMismatchResult] = []

    for be, fe in matched_pairs:
        norm = normalize_url_path(fe.normalized_path or fe.raw_path)
        method = fe.method.upper()

        be_params = set(be.query_params or [])
        fe_params = set(fe.query_params or []) | set(_extract_url_query_params(fe.raw_path))

        missing_in_backend = sorted(fe_params - be_params)
        missing_in_frontend = sorted(be_params - fe_params)

        if not missing_in_backend and not missing_in_frontend:
            continue

        all_diffs = missing_in_backend + missing_in_frontend
        severity = "HIGH" if missing_in_frontend else "MEDIUM"
        confidence = 0.9 if (be_params or "?" in fe.raw_path) else 0.75

        results.append(
            ParamMismatchResult(
                issue="PARAM_MISMATCH",
                method=method,
                endpoint=norm,
                severity=severity,
                confidence=confidence,
                field_name=",".join(all_diffs),
                backend_location=_loc(be),
                frontend_location=_loc(fe),
                evidence={
                    "backend_query_params": sorted(be_params),
                    "frontend_query_params": sorted(fe_params),
                    "missing_in_backend": missing_in_backend,
                    "missing_in_frontend": missing_in_frontend,
                    "reason": (
                        f"Query parameter mismatch on {method} {norm}: "
                        f"missing_in_backend={missing_in_backend}, missing_in_frontend={missing_in_frontend}"
                    ),
                },
            )
        )

    return results