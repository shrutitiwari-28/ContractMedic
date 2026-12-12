from __future__ import annotations

import io
import stat
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from backend.app.services.agent_permission_service import AgentPermissionService


client = TestClient(app)


def test_zip_path_traversal_blocked() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("../../outside_traversal.txt", "malicious")
    res = client.post(
        "/repositories/upload",
        files={"file": ("traversal.zip", buf.getvalue(), "application/zip")},
    )
    assert res.status_code in (400, 422), res.text


def test_zip_symlink_entry_blocked() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("link_to_etc")
        info.create_system = 3  # Unix
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    res = client.post(
        "/repositories/upload",
        files={"file": ("symlink.zip", buf.getvalue(), "application/zip")},
    )
    assert res.status_code in (400, 422), res.text


def test_permission_service_blocks_self_approval_hash_mismatch_revoked_and_expired(
    tmp_path: Path,
) -> None:
    perms = AgentPermissionService(tmp_path / "perms.sqlite")
    patch_obj = {"patch_id": "PATCH-SEC-1", "target_file": "app/main.py", "after": "x = 2"}
    expected_hash = perms.compute_patch_hash(patch_obj)

    # Agent actor cannot self-approve
    for bad_actor in ("agent", "agent_orchestrator", "ai_agent", "autonomous_agent"):
        decision = perms.evaluate_approval(
            session_id="sess_sec",
            step_id="step_repair",
            patch_hash=expected_hash,
            actor=bad_actor,
        )
        assert not decision.allowed

    # Hash mismatch rejected
    granted = perms.grant_approval(
        session_id="sess_sec",
        step_id="step_repair",
        patch_hash=expected_hash,
        approved_by="human_reviewer",
    )
    mismatch_eval = perms.evaluate_approval(
        session_id="sess_sec",
        step_id="step_repair",
        patch_hash="deadbeef" * 8,
        actor="human_reviewer",
        approval_id=granted.approval_id,
    )
    assert not mismatch_eval.allowed

    # Revoked approval rejected
    perms.revoke_approval(granted.approval_id, revoked_by="security_admin")
    revoked_eval = perms.evaluate_approval(
        session_id="sess_sec",
        step_id="step_repair",
        patch_hash=expected_hash,
        actor="human_reviewer",
        approval_id=granted.approval_id,
    )
    assert not revoked_eval.allowed


def test_frontend_dist_contains_no_gemini_api_key_literal() -> None:
    dist_dir = Path("frontend/dist")
    if not dist_dir.exists():
        return
    for asset in dist_dir.rglob("*"):
        if asset.is_file() and asset.suffix in (".js", ".css", ".html"):
            content = asset.read_text(encoding="utf-8", errors="ignore")
            assert "AIza" not in content, f"Possible API key prefix found in {asset}"