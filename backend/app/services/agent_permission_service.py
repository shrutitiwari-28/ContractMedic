from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Set


DEFAULT_PERMISSIONS_DB_PATH = Path("data") / "agent_permissions.sqlite"

READ_ONLY_ACTIONS: Set[str] = {
    "inspect_repository",
    "extract_contracts",
    "detect_mismatches",
    "analyze_root_causes",
    "propose_repairs",
    "generate_report",
}

PATCH_GENERATION_ACTIONS: Set[str] = {
    "generate_patch",
}

APPROVAL_GATED_ACTIONS: Set[str] = {
    "apply_approved_patch",
    "rollback",
    "publish_changes",
    "deploy",
}

AGENT_ACTORS: Set[str] = {
    "agent",
    "agent_orchestrator",
    "ai_agent",
    "autonomous_agent",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_patch_hash(patch_proposal: Optional[Dict[str, Any]]) -> str:
    payload = json.dumps(patch_proposal or {}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class PermissionDecision:
    allowed: bool
    action: str
    reason: str
    requires_human_approval: bool = False
    approval_id: Optional[str] = None


class AgentPermissionService:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_PERMISSIONS_DB_PATH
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
                CREATE TABLE IF NOT EXISTS human_approvals (
                    approval_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    patch_id TEXT NOT NULL,
                    patch_hash TEXT NOT NULL,
                    approved_by TEXT NOT NULL,
                    status TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS permission_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    allowed INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _log_decision(
        self,
        session_id: str,
        action: str,
        actor: str,
        allowed: bool,
        reason: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO permission_audit_log (session_id, action, actor, allowed, reason, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_id, action, actor, 1 if allowed else 0, reason, _utc_now().isoformat()),
            )
            conn.commit()

    def grant_human_approval(
        self,
        approval_id: str,
        session_id: str,
        patch_id: str,
        patch_proposal: Dict[str, Any],
        approved_by: str,
        ttl_seconds: int = 3600,
    ) -> Dict[str, Any]:
        actor_norm = (approved_by or "").strip().lower()
        if not actor_norm or actor_norm in AGENT_ACTORS:
            reason = f"Agent or empty actor '{approved_by}' cannot grant human approval."
            self._log_decision(session_id, "grant_approval", approved_by or "unknown", False, reason)
            raise PermissionError(reason)

        now = _utc_now()
        expires_at = (now + timedelta(seconds=max(1, ttl_seconds))).isoformat()
        patch_hash = compute_patch_hash(patch_proposal)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO human_approvals (
                    approval_id, session_id, patch_id, patch_hash, approved_by, status, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, 'APPROVED', ?, ?)
                """,
                (approval_id, session_id, patch_id, patch_hash, approved_by, expires_at, now.isoformat()),
            )
            conn.commit()

        self._log_decision(session_id, "grant_approval", approved_by, True, f"Granted {approval_id} for {patch_id}.")
        return {
            "approval_id": approval_id,
            "session_id": session_id,
            "patch_id": patch_id,
            "patch_hash": patch_hash,
            "approved_by": approved_by,
            "status": "APPROVED",
            "expires_at": expires_at,
        }

    def revoke_approval(self, approval_id: str, session_id: str, revoked_by: str = "human_reviewer") -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE human_approvals SET status = 'REVOKED' WHERE approval_id = ?",
                (approval_id,),
            )
            conn.commit()
        self._log_decision(session_id, "revoke_approval", revoked_by, True, f"Revoked {approval_id}.")

    def check_permission(
        self,
        session_id: str,
        action: str,
        actor: str = "agent_orchestrator",
        approval_id: Optional[str] = None,
        patch_proposal: Optional[Dict[str, Any]] = None,
        ai_enabled: bool = True,
    ) -> PermissionDecision:
        if action in READ_ONLY_ACTIONS or action in PATCH_GENERATION_ACTIONS:
            if action == "analyze_root_causes" and not ai_enabled:
                dec = PermissionDecision(
                    allowed=False,
                    action=action,
                    reason="AI analysis is disabled by configuration.",
                )
                self._log_decision(session_id, action, actor, False, dec.reason)
                return dec

            dec = PermissionDecision(
                allowed=True,
                action=action,
                reason=f"Action '{action}' is permitted under standard agent policy.",
            )
            self._log_decision(session_id, action, actor, True, dec.reason)
            return dec

        if action == "request_approval":
            dec = PermissionDecision(
                allowed=True,
                action=action,
                reason="Requesting human approval is allowed.",
                requires_human_approval=True,
            )
            self._log_decision(session_id, action, actor, True, dec.reason)
            return dec

        if action not in APPROVAL_GATED_ACTIONS:
            dec = PermissionDecision(
                allowed=False,
                action=action,
                reason=f"Unknown or unpermitted action '{action}'.",
            )
            self._log_decision(session_id, action, actor, False, dec.reason)
            return dec

        if (actor or "").strip().lower() in AGENT_ACTORS:
            dec = PermissionDecision(
                allowed=False,
                action=action,
                reason=f"Agent actor '{actor}' cannot self-approve gated action '{action}'.",
                requires_human_approval=True,
            )
            self._log_decision(session_id, action, actor, False, dec.reason)
            return dec

        if not approval_id:
            dec = PermissionDecision(
                allowed=False,
                action=action,
                reason=f"Explicit human approval_id required for action '{action}'.",
                requires_human_approval=True,
            )
            self._log_decision(session_id, action, actor, False, dec.reason)
            return dec

        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM human_approvals WHERE approval_id = ?",
                (approval_id,),
            ).fetchone()

        if row is None:
            dec = PermissionDecision(
                allowed=False,
                action=action,
                reason=f"Approval '{approval_id}' not found.",
                requires_human_approval=True,
                approval_id=approval_id,
            )
            self._log_decision(session_id, action, actor, False, dec.reason)
            return dec

        if row["status"] != "APPROVED":
            dec = PermissionDecision(
                allowed=False,
                action=action,
                reason=f"Approval '{approval_id}' is not active (status={row['status']}).",
                requires_human_approval=True,
                approval_id=approval_id,
            )
            self._log_decision(session_id, action, actor, False, dec.reason)
            return dec

        expires_dt = datetime.fromisoformat(row["expires_at"])
        if _utc_now() > expires_dt:
            dec = PermissionDecision(
                allowed=False,
                action=action,
                reason=f"Approval '{approval_id}' has expired.",
                requires_human_approval=True,
                approval_id=approval_id,
            )
            self._log_decision(session_id, action, actor, False, dec.reason)
            return dec

        if patch_proposal is not None:
            actual_hash = compute_patch_hash(patch_proposal)
            if actual_hash != row["patch_hash"]:
                dec = PermissionDecision(
                    allowed=False,
                    action=action,
                    reason=f"Patch hash mismatch for approval '{approval_id}'.",
                    requires_human_approval=True,
                    approval_id=approval_id,
                )
                self._log_decision(session_id, action, actor, False, dec.reason)
                return dec

        dec = PermissionDecision(
            allowed=True,
            action=action,
            reason=f"Verified human approval '{approval_id}' by '{row['approved_by']}'.",
            requires_human_approval=True,
            approval_id=approval_id,
        )
        self._log_decision(session_id, action, actor, True, dec.reason)
        return dec