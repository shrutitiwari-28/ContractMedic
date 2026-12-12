from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List

from backend.app.services.ts_interface_service import TSInterfaceDef


@dataclass
class ContractField:
    name: str
    normalized_type: str  # "string" | "number" | "boolean" | "array" | "object" | "unknown"
    raw_type: str
    required: bool = True


@dataclass
class UnifiedEndpointContract:
    side: str  # "backend" | "frontend"
    source: str  # "fastapi" | "express" | "fetch" | "axios"
    method: str  # "GET" | "POST" | "PUT" | "PATCH" | "DELETE"
    raw_path: str
    normalized_path: str
    file_path: str
    line_number: int
    fields: List[ContractField] = field(default_factory=list)
    query_params: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)


def normalize_url_path(raw_url: str) -> str:
    path = raw_url.strip()
    if path.startswith(("http://", "https://")):
        parts = path.split("/", 3)
        path = "/" + parts[3] if len(parts) > 3 else "/"
    path = path.split("?", 1)[0]
    path = path.replace("${", "{").replace("}", "}")
    path = re.sub(r"\{[^}]+\}", "{param}", path)
    path = re.sub(r":[A-Za-z_][\w]*", "{param}", path)
    if not path.startswith("/"):
        path = "/" + path
    return path.rstrip("/") or "/"


def map_ts_type_to_canonical(ts_type: str) -> str:
    t = ts_type.strip().lower()
    if t.endswith("[]") or t.startswith("array<"):
        return "array"
    if t in {"number", "bigint"}:
        return "number"
    if t in {"string"}:
        return "string"
    if t in {"boolean"}:
        return "boolean"
    if t.startswith("{"):
        return "object"
    return "unknown"


def _to_attr_or_dict(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def build_unified_contracts(
    backend_routes: List[Any],
    fetch_calls: List[Any],
    axios_calls: List[Any],
    ts_interfaces: Dict[str, TSInterfaceDef],
) -> List[UnifiedEndpointContract]:
    unified: List[UnifiedEndpointContract] = []

    for r in backend_routes:
        raw_fields = _to_attr_or_dict(r, "fields", []) or []
        fields = [
            ContractField(
                name=_to_attr_or_dict(f, "name", ""),
                normalized_type=_to_attr_or_dict(f, "canonical_type", _to_attr_or_dict(f, "normalized_type", "unknown")),
                raw_type=_to_attr_or_dict(f, "raw_type", "Any"),
                required=bool(_to_attr_or_dict(f, "required", True)),
            )
            for f in raw_fields
        ]
        raw_path = str(_to_attr_or_dict(r, "path", _to_attr_or_dict(r, "url", "/")))
        method = str(_to_attr_or_dict(r, "method", "GET")).upper()
        unified.append(
            UnifiedEndpointContract(
                side="backend",
                source=str(_to_attr_or_dict(r, "framework", _to_attr_or_dict(r, "source", "fastapi"))),
                method=method,
                raw_path=raw_path,
                normalized_path=normalize_url_path(raw_path),
                file_path=str(_to_attr_or_dict(r, "file_path", "")),
                line_number=int(_to_attr_or_dict(r, "line_number", 1)),
                fields=fields,
                query_params=list(_to_attr_or_dict(r, "query_params", []) or []),
                meta={"handler": _to_attr_or_dict(r, "handler", None)},
            )
        )

    for fc in fetch_calls:
        raw_url = str(_to_attr_or_dict(fc, "url", "/"))
        method = str(_to_attr_or_dict(fc, "method", "GET")).upper()
        unified.append(
            UnifiedEndpointContract(
                side="frontend",
                source="fetch",
                method=method,
                raw_path=raw_url,
                normalized_path=normalize_url_path(raw_url),
                file_path=str(_to_attr_or_dict(fc, "file_path", "")),
                line_number=int(_to_attr_or_dict(fc, "line_number", 1)),
            )
        )

    for ac in axios_calls:
        raw_url = str(_to_attr_or_dict(ac, "url", "/"))
        method = str(_to_attr_or_dict(ac, "method", "GET")).upper()
        resp_type = _to_attr_or_dict(ac, "response_type", None)
        resolved_fields: List[ContractField] = []
        if resp_type and resp_type in ts_interfaces:
            iface = ts_interfaces[resp_type]
            resolved_fields = [
                ContractField(
                    name=tf.name,
                    normalized_type=map_ts_type_to_canonical(tf.ts_type),
                    raw_type=tf.ts_type,
                    required=not tf.optional,
                )
                for tf in iface.fields
            ]

        unified.append(
            UnifiedEndpointContract(
                side="frontend",
                source="axios",
                method=method,
                raw_path=raw_url,
                normalized_path=normalize_url_path(raw_url),
                file_path=str(_to_attr_or_dict(ac, "file_path", "")),
                line_number=int(_to_attr_or_dict(ac, "line_number", 1)),
                fields=resolved_fields,
                meta={
                    "response_type": resp_type,
                    "has_payload": bool(_to_attr_or_dict(ac, "has_payload", False)),
                    "has_params": bool(_to_attr_or_dict(ac, "has_params", False)),
                },
            )
        )

    return unified