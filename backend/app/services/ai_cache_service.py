from __future__ import annotations

import contextlib
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Optional

from backend.app.services.ai_prompt_service import PROMPT_VERSION


DEFAULT_CACHE_DB_PATH = Path("data") / "ai_cache.sqlite"


def compute_evidence_fingerprint(
    finding: Dict[str, Any],
    evidence: Optional[Dict[str, Any]] = None,
) -> str:
    canonical_obj = {
        "finding": {
            "issue_id": finding.get("issue_id") or finding.get("id") or "",
            "issue": finding.get("issue") or "",
            "method": finding.get("method") or "",
            "endpoint": finding.get("endpoint") or "",
            "field": finding.get("field") or finding.get("field_name") or "",
            "backend_type": finding.get("backend_type") or "",
            "frontend_type": finding.get("frontend_type") or "",
            "evidence": finding.get("evidence") or {},
        },
        "source_snippets": evidence or {},
    }
    encoded = json.dumps(canonical_obj, sort_keys=True, ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_cache_key(
    provider_name: str,
    model_name: str,
    mode: str,
    finding: Dict[str, Any],
    evidence: Optional[Dict[str, Any]] = None,
    prompt_version: str = PROMPT_VERSION,
) -> str:
    issue_id = str(finding.get("issue_id") or finding.get("id") or "ISSUE-001")
    fingerprint = compute_evidence_fingerprint(finding, evidence)
    raw = (
        f"{provider_name.strip().lower()}|{model_name.strip().lower()}|"
        f"v={prompt_version}|mode={mode.strip()}|issue={issue_id}|fp={fingerprint}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AICacheService:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_CACHE_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS ai_response_cache (
                        cache_key TEXT PRIMARY KEY,
                        provider TEXT NOT NULL,
                        model TEXT NOT NULL,
                        prompt_version TEXT NOT NULL,
                        mode TEXT NOT NULL,
                        issue_id TEXT NOT NULL,
                        evidence_fingerprint TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )

    def get(self, cache_key: str) -> Optional[Dict[str, Any]]:
        with contextlib.closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT payload_json FROM ai_response_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if not row:
            return None
        try:
            data = json.loads(row["payload_json"])
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None

    def set(
        self,
        cache_key: str,
        provider_name: str,
        model_name: str,
        mode: str,
        issue_id: str,
        evidence_fingerprint: str,
        payload: Dict[str, Any],
        prompt_version: str = PROMPT_VERSION,
    ) -> None:
        serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        now_ts = time.time()
        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO ai_response_cache (
                        cache_key, provider, model, prompt_version, mode,
                        issue_id, evidence_fingerprint, payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cache_key,
                        provider_name.strip().lower(),
                        model_name.strip().lower(),
                        prompt_version,
                        mode.strip(),
                        issue_id,
                        evidence_fingerprint,
                        serialized,
                        now_ts,
                    ),
                )

    def invalidate(self, cache_key: str) -> bool:
        with contextlib.closing(self._connect()) as conn:
            with conn:
                cur = conn.execute("DELETE FROM ai_response_cache WHERE cache_key = ?", (cache_key,))
                return cur.rowcount > 0

    def count(self) -> int:
        with contextlib.closing(self._connect()) as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM ai_response_cache").fetchone()
        return int(row["cnt"]) if row else 0