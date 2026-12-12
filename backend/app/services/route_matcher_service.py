from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from backend.app.services.unified_contract_service import UnifiedEndpointContract, normalize_url_path


@dataclass
class RouteMatchResult:
    issue: str  # "METHOD_MISMATCH" | "MISSING_ENDPOINT"
    method: str
    endpoint: str
    severity: str  # "CRITICAL" | "LOW"
    confidence: float
    backend_location: str | None = None
    frontend_location: str | None = None
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue": self.issue,
            "endpoint": self.endpoint,
            "method": self.method,
            "severity": self.severity,
            "confidence": self.confidence,
            "backend_location": self.backend_location,
            "frontend_location": self.frontend_location,
            "evidence": self.evidence,
        }


def _loc(contract: UnifiedEndpointContract) -> str:
    return f"{contract.file_path}:{contract.line_number}"


def match_routes(contracts: List[UnifiedEndpointContract]) -> Dict[str, Any]:
    backend = [c for c in contracts if c.side == "backend"]
    frontend = [c for c in contracts if c.side == "frontend"]

    be_by_key: Dict[Tuple[str, str], List[UnifiedEndpointContract]] = {}
    be_by_path: Dict[str, List[UnifiedEndpointContract]] = {}
    for c in backend:
        norm = normalize_url_path(c.normalized_path or c.raw_path)
        method = c.method.upper()
        be_by_key.setdefault((method, norm), []).append(c)
        be_by_path.setdefault(norm, []).append(c)

    fe_by_key: Dict[Tuple[str, str], List[UnifiedEndpointContract]] = {}
    fe_by_path: Dict[str, List[UnifiedEndpointContract]] = {}
    for c in frontend:
        norm = normalize_url_path(c.normalized_path or c.raw_path)
        method = c.method.upper()
        fe_by_key.setdefault((method, norm), []).append(c)
        fe_by_path.setdefault(norm, []).append(c)

    matched_pairs: List[Tuple[UnifiedEndpointContract, UnifiedEndpointContract]] = []
    route_issues: List[RouteMatchResult] = []

    for fe in frontend:
        norm = normalize_url_path(fe.normalized_path or fe.raw_path)
        method = fe.method.upper()
        key = (method, norm)

        if key in be_by_key:
            matched_pairs.append((be_by_key[key][0], fe))
        elif norm in be_by_path:
            allowed_methods = sorted({c.method.upper() for c in be_by_path[norm]})
            route_issues.append(
                RouteMatchResult(
                    issue="METHOD_MISMATCH",
                    method=method,
                    endpoint=norm,
                    severity="CRITICAL",
                    confidence=0.95,
                    backend_location=_loc(be_by_path[norm][0]),
                    frontend_location=_loc(fe),
                    evidence={
                        "frontend_method": method,
                        "backend_methods": allowed_methods,
                        "frontend_raw_path": fe.raw_path,
                        "reason": f"Frontend calls {method} {norm}, but backend exposes {', '.join(allowed_methods)}",
                    },
                )
            )
        else:
            route_issues.append(
                RouteMatchResult(
                    issue="MISSING_ENDPOINT",
                    method=method,
                    endpoint=norm,
                    severity="CRITICAL",
                    confidence=0.95,
                    frontend_location=_loc(fe),
                    evidence={
                        "direction": "frontend_call_missing_on_backend",
                        "frontend_raw_path": fe.raw_path,
                        "frontend_source": fe.source,
                        "reason": f"Frontend calls {method} {norm} with no matching backend route",
                    },
                )
            )

    for be in backend:
        norm = normalize_url_path(be.normalized_path or be.raw_path)
        method = be.method.upper()
        key = (method, norm)
        if key not in fe_by_key and norm not in fe_by_path:
            route_issues.append(
                RouteMatchResult(
                    issue="MISSING_ENDPOINT",
                    method=method,
                    endpoint=norm,
                    severity="LOW",
                    confidence=0.8,
                    backend_location=_loc(be),
                    evidence={
                        "direction": "backend_route_unused_in_frontend",
                        "backend_raw_path": be.raw_path,
                        "backend_source": be.source,
                        "reason": f"Backend defines {method} {norm}, but no frontend call references it",
                    },
                )
            )

    return {
        "matched_pairs": matched_pairs,
        "route_issues": route_issues,
    }