from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from backend.app.models.agent_models import ExecutionEvent


DEFAULT_EVENTS_DB_PATH = Path("data") / "agent_events.sqlite"


class AgentEventService:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_EVENTS_DB_PATH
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
                CREATE TABLE IF NOT EXISTS agent_execution_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    session_id TEXT NOT NULL,
                    step_id TEXT,
                    event_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT NOT NULL,
                    output_ref TEXT,
                    payload_json TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_agent_events_session_seq
                ON agent_execution_events (session_id, seq)
                """
            )
            conn.commit()

    def record_event(
        self,
        session_id: str,
        event_type: str,
        status: str,
        message: str,
        step_id: Optional[str] = None,
        output_ref: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> ExecutionEvent:
        evt = ExecutionEvent(
            session_id=session_id,
            step_id=step_id,
            event_type=event_type,
            status=status,
            message=message,
            output_ref=output_ref,
            payload=dict(payload or {}),
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_execution_events (
                    event_id, session_id, step_id, event_type, status,
                    message, output_ref, payload_json, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evt.event_id,
                    evt.session_id,
                    evt.step_id,
                    evt.event_type,
                    evt.status,
                    evt.message,
                    evt.output_ref,
                    json.dumps(evt.payload, ensure_ascii=False, default=str),
                    evt.timestamp,
                ),
            )
            conn.commit()
        return evt

    def record_failure_event(
        self,
        session_id: str,
        message: str,
        step_id: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> ExecutionEvent:
        return self.record_event(
            session_id=session_id,
            step_id=step_id,
            event_type="TASK_FAILED",
            status="FAILED",
            message=message,
            payload=payload,
        )

    def get_events(
        self,
        session_id: str,
        after_seq: int = 0,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(limit, 1000))
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM agent_execution_events
                WHERE session_id = ? AND seq > ?
                ORDER BY seq ASC
                LIMIT ?
                """,
                (session_id, after_seq, safe_limit),
            ).fetchall()

        results: List[Dict[str, Any]] = []
        for row in rows:
            results.append(
                {
                    "seq": row["seq"],
                    "event_id": row["event_id"],
                    "session_id": row["session_id"],
                    "step_id": row["step_id"],
                    "event_type": row["event_type"],
                    "status": row["status"],
                    "message": row["message"],
                    "output_ref": row["output_ref"],
                    "payload": json.loads(row["payload_json"]),
                    "timestamp": row["timestamp"],
                }
            )
        return results

    @staticmethod
    def format_sse_frame(event_dict: Dict[str, Any]) -> str:
        event_name = event_dict.get("event_type", "message")
        event_id = event_dict.get("event_id", "")
        data_str = json.dumps(event_dict, ensure_ascii=False, default=str)
        return f"id: {event_id}\nevent: {event_name}\ndata: {data_str}\n\n"

    def stream_sse_frames(
        self,
        session_id: str,
        after_seq: int = 0,
    ) -> Iterable[str]:
        for evt in self.get_events(session_id=session_id, after_seq=after_seq):
            yield self.format_sse_frame(evt)