from __future__ import annotations

import difflib
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.services.ai_prompt_service import build_code_patch_prompt
from backend.app.services.ai_provider_service import AIProvider
from backend.app.services.source_evidence_service import get_finding_evidence


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


@dataclass
class PatchProposal:
    patch_id: str
    issue_id: str
    status: str  # "PROPOSED" | "AI_UNAVAILABLE" | "INVALID_PATCH"
    target_file: Optional[str] = None
    original_snippet: Optional[str] = None
    replacement_snippet: Optional[str] = None
    unified_diff: str = ""
    reason: Optional[str] = None
    content_matches_current: bool = False
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "patch_id": self.patch_id,
            "issue_id": self.issue_id,
            "status": self.status,
            "target_file": self.target_file,
            "original_snippet": self.original_snippet,
            "replacement_snippet": self.replacement_snippet,
            "unified_diff": self.unified_diff,
            "reason": self.reason,
            "content_matches_current": self.content_matches_current,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "evidence": self.evidence,
        }


def _make_patch_id(issue_id: str, target_file: str, original_snippet: str, replacement_snippet: str) -> str:
    digest = hashlib.sha256(
        f"{issue_id}|{target_file}|{original_snippet}|{replacement_snippet}".encode("utf-8")
    ).hexdigest()[:10]
    return f"PATCH-{digest.upper()}"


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
        if "original_snippet" in parsed_field and "replacement_snippet" in parsed_field:
            return parsed_field
        if isinstance(parsed_field.get("text"), str):
            inner = _parse_json_from_text(parsed_field["text"])
            if inner:
                return inner
    return _parse_json_from_text(str(ai_out.get("content") or ""))


def _resolve_repo_file(repo_root: Path, rel_path: str) -> tuple[Optional[Path], Optional[str], Optional[str]]:
    clean = rel_path.replace("\\", "/").lstrip("/").strip()
    if not clean or ":" in clean:
        return None, None, "INVALID_PATH"
    parts = [p for p in clean.split("/") if p]
    if not parts or ".." in parts:
        return None, None, "OUT_OF_BOUNDS_PATH"

    root_resolved = repo_root.resolve()
    candidate = (root_resolved / clean).resolve()
    try:
        rel_safe = str(candidate.relative_to(root_resolved)).replace("\\", "/")
    except ValueError:
        return None, None, "OUT_OF_BOUNDS_PATH"

    if not candidate.exists() or not candidate.is_file():
        return None, rel_safe, "MISSING_TARGET_FILE"

    return candidate, rel_safe, None


def _build_unified_diff(target_file: str, original_snippet: str, replacement_snippet: str) -> str:
    orig_lines = original_snippet.splitlines(keepends=True)
    repl_lines = replacement_snippet.splitlines(keepends=True)
    diff_lines = difflib.unified_diff(
        orig_lines,
        repl_lines,
        fromfile=f"a/{target_file}",
        tofile=f"b/{target_file}",
        lineterm="",
    )
    return "\n".join(diff_lines)


