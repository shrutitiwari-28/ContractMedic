from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional


@dataclass
class PatchApplicationResult:
    patch_id: str
    issue_id: str
    status: str  # "APPLIED" | "APPROVAL_REQUIRED" | "REJECTED" | "ROLLED_BACK"
    target_file: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    previous_content: Optional[str] = None
    applied_content: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "patch_id": self.patch_id,
            "issue_id": self.issue_id,
            "status": self.status,
            "target_file": self.target_file,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "previous_content": self.previous_content,
            "applied_content": self.applied_content,
            "metadata": self.metadata,
        }


def _resolve_target_file(repo_root: Path, rel_path: Any) -> tuple[Optional[Path], Optional[str], Optional[str]]:
    if not isinstance(rel_path, str):
        return None, None, "INVALID_TARGET_FILE"
    clean = rel_path.replace("\\", "/").lstrip("/").strip()
    if not clean or ":" in clean or "\x00" in clean:
        return None, None, "INVALID_TARGET_FILE"
    parts = [p for p in clean.split("/") if p]
    if not parts or ".." in parts or "." in parts:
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


def apply_patch_proposal(
    repo_root: Path,
    proposal: Dict[str, Any],
    approved: bool = False,
    approved_by: str = "human_reviewer",
) -> Dict[str, Any]:
    patch_id = str(proposal.get("patch_id") or "PATCH-UNKNOWN")
    issue_id = str(proposal.get("issue_id") or "ISSUE-UNKNOWN")

    if not approved:
        return PatchApplicationResult(
            patch_id=patch_id,
            issue_id=issue_id,
            status="APPROVAL_REQUIRED",
            target_file=str(proposal.get("target_file") or "") or None,
            error_code="APPROVAL_REQUIRED",
            error_message="Patch application blocked: explicit human approval is required.",
        ).to_dict()

    if proposal.get("status") not in (None, "PROPOSED"):
        return PatchApplicationResult(
            patch_id=patch_id,
            issue_id=issue_id,
            status="REJECTED",
            target_file=str(proposal.get("target_file") or "") or None,
            error_code="INVALID_PROPOSAL_STATUS",
            error_message=f"Cannot apply patch with status '{proposal.get('status')}'.",
        ).to_dict()

    target_path, safe_rel, path_err = _resolve_target_file(repo_root, proposal.get("target_file"))
    if path_err or target_path is None or safe_rel is None:
        return PatchApplicationResult(
            patch_id=patch_id,
            issue_id=issue_id,
            status="REJECTED",
            target_file=str(proposal.get("target_file") or "") or None,
            error_code=path_err or "INVALID_TARGET_FILE",
            error_message=f"Patch rejected due to target file check ({path_err}).",
        ).to_dict()

    orig_snip = proposal.get("original_snippet")
    repl_snip = proposal.get("replacement_snippet")
    if not isinstance(orig_snip, str) or not orig_snip or not isinstance(repl_snip, str):
        return PatchApplicationResult(
            patch_id=patch_id,
            issue_id=issue_id,
            status="REJECTED",
            target_file=safe_rel,
            error_code="INVALID_SNIPPETS",
            error_message="Patch proposal missing valid original_snippet or replacement_snippet.",
        ).to_dict()

    current_text = target_path.read_text(encoding="utf-8", errors="replace")
    match_count = current_text.count(orig_snip)
    if match_count == 0:
        return PatchApplicationResult(
            patch_id=patch_id,
            issue_id=issue_id,
            status="REJECTED",
            target_file=safe_rel,
            error_code="SNIPPET_NOT_FOUND",
            error_message="original_snippet no longer matches target file content.",
        ).to_dict()

    if match_count > 1:
        return PatchApplicationResult(
            patch_id=patch_id,
            issue_id=issue_id,
            status="REJECTED",
            target_file=safe_rel,
            error_code="AMBIGUOUS_SNIPPET",
            error_message=f"original_snippet matched {match_count} locations; refusing ambiguous edit.",
        ).to_dict()

    updated_text = current_text.replace(orig_snip, repl_snip, 1)
    target_path.write_text(updated_text, encoding="utf-8")

    return PatchApplicationResult(
        patch_id=patch_id,
        issue_id=issue_id,
        status="APPLIED",
        target_file=safe_rel,
        previous_content=current_text,
        applied_content=updated_text,
        metadata={"approved_by": approved_by, "replacements": 1},
    ).to_dict()


def rollback_patch(repo_root: Path, application_result: Dict[str, Any]) -> Dict[str, Any]:
    patch_id = str(application_result.get("patch_id") or "PATCH-UNKNOWN")
    issue_id = str(application_result.get("issue_id") or "ISSUE-UNKNOWN")
    prev_content = application_result.get("previous_content")

    target_path, safe_rel, path_err = _resolve_target_file(repo_root, application_result.get("target_file"))
    if path_err or target_path is None or safe_rel is None:
        return PatchApplicationResult(
            patch_id=patch_id,
            issue_id=issue_id,
            status="REJECTED",
            error_code=path_err or "INVALID_TARGET_FILE",
            error_message="Rollback failed: target file invalid or missing.",
        ).to_dict()

    if not isinstance(prev_content, str):
        return PatchApplicationResult(
            patch_id=patch_id,
            issue_id=issue_id,
            status="REJECTED",
            target_file=safe_rel,
            error_code="MISSING_SNAPSHOT",
            error_message="Rollback failed: no previous_content snapshot available.",
        ).to_dict()

    target_path.write_text(prev_content, encoding="utf-8")
    return PatchApplicationResult(
        patch_id=patch_id,
        issue_id=issue_id,
        status="ROLLED_BACK",
        target_file=safe_rel,
        applied_content=prev_content,
        metadata={"restored": True},
    ).to_dict()