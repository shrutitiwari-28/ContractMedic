from __future__ import annotations

import re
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


_DYNAMIC_SEG_RE = re.compile(
    r"^(?:\{param\}|\d+|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{12,})$"
)


def _loc(contract: UnifiedEndpointContract) -> str:
    return f"{contract.file_path}:{contract.line_number}"


def _paths_match(be_path: str, fe_path: str) -> bool:
    if be_path == fe_path:
        return True
    be_parts = [p for p in be_path.strip("/").split("/") if p]
    fe_parts = [p for p in fe_path.strip("/").split("/") if p]
    if len(be_parts) != len(fe_parts):
        return False
    for b_seg, f_seg in zip(be_parts, fe_parts):
        if b_seg == f_seg:
            continue
        if b_seg == "{param}" and _DYNAMIC_SEG_RE.match(f_seg):
            continue
        return False
    return True


def match_routes(contracts: List[UnifiedEndpointContract]) -> Dict[str, Any]:
    backend = [c for c in contracts if c.side == "backend"]
    frontend = [c for c in contracts if c.side == "frontend"]

    be_prepared: List[Tuple[str, str, UnifiedEndpointContract]] = [
        (c.method.upper(), normalize_url_path(c.normalized_path or c.raw_path), c)
        for c in backend
    ]
    fe_prepared: List[Tuple[str, str, UnifiedEndpointContract]] = [
        (c.method.upper(), normalize_url_path(c.normalized_path or c.raw_path), c)
        for c in frontend
    ]

    matched_pairs: List[Tuple[UnifiedEndpointContract, UnifiedEndpointContract]] = []
    route_issues: List[RouteMatchResult] = []
    matched_be_indices: set[int] = set()

    for fe_method, fe_norm, fe in fe_prepared:
        exact_matches = [
            (idx, be)
            for idx, (be_method, be_norm, be) in enumerate(be_prepared)
            if be_method == fe_method and _paths_match(be_norm, fe_norm)
        ]

        if exact_matches:
            be_idx, be_contract = exact_matches[0]
            matched_be_indices.add(be_idx)
            matched_pairs.append((be_contract, fe))
            continue

        same_path_matches = [
            (idx, be_method, be_norm, be)
            for idx, (be_method, be_norm, be) in enumerate(be_prepared)
            if _paths_match(be_norm, fe_norm)
        ]

        if same_path_matches:
            allowed_methods = sorted({m for _, m, _, _ in same_path_matches})
            canonical_ep = same_path_matches[0][2]
            first_be = same_path_matches[0][3]
            route_issues.append(
                RouteMatchResult(
                    issue="METHOD_MISMATCH",
                    method=fe_method,
                    endpoint=canonical_ep,
                    severity="CRITICAL",
                    confidence=0.95,
                    backend_location=_loc(first_be),
                    frontend_location=_loc(fe),
                    evidence={
                        "frontend_method": fe_method,
                        "backend_methods": allowed_methods,
                        "frontend_raw_path": fe.raw_path,
                        "reason": f"Frontend calls {fe_method} {canonical_ep}, but backend exposes {', '.join(allowed_methods)}",
                    },
                )
            )
        else:
            route_issues.append(
                RouteMatchResult(
                    issue="MISSING_ENDPOINT",
                    method=fe_method,
                    endpoint=fe_norm,
                    severity="CRITICAL",
                    confidence=0.95,
                    frontend_location=_loc(fe),
                    evidence={
                        "direction": "frontend_call_missing_on_backend",
                        "frontend_raw_path": fe.raw_path,
                        "frontend_source": fe.source,
                        "reason": f"Frontend calls {fe_method} {fe_norm} with no matching backend route",
                    },
                )
            )

    for idx, (be_method, be_norm, be) in enumerate(be_prepared):
        if idx in matched_be_indices:
            continue
        has_any_fe_on_path = any(_paths_match(be_norm, fe_norm) for _, fe_norm, _ in fe_prepared)
        if not has_any_fe_on_path:
            route_issues.append(
                RouteMatchResult(
                    issue="MISSING_ENDPOINT",
                    method=be_method,
                    endpoint=be_norm,
                    severity="LOW",
                    confidence=0.8,
                    backend_location=_loc(be),
                    evidence={
                        "direction": "backend_route_unused_in_frontend",
                        "backend_raw_path": be.raw_path,
                        "backend_source": be.source,
                        "reason": f"Backend defines {be_method} {be_norm}, but no frontend call references it",
                    },
                )
            )

    return {
        "matched_pairs": matched_pairs,
        "route_issues": route_issues,
    }