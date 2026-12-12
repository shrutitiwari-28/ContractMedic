from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from backend.app.services.unified_contract_service import ContractField, UnifiedEndpointContract, normalize_url_path


@dataclass
class FieldMismatchResult:
    issue: str  # "TYPE_MISMATCH" | "MISSING_FIELD" | "EXTRA_FIELD"
    method: str
    endpoint: str
    severity: str  # "CRITICAL" | "HIGH" | "MEDIUM" | "LOW"
    confidence: float
    field_name: str
    backend_type: str | None
    frontend_type: str | None
    backend_location: str
    frontend_location: str
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue": self.issue,
            "endpoint": self.endpoint,
            "method": self.method,
            "field": self.field_name,
            "backend_type": self.backend_type,
            "frontend_type": self.frontend_type,
            "severity": self.severity,
            "confidence": self.confidence,
            "backend_location": self.backend_location,
            "frontend_location": self.frontend_location,
            "evidence": self.evidence,
        }


def _loc(contract: UnifiedEndpointContract) -> str:
    return f"{contract.file_path}:{contract.line_number}"


def _field_map(fields: List[ContractField]) -> Dict[str, ContractField]:
    return {f.name: f for f in fields if f.name}


def compare_matched_fields(
    matched_pairs: List[Tuple[UnifiedEndpointContract, UnifiedEndpointContract]]
) -> List[FieldMismatchResult]:
    results: List[FieldMismatchResult] = []

    for be, fe in matched_pairs:
        norm = normalize_url_path(fe.normalized_path or fe.raw_path)
        method = fe.method.upper()
        be_fields = _field_map(be.fields)
        fe_fields = _field_map(fe.fields)

        for fname, f_field in fe_fields.items():
            if fname not in be_fields:
                results.append(
                    FieldMismatchResult(
                        issue="MISSING_FIELD",
                        method=method,
                        endpoint=norm,
                        severity="HIGH" if f_field.required else "MEDIUM",
                        confidence=0.9,
                        field_name=fname,
                        backend_type=None,
                        frontend_type=f_field.normalized_type,
                        backend_location=_loc(be),
                        frontend_location=_loc(fe),
                        evidence={
                            "frontend_raw_type": f_field.raw_type,
                            "required_on_frontend": f_field.required,
                            "reason": f"Frontend expects field '{fname}', missing in backend contract",
                        },
                    )
                )
                continue

            b_field = be_fields[fname]
            if (
                b_field.normalized_type != "unknown"
                and f_field.normalized_type != "unknown"
                and b_field.normalized_type != f_field.normalized_type
            ):
                results.append(
                    FieldMismatchResult(
                        issue="TYPE_MISMATCH",
                        method=method,
                        endpoint=norm,
                        severity="HIGH",
                        confidence=1.0,
                        field_name=fname,
                        backend_type=b_field.normalized_type,
                        frontend_type=f_field.normalized_type,
                        backend_location=_loc(be),
                        frontend_location=_loc(fe),
                        evidence={
                            "backend_raw_type": b_field.raw_type,
                            "frontend_raw_type": f_field.raw_type,
                            "reason": (
                                f"Field '{fname}' on {method} {norm} has backend type "
                                f"{b_field.normalized_type} ({b_field.raw_type}) vs frontend "
                                f"{f_field.normalized_type} ({f_field.raw_type})"
                            ),
                        },
                    )
                )

        if fe_fields:
            for bname, b_field in be_fields.items():
                if bname not in fe_fields:
                    results.append(
                        FieldMismatchResult(
                            issue="EXTRA_FIELD",
                            method=method,
                            endpoint=norm,
                            severity="MEDIUM" if b_field.required else "LOW",
                            confidence=0.85,
                            field_name=bname,
                            backend_type=b_field.normalized_type,
                            frontend_type=None,
                            backend_location=_loc(be),
                            frontend_location=_loc(fe),
                            evidence={
                                "backend_raw_type": b_field.raw_type,
                                "required_on_backend": b_field.required,
                                "reason": f"Backend returns field '{bname}' not declared in frontend contract",
                            },
                        )
                    )

    return results