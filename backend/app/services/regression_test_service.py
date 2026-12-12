from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.services.ai_prompt_service import build_regression_test_prompt
from backend.app.services.ai_provider_service import AIProvider
from backend.app.services.source_evidence_service import get_finding_evidence


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_ALLOWED_FRAMEWORKS = {"pytest", "vitest", "jest", "unittest"}


@dataclass
class RegressionTestResult:
    issue_id: str
    status: str  # "OK" | "AI_UNAVAILABLE" | "INVALID_AI_OUTPUT"
    test_file: Optional[str] = None
    framework: Optional[str] = None
    test_name: Optional[str] = None
    test_code: Optional[str] = None
    verifies: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "status": self.status,
            "test_file": self.test_file,
            "framework": self.framework,
            "test_name": self.test_name,
            "test_code": self.test_code,
            "verifies": self.verifies,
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
        if "test_code" in parsed_field:
            return parsed_field
        if isinstance(parsed_field.get("text"), str):
            inner = _parse_json_from_text(parsed_field["text"])
            if inner:
                return inner
    return _parse_json_from_text(str(ai_out.get("content") or ""))


def _is_safe_test_path(path_str: str) -> bool:
    clean = path_str.replace("\\", "/").lstrip("/").strip()
    if not clean or ":" in clean:
        return False
    parts = [p for p in clean.split("/") if p]
    return bool(parts) and ".." not in parts


def generate_regression_test(
    finding: Dict[str, Any],
    provider: AIProvider,
    repo_root: Optional[Path] = None,
    evidence: Optional[Dict[str, Any]] = None,
    patch_proposal: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    issue_id = str(finding.get("issue_id") or finding.get("id") or "ISSUE-001")

    if evidence is not None:
        resolved_evidence = evidence
    elif repo_root is not None:
        resolved_evidence = get_finding_evidence(repo_root, finding)
    else:
        resolved_evidence = {"frontend": {"status": "MISSING"}, "backend": {"status": "MISSING"}}

    prompt_ctx = dict(finding)
    if isinstance(patch_proposal, dict) and patch_proposal.get("patch_id"):
        prompt_ctx["patch_id"] = patch_proposal["patch_id"]

    prompt = build_regression_test_prompt(prompt_ctx, resolved_evidence)
    ai_out = provider.generate(prompt)

    if not isinstance(ai_out, dict) or not ai_out.get("ok"):
        err_code = ai_out.get("error_code") if isinstance(ai_out, dict) else "PROVIDER_ERROR"
        err_msg = ai_out.get("error_message") if isinstance(ai_out, dict) else "AI provider unavailable."
        return RegressionTestResult(
            issue_id=issue_id,
            status="AI_UNAVAILABLE",
            error_code=str(err_code or "AI_UNAVAILABLE"),
            error_message=str(err_msg or "Regression test generation unavailable."),
            evidence=resolved_evidence,
        ).to_dict()

    parsed = _extract_payload(ai_out)
    if not parsed:
        return RegressionTestResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            error_code="INVALID_JSON",
            error_message="AI regression test output was not valid JSON.",
            evidence=resolved_evidence,
        ).to_dict()

    raw_file = str(parsed.get("test_file") or "").strip().replace("\\", "/").lstrip("/")
    raw_fw = str(parsed.get("framework") or "pytest").strip().lower()
    raw_name = str(parsed.get("test_name") or "").strip()
    raw_code = parsed.get("test_code")
    raw_verifies = str(parsed.get("verifies") or "").strip()

    if not _is_safe_test_path(raw_file):
        return RegressionTestResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            error_code="INVALID_TEST_FILE",
            error_message="Regression test file path is missing or outside repository.",
            evidence=resolved_evidence,
        ).to_dict()

    if raw_fw not in _ALLOWED_FRAMEWORKS:
        return RegressionTestResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            error_code="UNSUPPORTED_FRAMEWORK",
            error_message=f"Unsupported test framework '{raw_fw}'.",
            evidence=resolved_evidence,
        ).to_dict()

    if not raw_name or not isinstance(raw_code, str) or not raw_code.strip():
        return RegressionTestResult(
            issue_id=issue_id,
            status="INVALID_AI_OUTPUT",
            error_code="MISSING_TEST_DEFINITION",
            error_message="Regression test must include test_name and non-empty test_code.",
            evidence=resolved_evidence,
        ).to_dict()

    issue_type = str(finding.get("issue") or "CONTRACT_MISMATCH")
    endpoint = str(finding.get("endpoint") or "/")
    verifies_text = raw_verifies or f"{issue_type} contract on {endpoint}"

    return RegressionTestResult(
        issue_id=issue_id,
        status="OK",
        test_file=raw_file,
        framework=raw_fw,
        test_name=raw_name,
        test_code=raw_code.strip(),
        verifies=verifies_text,
        evidence=resolved_evidence,
    ).to_dict()