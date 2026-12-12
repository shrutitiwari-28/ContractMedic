from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from backend.app.services.ai_cache_service import (
    AICacheService,
    build_cache_key,
    compute_evidence_fingerprint,
)
from backend.app.services.ai_prompt_service import PROMPT_VERSION, build_prompt
from backend.app.services.ai_provider_service import AIProvider
from backend.app.services.ai_response_validator import validate_ai_response


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


@dataclass
class SafeAIExecutionResult:
    issue_id: str
    mode: str
    status: str  # "OK" | "CACHED" | "AI_UNAVAILABLE" | "INVALID_AI_OUTPUT"
    data: Dict[str, Any] = field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    validation_errors: List[str] = field(default_factory=list)
    deterministic_finding: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "mode": self.mode,
            "status": self.status,
            "data": self.data,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "validation_errors": self.validation_errors,
            "deterministic_finding": self.deterministic_finding,
        }


def _parse_json_text(raw: str) -> Optional[Dict[str, Any]]:
    if not raw or not raw.strip():
        return None
    candidates = [raw.strip()]
    match = _JSON_BLOCK_RE.search(raw)
    if match:
        candidates.insert(0, match.group(1).strip())
    for cand in candidates:
        try:
            parsed = json.loads(cand)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    return None


def _extract_structured_payload(ai_out: Dict[str, Any], mode: str) -> Optional[Dict[str, Any]]:
    parsed_field = ai_out.get("parsed")
    if isinstance(parsed_field, dict):
        expected_key_by_mode = {
            "root_cause": "root_cause",
            "repair_recommendation": "recommended_action",
            "code_patch": "original_snippet",
            "regression_test": "test_code",
        }
        req_key = expected_key_by_mode.get(mode)
        if req_key and req_key in parsed_field:
            return parsed_field
        if isinstance(parsed_field.get("text"), str):
            inner = _parse_json_text(parsed_field["text"])
            if inner:
                return inner
    return _parse_json_text(str(ai_out.get("content") or ""))


def _classify_exception(exc: Exception) -> tuple[str, str]:
    msg = str(exc).lower()
    if isinstance(exc, TimeoutError) or "timeout" in msg or "timed out" in msg:
        return "TIMEOUT", "AI provider request timed out; deterministic findings preserved."
    if "429" in msg or "quota" in msg or "rate limit" in msg or "resource_exhausted" in msg:
        return "QUOTA_EXCEEDED", "AI quota or rate limit reached; deterministic findings preserved."
    return "PROVIDER_OUTAGE", "AI provider encountered an unexpected error; deterministic findings preserved."


def execute_ai_with_fallback(
    mode: str,
    finding: Dict[str, Any],
    provider: AIProvider,
    evidence: Optional[Dict[str, Any]] = None,
    cache: Optional[AICacheService] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    issue_id = str(finding.get("issue_id") or finding.get("id") or "ISSUE-001")
    provider_name = getattr(provider, "provider_name", "unknown")
    model_name = getattr(provider, "model_name", "unknown")

    cache_key: Optional[str] = None
    evidence_fp = compute_evidence_fingerprint(finding, evidence)

    if cache is not None and use_cache:
        cache_key = build_cache_key(
            provider_name=provider_name,
            model_name=model_name,
            mode=mode,
            finding=finding,
            evidence=evidence,
            prompt_version=PROMPT_VERSION,
        )
        cached_payload = cache.get(cache_key)
        if cached_payload is not None:
            return SafeAIExecutionResult(
                issue_id=issue_id,
                mode=mode,
                status="CACHED",
                data=cached_payload,
                deterministic_finding=finding,
            ).to_dict()

    try:
        prompt = build_prompt(mode, finding, evidence)
        ai_out = provider.generate(prompt)
    except Exception as exc:
        err_code, err_msg = _classify_exception(exc)
        return SafeAIExecutionResult(
            issue_id=issue_id,
            mode=mode,
            status="AI_UNAVAILABLE",
            error_code=err_code,
            error_message=err_msg,
            deterministic_finding=finding,
        ).to_dict()

    if not isinstance(ai_out, dict) or not ai_out.get("ok"):
        err_code = str((ai_out or {}).get("error_code") or "AI_UNAVAILABLE")
        err_msg = str((ai_out or {}).get("error_message") or "AI provider unavailable; deterministic findings preserved.")
        return SafeAIExecutionResult(
            issue_id=issue_id,
            mode=mode,
            status="AI_UNAVAILABLE",
            error_code=err_code,
            error_message=err_msg,
            deterministic_finding=finding,
        ).to_dict()

    raw_payload = _extract_structured_payload(ai_out, mode)
    validation = validate_ai_response(mode=mode, payload=raw_payload, expected_issue_id=issue_id)
    if not validation["valid"]:
        return SafeAIExecutionResult(
            issue_id=issue_id,
            mode=mode,
            status="INVALID_AI_OUTPUT",
            error_code="VALIDATION_FAILED",
            error_message="AI response failed schema or safety validation; deterministic findings preserved.",
            validation_errors=validation["errors"],
            deterministic_finding=finding,
        ).to_dict()

    sanitized = validation["sanitized_data"]
    if cache is not None and use_cache and cache_key:
        cache.set(
            cache_key=cache_key,
            provider_name=provider_name,
            model_name=model_name,
            mode=mode,
            issue_id=issue_id,
            evidence_fingerprint=evidence_fp,
            payload=sanitized,
            prompt_version=PROMPT_VERSION,
        )

    return SafeAIExecutionResult(
        issue_id=issue_id,
        mode=mode,
        status="OK",
        data=sanitized,
        deterministic_finding=finding,
    ).to_dict()