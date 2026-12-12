from __future__ import annotations

import contextlib
import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_HISTORY_DB_PATH = Path("data") / "repair_history.sqlite"


class RepairHistoryService:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_HISTORY_DB_PATH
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
                    CREATE TABLE IF NOT EXISTS repair_audit_events (
                        event_id TEXT PRIMARY KEY,
                        issue_id TEXT NOT NULL,
                        patch_id TEXT,
                        event_type TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        status TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_repair_issue_id
                    ON repair_audit_events (issue_id)
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_repair_patch_id
                    ON repair_audit_events (patch_id)
                    """
                )

    def record_event(
        self,
        issue_id: str,
        event_type: str,
        status: str,
        payload: Optional[Dict[str, Any]] = None,
        patch_id: Optional[str] = None,
        actor: str = "system",
    ) -> Dict[str, Any]:
        event_id = f"EVT-{uuid.uuid4().hex[:12].upper()}"
        created_at = time.time()
        safe_payload = payload if isinstance(payload, dict) else {}
        serialized = json.dumps(safe_payload, ensure_ascii=False, default=str)

        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO repair_audit_events (
                        event_id, issue_id, patch_id, event_type, actor, status, payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event_id,
                        str(issue_id),
                        str(patch_id) if patch_id else None,
                        str(event_type).upper(),
                        str(actor),
                        str(status).upper(),
                        serialized,
                        created_at,
                    ),
                )

        return {
            "event_id": event_id,
            "issue_id": str(issue_id),
            "patch_id": str(patch_id) if patch_id else None,
            "event_type": str(event_type).upper(),
            "actor": str(actor),
            "status": str(status).upper(),
            "payload": safe_payload,
            "created_at": created_at,
        }

    def list_events(
        self,
        issue_id: Optional[str] = None,
        patch_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        clauses: List[str] = []
        params: List[Any] = []

        if issue_id:
            clauses.append("issue_id = ?")
            params.append(str(issue_id))
        if patch_id:
            clauses.append("patch_id = ?")
            params.append(str(patch_id))

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT event_id, issue_id, patch_id, event_type, actor, status, payload_json, created_at "
            f"FROM repair_audit_events {where_sql} ORDER BY created_at ASC LIMIT ?"
        )
        params.append(max(1, int(limit)))

        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()

        results: List[Dict[str, Any]] = []
        for r in rows:
            try:
                parsed_payload = json.loads(r["payload_json"])
            except json.JSONDecodeError:
                parsed_payload = {}
            results.append(
                {
                    "event_id": r["event_id"],
                    "issue_id": r["issue_id"],
                    "patch_id": r["patch_id"],
                    "event_type": r["event_type"],
                    "actor": r["actor"],
                    "status": r["status"],
                    "payload": parsed_payload if isinstance(parsed_payload, dict) else {},
                    "created_at": r["created_at"],
                }
            )
        return results

    def get_patch_trail(self, patch_id: str) -> Dict[str, Any]:
        events = self.list_events(patch_id=patch_id, limit=200)
        latest_status = events[-1]["status"] if events else "UNKNOWN"
        issue_id = events[0]["issue_id"] if events else None
        return {
            "patch_id": patch_id,
            "issue_id": issue_id,
            "latest_status": latest_status,
            "event_count": len(events),
            "events": events,
        }