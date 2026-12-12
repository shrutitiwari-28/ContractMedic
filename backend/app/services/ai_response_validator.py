from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


MAX_RESPONSE_BYTES = 65_536
MAX_SNIPPET_LENGTH = 8_000

SUPPORTED_ISSUE_TYPES = {
    "METHOD_MISMATCH",
    "MISSING_ENDPOINT",
    "PARAM_MISMATCH",
    "TYPE_MISMATCH",
    "MISSING_FIELD",
    "EXTRA_FIELD",
}

ALLOWED_PATCH_OPERATIONS = {"replace", "modify_snippet", "update_contract"}
FORBIDDEN_OPERATION_TOKENS = {"delete", "remove", "unlink", "exec", "shell", "eval", "chmod", "rm"}


@dataclass
class ValidationResult:
    valid: bool
    mode: str
    errors: List[str] = field(default_factory=list)
    sanitized_data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "mode": self.mode,
            "errors": self.errors,
            "sanitized_data": self.sanitized_data,
        }


def is_valid_repo_path(path_value: Any) -> bool:
    if not isinstance(path_value, str):
        return False
    clean = path_value.replace("\\", "/").strip()
    if not clean or clean.startswith("/") or ":" in clean or "\x00" in clean:
        return False
    parts = [p for p in clean.split("/") if p]
    if not parts or ".." in parts or "." in parts:
        return False
    return True


def _check_size(payload: Dict[str, Any], errors: List[str]) -> None:
    encoded_len = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    if encoded_len > MAX_RESPONSE_BYTES:
        errors.append(f"Response size ({encoded_len} bytes) exceeds maximum ({MAX_RESPONSE_BYTES} bytes).")


def _check_issue_and_type(
    payload: Dict[str, Any],
    expected_issue_id: Optional[str],
    errors: List[str],
) -> None:
    issue_id = payload.get("issue_id")
    if expected_issue_id:
        if not isinstance(issue_id, str) or issue_id.strip() != expected_issue_id.strip():
            errors.append(f"Invalid or mismatched issue_id '{issue_id}' (expected '{expected_issue_id}').")
    elif issue_id is not None and (not isinstance(issue_id, str) or not issue_id.strip()):
        errors.append("issue_id must be a non-empty string when provided.")

    issue_type = payload.get("issue_type") or payload.get("issue")
    if issue_type is not None:
        if not isinstance(issue_type, str) or issue_type.strip().upper() not in SUPPORTED_ISSUE_TYPES:
            errors.append(f"Unsupported issue_type '{issue_type}'.")


def validate_ai_response(
    mode: str,
    payload: Any,
    expected_issue_id: Optional[str] = None,
) -> Dict[str, Any]:
    errors: List[str] = []

    if not isinstance(payload, dict):
        return ValidationResult(
            valid=False,
            mode=mode,
            errors=["AI response payload must be a JSON object."],
        ).to_dict()

    _check_size(payload, errors)
    _check_issue_and_type(payload, expected_issue_id, errors)

    sanitized: Dict[str, Any] = dict(payload)
    if expected_issue_id and not sanitized.get("issue_id"):
        sanitized["issue_id"] = expected_issue_id.strip()

    if mode == "root_cause":
        rc = payload.get("root_cause")
        exp = payload.get("explanation")
        if not isinstance(rc, str) or not rc.strip():
            errors.append("root_cause must be a non-empty string.")
        elif len(rc) > MAX_SNIPPET_LENGTH:
            errors.append("root_cause exceeds maximum allowed length.")
        if not isinstance(exp, str) or not exp.strip():
            errors.append("explanation must be a non-empty string.")
        elif len(exp) > MAX_SNIPPET_LENGTH:
            errors.append("explanation exceeds maximum allowed length.")

        files = payload.get("affected_files")
        if files is not None:
            if not isinstance(files, list) or not all(is_valid_repo_path(f) for f in files):
                errors.append("affected_files must be a list of valid repository-relative paths.")

        conf = payload.get("confidence")
        if conf is not None:
            if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not (0.0 <= float(conf) <= 1.0):
                errors.append("confidence must be a number between 0.0 and 1.0.")

    elif mode == "repair_recommendation":
        action = payload.get("recommended_action")
        reason = payload.get("reason")
        side = payload.get("target_side")
        target_file = payload.get("target_file")

        if not isinstance(action, str) or not action.strip():
            errors.append("recommended_action must be a non-empty string.")
        if not isinstance(reason, str) or not reason.strip():
            errors.append("reason must be a non-empty string.")
        if side not in {"frontend", "backend", "both"}:
            errors.append("target_side must be one of 'frontend', 'backend', or 'both'.")
        if not is_valid_repo_path(target_file):
            errors.append("target_file must be a valid repository-relative path.")

        req_approval = payload.get("requires_approval")
        if req_approval is False:
            errors.append("Autonomous repairs must require human approval (requires_approval cannot be false).")
        sanitized["requires_approval"] = True

    elif mode == "code_patch":
        op = str(payload.get("operation") or "replace").strip().lower()
        op_lower_tokens = set(op.replace("-", "_").split("_"))
        if op_lower_tokens & FORBIDDEN_OPERATION_TOKENS or op not in ALLOWED_PATCH_OPERATIONS:
            errors.append(f"Disallowed or unsafe patch operation '{op}'.")

        target_file = payload.get("target_file")
        orig = payload.get("original_snippet")
        repl = payload.get("replacement_snippet")
        reason = payload.get("reason")

        if not is_valid_repo_path(target_file):
            errors.append("target_file must be a valid repository-relative path.")
        if not isinstance(orig, str) or not orig.strip():
            errors.append("original_snippet must be a non-empty string.")
        elif len(orig) > MAX_SNIPPET_LENGTH:
            errors.append("original_snippet exceeds maximum snippet length.")
        if not isinstance(repl, str) or not repl.strip():
            errors.append("replacement_snippet must be a non-empty string.")
        elif len(repl) > MAX_SNIPPET_LENGTH:
            errors.append("replacement_snippet exceeds maximum snippet length.")
        if not isinstance(reason, str) or not reason.strip():
            errors.append("reason must be a non-empty string.")

    elif mode == "regression_test":
        test_file = payload.get("test_file")
        framework = str(payload.get("framework") or "").strip().lower()
        test_name = payload.get("test_name")
        test_code = payload.get("test_code")

        if not is_valid_repo_path(test_file):
            errors.append("test_file must be a valid repository-relative path.")
        if framework not in {"pytest", "vitest", "jest", "unittest"}:
            errors.append("framework must be one of pytest, vitest, jest, or unittest.")
        if not isinstance(test_name, str) or not test_name.strip():
            errors.append("test_name must be a non-empty string.")
        if not isinstance(test_code, str) or not test_code.strip():
            errors.append("test_code must be a non-empty string.")
        elif len(test_code) > MAX_SNIPPET_LENGTH:
            errors.append("test_code exceeds maximum allowed length.")

    else:
        errors.append(f"Unknown validation mode '{mode}'.")

    return ValidationResult(
        valid=len(errors) == 0,
        mode=mode,
        errors=errors,
        sanitized_data=sanitized if not errors else {},
    ).to_dict()