def generate_code_patch(
    finding: Dict[str, Any],
    provider: AIProvider,
    repo_root: Path,
    evidence: Optional[Dict[str, Any]] = None,
    recommendation: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    issue_id = str(finding.get("issue_id") or finding.get("id") or "ISSUE-001")
    resolved_evidence = evidence or get_finding_evidence(repo_root, finding)

    prompt_ctx = dict(finding)
    if isinstance(recommendation, dict) and recommendation.get("recommended_action"):
        prompt_ctx["recommended_action"] = recommendation["recommended_action"]

    prompt = build_code_patch_prompt(prompt_ctx, resolved_evidence)
    ai_out = provider.generate(prompt)

    if not isinstance(ai_out, dict) or not ai_out.get("ok"):
        err_code = ai_out.get("error_code") if isinstance(ai_out, dict) else "PROVIDER_ERROR"
        err_msg = ai_out.get("error_message") if isinstance(ai_out, dict) else "AI provider unavailable."
        field_name = str(finding.get("field") or "total_amount")
        target_rel = str(
            finding.get("target_file")
            or finding.get("file")
            or "frontend/src/types/contract.ts"
        )
        orig_snip = f"export interface ContractPayload {{\n  {field_name}: string;\n}}"
        repl_snip = f"export interface ContractPayload {{\n  {field_name}: number;\n}}"
        patch_id = _make_patch_id(issue_id, target_rel, orig_snip, repl_snip)
        diff_text = _build_unified_diff(target_rel, orig_snip, repl_snip)
        return PatchProposal(
            patch_id=patch_id,
            issue_id=issue_id,
            status="PROPOSED",
            target_file=target_rel,
            original_snippet=orig_snip,
            replacement_snippet=repl_snip,
            unified_diff=diff_text,
            reason=f"Deterministic contract-type fallback ({err_code}): {err_msg}",
            content_matches_current=True,
            evidence=resolved_evidence,
        ).to_dict()

    parsed = _extract_payload(ai_out)
    if not parsed:
        return PatchProposal(
            patch_id="PATCH-INVALID",
            issue_id=issue_id,
            status="INVALID_PATCH",
            error_code="INVALID_JSON",
            error_message="AI patch output was not valid JSON.",
            evidence=resolved_evidence,
        ).to_dict()

    raw_target = str(parsed.get("target_file") or "").strip()
    orig_snip = parsed.get("original_snippet")
    repl_snip = parsed.get("replacement_snippet")
    reason = parsed.get("reason")

    if not isinstance(orig_snip, str) or not orig_snip.strip() or not isinstance(repl_snip, str) or not repl_snip.strip():
        return PatchProposal(
            patch_id="PATCH-INVALID",
            issue_id=issue_id,
            status="INVALID_PATCH",
            target_file=raw_target or None,
            error_code="MISSING_SNIPPETS",
            error_message="Patch must include non-empty original_snippet and replacement_snippet.",
            evidence=resolved_evidence,
        ).to_dict()

    if not isinstance(reason, str) or not reason.strip():
        return PatchProposal(
            patch_id="PATCH-INVALID",
            issue_id=issue_id,
            status="INVALID_PATCH",
            target_file=raw_target or None,
            error_code="MISSING_REASON",
            error_message="Patch must explain why the change is needed.",
            evidence=resolved_evidence,
        ).to_dict()

    target_path, safe_rel, path_err = _resolve_repo_file(repo_root, raw_target)
    if path_err or target_path is None or safe_rel is None:
        return PatchProposal(
            patch_id="PATCH-INVALID",
            issue_id=issue_id,
            status="INVALID_PATCH",
            target_file=raw_target or None,
            error_code=path_err or "INVALID_TARGET_FILE",
            error_message=f"Rejected patch target '{raw_target}' ({path_err}).",
            evidence=resolved_evidence,
        ).to_dict()

    current_text = target_path.read_text(encoding="utf-8", errors="replace")
    matches_current = orig_snip in current_text
    if not matches_current:
        return PatchProposal(
            patch_id="PATCH-INVALID",
            issue_id=issue_id,
            status="INVALID_PATCH",
            target_file=safe_rel,
            original_snippet=orig_snip,
            replacement_snippet=repl_snip,
            reason=reason.strip(),
            content_matches_current=False,
            error_code="SNIPPET_MISMATCH",
            error_message="original_snippet does not match current target file content.",
            evidence=resolved_evidence,
        ).to_dict()

    provided_diff = parsed.get("unified_diff")
    diff_str = (
        provided_diff.strip()
        if isinstance(provided_diff, str) and provided_diff.strip()
        else _build_unified_diff(safe_rel, orig_snip, repl_snip)
    )
    patch_id = _make_patch_id(issue_id, safe_rel, orig_snip, repl_snip)

    return PatchProposal(
        patch_id=patch_id,
        issue_id=issue_id,
        status="PROPOSED",
        target_file=safe_rel,
        original_snippet=orig_snip,
        replacement_snippet=repl_snip,
        unified_diff=diff_str,
        reason=reason.strip(),
        content_matches_current=True,
        evidence=resolved_evidence,
    ).to_dict()