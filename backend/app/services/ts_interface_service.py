from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class TSField:
    name: str
    ts_type: str
    optional: bool = False


@dataclass
class TSInterfaceDef:
    name: str
    kind: str
    file_path: str
    line_number: int
    fields: List[TSField] = field(default_factory=list)
    extends: List[str] = field(default_factory=list)


_INTERFACE_RE = re.compile(
    r"\b(?:export\s+)?interface\s+([A-Za-z_][\w]*)(?:\s+extends\s+([^{]+))?\s*\{([\s\S]*?)\}",
    re.MULTILINE,
)
_TYPE_ALIAS_OBJ_RE = re.compile(
    r"\b(?:export\s+)?type\s+([A-Za-z_][\w]*)\s*=\s*\{([\s\S]*?)\}",
    re.MULTILINE,
)
_FIELD_LINE_RE = re.compile(
    r"^\s*(?:readonly\s+)?([A-Za-z_$][\w$]*)(\?)?\s*:\s*([^;,\n]+)"
)


def _parse_fields(block: str) -> List[TSField]:
    parsed: List[TSField] = []
    for line in block.splitlines():
        clean = line.split("//", 1)[0].strip()
        if not clean:
            continue
        fm = _FIELD_LINE_RE.match(clean)
        if fm:
            parsed.append(
                TSField(
                    name=fm.group(1),
                    optional=bool(fm.group(2)),
                    ts_type=fm.group(3).strip().rstrip(","),
                )
            )
    return parsed


def extract_ts_interfaces_from_text(content: str, rel_path: str = "types.ts") -> List[TSInterfaceDef]:
    defs: List[TSInterfaceDef] = []

    for m in _INTERFACE_RE.finditer(content):
        name = m.group(1)
        extends_raw = m.group(2)
        extends = [e.strip() for e in extends_raw.split(",") if e.strip()] if extends_raw else []
        line_no = content[: m.start()].count("\n") + 1
        defs.append(
            TSInterfaceDef(
                name=name,
                kind="interface",
                file_path=rel_path,
                line_number=line_no,
                fields=_parse_fields(m.group(3)),
                extends=extends,
            )
        )

    for m in _TYPE_ALIAS_OBJ_RE.finditer(content):
        name = m.group(1)
        line_no = content[: m.start()].count("\n") + 1
        defs.append(
            TSInterfaceDef(
                name=name,
                kind="type",
                file_path=rel_path,
                line_number=line_no,
                fields=_parse_fields(m.group(2)),
            )
        )

    return defs


def extract_ts_interfaces_from_file(file_path: Path, repo_root: Path) -> List[TSInterfaceDef]:
    content = file_path.read_text(encoding="utf-8", errors="ignore")
    rel_path = str(file_path.relative_to(repo_root)).replace("\\", "/")
    return extract_ts_interfaces_from_text(content, rel_path=rel_path)


def extract_ts_interfaces(repo_dir: Path, frontend_files: Optional[List[Path]] = None) -> Dict[str, TSInterfaceDef]:
    registry: Dict[str, TSInterfaceDef] = {}
    ignore_dirs = {"node_modules", ".git", "dist", "build", ".next", "__pycache__", ".venv", "venv"}

    if frontend_files is None:
        candidate_files = [
            p for p in repo_dir.rglob("*")
            if p.is_file()
            and p.suffix in {".ts", ".tsx"}
            and not any(part in ignore_dirs for part in p.parts)
        ]
    else:
        candidate_files = [f for f in frontend_files if f.suffix in {".ts", ".tsx"}]

    for f in candidate_files:
        for item in extract_ts_interfaces_from_file(f, repo_dir):
            registry[item.name] = item
    return registry