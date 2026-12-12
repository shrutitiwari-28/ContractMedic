from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class ExtractedAxiosCall:
    method: str
    url: str
    file_path: str
    line_number: int
    response_type: Optional[str] = None
    has_payload: bool = False
    has_params: bool = False
    raw_snippet: str = ""
    extra_meta: Dict[str, str] = field(default_factory=dict)


_INSTANCE_RE = re.compile(
    r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*axios\.create\s*\(\s*(\{[\s\S]*?\})\s*\)"
)
_BASE_URL_RE = re.compile(r"""baseURL\s*:\s*["'`]([^"'`]+)["'`]""")

_METHOD_CALL_RE = re.compile(
    r"""\b([A-Za-z_$][\w$]*)\s*\.\s*(get|post|put|patch|delete|head|options)\s*(?:<([^>]+)>)?\s*\(\s*([^,)]*)(?:\s*,\s*([\s\S]*?))?\s*\)""",
    re.IGNORECASE,
)

_CONFIG_CALL_RE = re.compile(
    r"""\b(axios|[A-Za-z_$][\w$]*)\s*(?:<([^>]+)>)?\s*\(\s*(\{[\s\S]*?\})\s*\)"""
)
_URL_PROP_RE = re.compile(r"""\burl\s*:\s*["'`]([^"'`]+)["'`]""")
_METHOD_PROP_RE = re.compile(r"""\bmethod\s*:\s*["'`](get|post|put|patch|delete)["'`]""", re.IGNORECASE)


def _join_urls(base_url: Optional[str], path: str) -> str:
    clean_path = path.strip().strip("'\"`")
    if not base_url:
        return clean_path
    return f"{base_url.rstrip('/')}/{clean_path.lstrip('/')}"


def extract_axios_calls_from_text(content: str, rel_path: str = "inline.tsx") -> List[ExtractedAxiosCall]:
    results: List[ExtractedAxiosCall] = []
    instances: Dict[str, Optional[str]] = {"axios": None}

    for m in _INSTANCE_RE.finditer(content):
        var_name = m.group(1)
        body = m.group(2)
        base_m = _BASE_URL_RE.search(body)
        instances[var_name] = base_m.group(1) if base_m else None

    for m in _METHOD_CALL_RE.finditer(content):
        client_name = m.group(1)
        if client_name not in instances:
            continue
        method = m.group(2).upper()
        resp_type = m.group(3).strip() if m.group(3) else None
        raw_url = m.group(4).strip()
        args_tail = m.group(5) or ""

        if not raw_url.startswith(("'", '"', "`")):
            continue

        line_no = content[: m.start()].count("\n") + 1
        full_url = _join_urls(instances[client_name], raw_url)
        has_payload = method in {"POST", "PUT", "PATCH"} and bool(args_tail.strip())
        has_params = "params" in args_tail

        results.append(
            ExtractedAxiosCall(
                method=method,
                url=full_url,
                file_path=rel_path,
                line_number=line_no,
                response_type=resp_type,
                has_payload=has_payload,
                has_params=has_params,
                raw_snippet=m.group(0).strip()[:200],
            )
        )

    for m in _CONFIG_CALL_RE.finditer(content):
        client_name = m.group(1)
        if client_name not in instances:
            continue
        resp_type = m.group(2).strip() if m.group(2) else None
        cfg_body = m.group(3)
        url_m = _URL_PROP_RE.search(cfg_body)
        if not url_m:
            continue
        method_m = _METHOD_PROP_RE.search(cfg_body)
        method = method_m.group(1).upper() if method_m else "GET"
        line_no = content[: m.start()].count("\n") + 1
        full_url = _join_urls(instances[client_name], url_m.group(1))

        results.append(
            ExtractedAxiosCall(
                method=method,
                url=full_url,
                file_path=rel_path,
                line_number=line_no,
                response_type=resp_type,
                has_payload=("data:" in cfg_body or "data :" in cfg_body),
                has_params=("params:" in cfg_body or "params :" in cfg_body),
                raw_snippet=m.group(0).strip()[:200],
            )
        )

    return results


def extract_axios_calls_from_file(file_path: Path, repo_root: Path) -> List[ExtractedAxiosCall]:
    content = file_path.read_text(encoding="utf-8", errors="ignore")
    rel_path = str(file_path.relative_to(repo_root)).replace("\\", "/")
    return extract_axios_calls_from_text(content, rel_path=rel_path)


def extract_axios_from_directory(repo_dir: Path, frontend_files: Optional[List[Path]] = None) -> List[ExtractedAxiosCall]:
    calls: List[ExtractedAxiosCall] = []
    ignore_dirs = {"node_modules", ".git", "dist", "build", ".next", "__pycache__", ".venv", "venv"}

    if frontend_files is None:
        candidate_files = [
            p for p in repo_dir.rglob("*")
            if p.is_file()
            and p.suffix in {".ts", ".tsx", ".js", ".jsx"}
            and not any(part in ignore_dirs for part in p.parts)
        ]
    else:
        candidate_files = [f for f in frontend_files if f.suffix in {".ts", ".tsx", ".js", ".jsx"}]

    for f in candidate_files:
        calls.extend(extract_axios_calls_from_file(f, repo_dir))
    return calls
