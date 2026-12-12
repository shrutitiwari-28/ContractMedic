from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.services.ai_prompt_service import build_root_cause_prompt
from backend.app.services.ai_provider_service import AIProvider
from backend.app.services.source_evidence_service import get_finding_evidence


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


@dataclass
class RootCauseResult:
    issue_id: str
    status: str  # "OK" | "AI_UNAVAILABLE" | "INVALID_AI_OUTPUT"
    root_cause: Optional[str] = None
    affected_files: List[str] = field(default_factory=list)
    explanation: Optional[str] = None
    confidence: Optional[float] = None
    evidence: Dict[str, Any] = field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    deterministic_finding: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "status": self.status,
            "root_cause": self.root_cause,
            "affected_files": self.affected_files,
            "explanation": self.explanation,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "deterministic_finding": self.deterministic_finding,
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


def _extract_json_object(ai_out: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    parsed_field = ai_out.get("parsed")
    if isinstance(parsed_field, dict):
        if "root_cause" in parsed_field:
            return parsed_field
        if isinstance(parsed_field.get("text"), str):
            inner = _parse_json_from_text(parsed_field["text"])
            if inner:
                return inner

    content_text = str(ai_out.get("content") or "")
    return _parse_json_from_text(content_text)


def _collect_evidence_files(evidence: Dict[str, Any]) -> List[str]:
    files: List[str] = []
    for side in ("frontend", "backend"):
        info = evidence.get(side)
        if isinstance(info, dict) and info.get("status") == "OK" and info.get("file"):
            f = str(info["file"])
            if f not in files:
                files.append(f)
    return files


def analyze_root_cause(
    finding: Dict[str, Any],
    provider: AIProvider,
    repo_root: Optional[Path] = None,
    evidence: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    issue_id = str(finding.get("issue_id") or finding.get("id") or "ISSUE-001")

    if evidence is not None:
        resolved_evidence = evidence
    elif repo_root is not None:
        resolved_evidence = get_finding_evidence(repo_root, finding)
    else:
        resolved_evidence = {"frontend": {"status": "MISSING"}, "backend": {"status": "MISSING"}}

    allowed_files = _collect_evidence_files(resolved_evidence)
    prompt = build_root_cause_prompt(finding, resolved_evidence)
    ai_out = provider.generate(prompt)

    if not isinstance(ai_out, dict) or not ai_out.get("ok"):
        err_code = ai_out.get("error_code") if isinstance(ai_out, dict) else "PROVIDER_ERROR"
        err_msg = ai_out.get("error_message") if isinstance(ai_out, dict) else "AI provider unavailable."
        return RootCauseResult(
            issue_id=issue_id,
            status="AI_UNAVAILABLE",
            affected_files=allowed_files,
            evidence=resolved_evidence,
            error_code=str(err_code or "AI_UNAVAILABLE"),
            error_message=str(err_msg or "AI analysis unavailable; deterministic finding preserved."),
            deterministic_finding=finding,
        ).to_dict()

    parsed = _extract_json_object(ai_out)
    if not parsed:
        return RootCauseResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            affected_files=allowed_files,
            evidence=resolved_evidence,
            error_code="INVALID_JSON",
            error_message="AI output was not valid structured JSON.",
            deterministic_finding=finding,
        ).to_dict()

    root_cause = parsed.get("root_cause")
    explanation = parsed.get("explanation")
    if not isinstance(root_cause, str) or not root_cause.strip() or not isinstance(explanation, str) or not explanation.strip():
        return RootCauseResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            affected_files=allowed_files,
            evidence=resolved_evidence,
            error_code="MISSING_REQUIRED_FIELDS",
            error_message="AI root-cause response missing root_cause or explanation.",
            deterministic_finding=finding,
        ).to_dict()

    raw_files = parsed.get("affected_files")
    validated_files: List[str] = []
    if isinstance(raw_files, list):
        for item in raw_files:
            if isinstance(item, str) and item.strip():
                clean_item = item.replace("\\", "/").lstrip("/")
                if not allowed_files or clean_item in allowed_files:
                    if clean_item not in validated_files:
                        validated_files.append(clean_item)
    if not validated_files:
        validated_files = allowed_files

    conf_val: Optional[float] = None
    if "confidence" in parsed and isinstance(parsed["confidence"], (int, float)) and not isinstance(parsed["confidence"], bool):
        c_num = float(parsed["confidence"])
        if 0.0 <= c_num <= 1.0:
            conf_val = c_num

    return RootCauseResult(
        issue_id=issue_id,
        status="OK",
        root_cause=root_cause.strip(),
        affected_files=validated_files,
        explanation=explanation.strip(),
        confidence=conf_val,
        evidence=resolved_evidence,
        deterministic_finding=finding,
    ).to_dict()