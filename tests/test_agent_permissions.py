from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.services.agent_permission_service import AgentPermissionService


def test_agent_cannot_self_approve_and_patch_hash_must_match(tmp_path: Path) -> None:
    perms = AgentPermissionService(tmp_path / "perms.sqlite")
    patch = {"patch_id": "P-1", "target_file": "backend/app.py", "replacement_snippet": "x = 2"}

    with pytest.raises(PermissionError):
        perms.grant_human_approval("APR-1", "sess_68", "P-1", patch, approved_by="agent_orchestrator")

    unapproved = perms.check_permission("sess_68", "apply_approved_patch", actor="human_reviewer")
    assert unapproved.allowed is False

    perms.grant_human_approval("APR-1", "sess_68", "P-1", patch, approved_by="shruti_reviewer", ttl_seconds=120)

    tampered_patch = dict(patch, replacement_snippet="x = 999")
    mismatched = perms.check_permission(
        "sess_68",
        "apply_approved_patch",
        actor="human_reviewer",
        approval_id="APR-1",
        patch_proposal=tampered_patch,
    )
    assert mismatched.allowed is False
    assert "hash mismatch" in mismatched.reason.lower()

    valid = perms.check_permission(
        "sess_68",
        "apply_approved_patch",
        actor="human_reviewer",
        approval_id="APR-1",
        patch_proposal=patch,
    )
    assert valid.allowed is True


def test_revoked_and_expired_approvals_are_rejected(tmp_path: Path) -> None:
    perms = AgentPermissionService(tmp_path / "perms.sqlite")
    patch = {"patch_id": "P-2", "replacement_snippet": "y = 1"}

    perms.grant_human_approval("APR-EXP", "sess_68", "P-2", patch, approved_by="reviewer", ttl_seconds=-5)
    exp = perms.check_permission(
        "sess_68",
        "apply_approved_patch",
        actor="human_reviewer",
        approval_id="APR-EXP",
        patch_proposal=patch,
    )
    assert exp.allowed is False
    assert "expired" in exp.reason.lower()

    perms.grant_human_approval("APR-REV", "sess_68", "P-2", patch, approved_by="reviewer", ttl_seconds=60)
    perms.revoke_approval("APR-REV", "sess_68", revoked_by="reviewer")
    rev = perms.check_permission(
        "sess_68",
        "apply_approved_patch",
        actor="human_reviewer",
        approval_id="APR-REV",
        patch_proposal=patch,
    )
    assert rev.allowed is False
    assert "not active" in rev.reason.lower()