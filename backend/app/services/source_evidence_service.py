from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional


MAX_FILE_BYTES = 250_000
MAX_SNIPPET_CHARS = 2_000
DEFAULT_CONTEXT_LINES = 4

_SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|token|password|passwd|authorization)\s*[:=]\s*['\"][^'\"]+['\"]"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bsk-[0-9A-Za-z]{16,}\b"),
    re.compile(r"\bghp_[0-9A-Za-z]{20,}\b"),
]


@dataclass
class SideEvidence:
    file: Optional[str] = None
    line: Optional[int] = None
    code: str = ""
    status: str = "MISSING"  # "OK" | "MISSING" | "OUT_OF_BOUNDS" | "OVERSIZED" | "NOT_FOUND"
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "code": self.code,
            "status": self.status,
            "error": self.error,
        }


@dataclass
class FindingEvidence:
    frontend: SideEvidence = field(default_factory=SideEvidence)
    backend: SideEvidence = field(default_factory=field_factory_side := lambda: SideEvidence())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "frontend": self.frontend.to_dict(),
            "backend": self.backend.to_dict(),
        }


def _redact_secrets(text: str) -> str:
    redacted = text
    for pat in _SECRET_PATTERNS:
        redacted = pat.sub("[REDACTED_SECRET]", redacted)
    return redacted


def _parse_location(loc: Optional[str]) -> tuple[Optional[str], Optional[int]]:
    if not loc or not isinstance(loc, str):
        return None, None
    if ":" not in loc:
        return loc.strip(), None
    parts = loc.rsplit(":", 1)
    file_part = parts[0].strip()
    try:
        line_no = int(parts[1].strip())
    except ValueError:
        line_no = None
    return file_part or None, line_no


def _resolve_within_repo(repo_root: Path, rel_path: str) -> tuple[Optional[Path], Optional[str]]:
    clean_rel = rel_path.replace("\\", "/").lstrip("/")
    if not clean_rel or ".." in Path(clean_rel).parts:
        return None, "Path rejected: outside repository or invalid."

    root_resolved = repo_root.resolve()
    candidate = (root_resolved / clean_rel).resolve()

    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None, "Path rejected: escapes repository root."

    return candidate, None


def extract_snippet_from_repo(
    repo_root: Path,
    location: Optional[str],
    context_lines: int = DEFAULT_CONTEXT_LINES,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_snippet_chars: int = MAX_SNIPPET_CHARS,
) -> SideEvidence:
    rel_file, line_no = _parse_location(location)
    if not rel_file:
        return SideEvidence(file=None, line=line_no, code="", status="MISSING", error="No file location provided.")

    resolved_path, path_err = _resolve_within_repo(repo_root, rel_file)
    if path_err or resolved_path is None:
        return SideEvidence(file=rel_file, line=line_no, code="", status="OUT_OF_BOUNDS", error=path_err)

    if not resolved_path.exists() or not resolved_path.is_file():
        return SideEvidence(file=rel_file, line=line_no, code="", status="NOT_FOUND", error="Source file does not exist.")

    file_size = resolved_path.stat().st_size
    if file_size > max_file_bytes:
        return SideEvidence(
            file=rel_file,
            line=line_no,
            code="",
            status="OVERSIZED",
            error=f"File size ({file_size} bytes) exceeds limit ({max_file_bytes} bytes).",
        )

    raw_text = resolved_path.read_text(encoding="utf-8", errors="replace")
    lines = raw_text.splitlines()
    if not lines:
        return SideEvidence(file=rel_file, line=line_no, code="", status="OK", error=None)

    target_idx = 0
    if line_no is not None and line_no > 0:
        target_idx = min(line_no - 1, len(lines) - 1)

    start_idx = max(0, target_idx - max(0, context_lines))
    end_idx = min(len(lines), target_idx + max(0, context_lines) + 1)

    numbered_lines = [f"{idx + 1}: {lines[idx]}" for idx in range(start_idx, end_idx)]
    snippet = _redact_secrets("\n".join(numbered_lines))
    if len(snippet) > max_snippet_chars:
        snippet = snippet[:max_snippet_chars] + "\n... [TRUNCATED]"

    safe_rel = str(resolved_path.relative_to(repo_root.resolve())).replace("\\", "/")
    return SideEvidence(
        file=safe_rel,
        line=line_no or (target_idx + 1),
        code=snippet,
        status="OK",
        error=None,
    )


def get_finding_evidence(
    repo_root: Path,
    finding: Dict[str, Any],
    context_lines: int = DEFAULT_CONTEXT_LINES,
) -> Dict[str, Any]:
    fe_loc = finding.get("frontend_location")
    be_loc = finding.get("backend_location")

    fe_ev = extract_snippet_from_repo(repo_root, fe_loc, context_lines=context_lines)
    be_ev = extract_snippet_from_repo(repo_root, be_loc, context_lines=context_lines)

    return FindingEvidence(frontend=fe_ev, backend=be_ev).to_dict()