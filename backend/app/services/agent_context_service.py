from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_CONTEXT_DB_PATH = Path("data") / "agent_context.sqlite"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_repository_fingerprint(repo_root: Path) -> str:
    root = Path(repo_root).resolve()
    if not root.exists() or not root.is_dir():
        return hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]

    hasher = hashlib.sha256()
    ignore_dirs = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules"}
    files = sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and not any(part in ignore_dirs for part in p.parts)
    )
    for file_path in files[:500]:
        rel = str(file_path.relative_to(root)).replace("\\", "/")
        stat = file_path.stat()
        hasher.update(f"{rel}:{stat.st_size}:{stat.st_mtime_ns}".encode("utf-8"))
    return hasher.hexdigest()[:24]


class AgentContextService:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_CONTEXT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_session_context (
                    session_id TEXT PRIMARY KEY,
                    repository_id TEXT NOT NULL,
                    repo_path TEXT,
                    evidence_fingerprint TEXT,
                    context_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_step_artifacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    repository_id TEXT NOT NULL,
                    step_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    evidence_fingerprint TEXT,
                    stale INTEGER NOT NULL DEFAULT 0,
                    output_ref TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(session_id, step_id)
                )
                """
            )
            conn.commit()

    def save_session_context(
        self,
        session_id: str,
        repository_id: str,
        context: Dict[str, Any],
        repo_path: Optional[str] = None,
        evidence_fingerprint: Optional[str] = None,
    ) -> Dict[str, Any]:
        fp = evidence_fingerprint
        if fp is None and repo_path:
            fp = compute_repository_fingerprint(Path(repo_path))
        now = _utc_now_iso()
        serialized = json.dumps(context, ensure_ascii=False, default=str)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_session_context (
                    session_id, repository_id, repo_path, evidence_fingerprint, context_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    repository_id = excluded.repository_id,
                    repo_path = COALESCE(excluded.repo_path, agent_session_context.repo_path),
                    evidence_fingerprint = COALESCE(excluded.evidence_fingerprint, agent_session_context.evidence_fingerprint),
                    context_json = excluded.context_json,
                    updated_at = excluded.updated_at
                """,
                (session_id, repository_id, repo_path, fp, serialized, now),
            )
            conn.commit()

        return {
            "session_id": session_id,
            "repository_id": repository_id,
            "evidence_fingerprint": fp,
            "context": dict(context),
            "updated_at": now,
        }

    def record_step_result(
        self,
        session_id: str,
        repository_id: str,
        step_id: str,
        tool_name: str,
        output: Dict[str, Any],
        repo_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        fp = compute_repository_fingerprint(Path(repo_path)) if repo_path else None
        now = _utc_now_iso()
        output_ref = f"artifact://{repository_id}/{session_id}/{step_id}"
        compact_summary: Dict[str, Any] = {"tool": tool_name}
        for k, v in (output or {}).items():
            if isinstance(v, (str, int, float, bool)) or v is None:
                compact_summary[k] = v
            elif isinstance(v, list):
                compact_summary[f"{k}_count"] = len(v)
            elif isinstance(v, dict):
                compact_summary[f"{k}_keys"] = sorted(list(v.keys()))[:10]

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_step_artifacts (
                    session_id, repository_id, step_id, tool_name, evidence_fingerprint,
                    stale, output_ref, summary_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
                ON CONFLICT(session_id, step_id) DO UPDATE SET
                    repository_id = excluded.repository_id,
                    tool_name = excluded.tool_name,
                    evidence_fingerprint = COALESCE(excluded.evidence_fingerprint, agent_step_artifacts.evidence_fingerprint),
                    stale = 0,
                    output_ref = excluded.output_ref,
                    summary_json = excluded.summary_json,
                    updated_at = excluded.updated_at
                """,
                (
                    session_id,
                    repository_id,
                    step_id,
                    tool_name,
                    fp,
                    output_ref,
                    json.dumps(compact_summary, ensure_ascii=False, default=str),
                    now,
                ),
            )
            conn.commit()

        return {
            "session_id": session_id,
            "repository_id": repository_id,
            "step_id": step_id,
            "output_ref": output_ref,
            "summary": compact_summary,
            "stale": False,
        }

    def load_session_context(
        self,
        session_id: str,
        repository_id: Optional[str] = None,
        current_repo_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM agent_session_context WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if row is None:
                return {
                    "session_id": session_id,
                    "repository_id": repository_id,
                    "context": {},
                    "reusable_steps": [],
                    "stale_steps": [],
                }
            if repository_id and row["repository_id"] != repository_id:
                raise PermissionError(
                    f"Session '{session_id}' belongs to repository '{row['repository_id']}', not '{repository_id}'."
                )

            stored_fp = row["evidence_fingerprint"]
            effective_repo_path = current_repo_path or row["repo_path"]
            current_fp = (
                compute_repository_fingerprint(Path(effective_repo_path))
                if effective_repo_path
                else stored_fp
            )
            is_stale = bool(stored_fp and current_fp and stored_fp != current_fp)

            step_rows = conn.execute(
                "SELECT * FROM agent_step_artifacts WHERE session_id = ? AND repository_id = ? ORDER BY id ASC",
                (session_id, row["repository_id"]),
            ).fetchall()

            reusable_steps: List[Dict[str, Any]] = []
            stale_steps: List[Dict[str, Any]] = []
            for sr in step_rows:
                item = {
                    "step_id": sr["step_id"],
                    "tool_name": sr["tool_name"],
                    "output_ref": sr["output_ref"],
                    "summary": json.loads(sr["summary_json"]),
                    "stale": bool(sr["stale"]) or is_stale,
                }
                if item["stale"]:
                    if not sr["stale"]:
                        conn.execute(
                            "UPDATE agent_step_artifacts SET stale = 1, updated_at = ? WHERE id = ?",
                            (_utc_now_iso(), sr["id"]),
                        )
                    stale_steps.append(item)
                else:
                    reusable_steps.append(item)

            if is_stale:
                conn.commit()

            ctx_data = json.loads(row["context_json"])
            if is_stale:
                ctx_data["stale_evidence"] = True

            return {
                "session_id": session_id,
                "repository_id": row["repository_id"],
                "evidence_fingerprint": current_fp,
                "stale_evidence": is_stale,
                "context": ctx_data,
                "reusable_steps": reusable_steps,
                "stale_steps": stale_steps,
            }