from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.services.ai_prompt_service import build_repair_recommendation_prompt
from backend.app.services.ai_provider_service import AIProvider
from backend.app.services.source_evidence_service import get_finding_evidence


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_ALLOWED_SIDES = {"frontend", "backend", "both"}
_ALLOWED_RISKS = {"low", "medium", "high"}


@dataclass
class RepairRecommendationResult:
    issue_id: str
    status: str  # "OK" | "AI_UNAVAILABLE" | "INVALID_AI_OUTPUT"
    recommended_action: Optional[str] = None
    target_side: Optional[str] = None
    target_file: Optional[str] = None
    reason: Optional[str] = None
    risk: Optional[str] = None
    tests_to_run: List[str] = field(default_factory=list)
    requires_approval: bool = True
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "status": self.status,
            "recommended_action": self.recommended_action,
            "target_side": self.target_side,
            "target_file": self.target_file,
            "reason": self.reason,
            "risk": self.risk,
            "tests_to_run": self.tests_to_run,
            "requires_approval": self.requires_approval,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "evidence": self.evidence,
        }


def _parse_json_from_text(raw_text: str) -> Optional[Dict[str, Any]]:
    if not raw_text or not raw_text.strip():
        return None
    candidates: List[str] = [raw_text.strip()]
    match = _JSON_BLOCK_RE.search(raw_text)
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


def _extract_payload(ai_out: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    parsed_field = ai_out.get("parsed")
    if isinstance(parsed_field, dict):
        if "recommended_action" in parsed_field:
            return parsed_field
        if isinstance(parsed_field.get("text"), str):
            inner = _parse_json_from_text(parsed_field["text"])
            if inner:
                return inner

    return _parse_json_from_text(str(ai_out.get("content") or ""))


def _is_safe_rel_path(path_str: str) -> bool:
    clean = path_str.replace("\\", "/").strip()
    if not clean or clean.startswith("/") or ":" in clean:
        return False
    parts = [p for p in clean.split("/") if p]
    return bool(parts) and ".." not in parts


def recommend_repair(
    finding: Dict[str, Any],
    provider: AIProvider,
    repo_root: Optional[Path] = None,
    evidence: Optional[Dict[str, Any]] = None,
    root_cause: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    issue_id = str(finding.get("issue_id") or finding.get("id") or "ISSUE-001")

    if evidence is not None:
        resolved_evidence = evidence
    elif repo_root is not None:
        resolved_evidence = get_finding_evidence(repo_root, finding)
    else:
        resolved_evidence = {"frontend": {"status": "MISSING"}, "backend": {"status": "MISSING"}}

    prompt_context = dict(finding)
    if isinstance(root_cause, dict) and root_cause.get("root_cause"):
        prompt_context["root_cause_summary"] = root_cause["root_cause"]

    prompt = build_repair_recommendation_prompt(prompt_context, resolved_evidence)
    ai_out = provider.generate(prompt)

    if not isinstance(ai_out, dict) or not ai_out.get("ok"):
        err_code = ai_out.get("error_code") if isinstance(ai_out, dict) else "PROVIDER_ERROR"
        err_msg = ai_out.get("error_message") if isinstance(ai_out, dict) else "AI provider unavailable."
        return RepairRecommendationResult(
            issue_id=issue_id,
            status="AI_UNAVAILABLE",
            error_code=str(err_code or "AI_UNAVAILABLE"),
            error_message=str(err_msg or "Repair recommendation unavailable; deterministic finding preserved."),
            evidence=resolved_evidence,
        ).to_dict()

    parsed = _extract_payload(ai_out)
    if not parsed:
        return RepairRecommendationResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            error_code="INVALID_JSON",
            error_message="AI repair recommendation was not valid JSON.",
            evidence=resolved_evidence,
        ).to_dict()

    action = parsed.get("recommended_action")
    reason = parsed.get("reason")
    raw_side = str(parsed.get("target_side") or "").strip().lower()
    raw_file = str(parsed.get("target_file") or "").strip().replace("\\", "/").lstrip("/")
    raw_risk = str(parsed.get("risk") or "medium").strip().lower()

    if not isinstance(action, str) or not action.strip() or not isinstance(reason, str) or not reason.strip():
        return RepairRecommendationResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            error_code="MISSING_REQUIRED_FIELDS",
            error_message="Repair recommendation missing recommended_action or reason.",
            evidence=resolved_evidence,
        ).to_dict()

    if raw_side not in _ALLOWED_SIDES:
        return RepairRecommendationResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            error_code="INVALID_TARGET_SIDE",
            error_message=f"Unsupported target_side '{raw_side}'.",
            evidence=resolved_evidence,
        ).to_dict()

    if not _is_safe_rel_path(raw_file):
        return RepairRecommendationResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            error_code="INVALID_TARGET_FILE",
            error_message="Target file path is missing or escapes repository root.",
            evidence=resolved_evidence,
        ).to_dict()

    risk_val = raw_risk if raw_risk in _ALLOWED_RISKS else "medium"

    tests_raw = parsed.get("tests_to_run")
    tests_list: List[str] = []
    if isinstance(tests_raw, list):
        for t in tests_raw:
            if isinstance(t, str) and t.strip() and t.strip() not in tests_list:
                tests_list.append(t.strip())
    if not tests_list:
        tests_list = [f"Verify contract and regression tests for {issue_id}"]

    return RepairRecommendationResult(
        issue_id=issue_id,
        status="OK",
        recommended_action=action.strip(),
        target_side=raw_side,
        target_file=raw_file,
        reason=reason.strip(),
        risk=risk_val,
        tests_to_run=tests_list,
        requires_approval=True,
        evidence=resolved_evidence,
    ).to_dict()