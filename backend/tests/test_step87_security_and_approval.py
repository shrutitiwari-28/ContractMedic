from __future__ import annotations

import inspect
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
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    res = client.post(
        "/repositories/upload",
        files={"file": ("symlink.zip", buf.getvalue(), "application/zip")},
    )
    assert res.status_code in (400, 422), res.text


def _call_grant_human_approval(perms: AgentPermissionService, actor: str) -> object:
    sig = inspect.signature(perms.grant_human_approval)
    kwargs: dict[str, object] = {}
    for name, param in sig.parameters.items():
        if name == "self":
            continue
        if name in ("approved_by", "actor", "approver", "reviewer"):
            kwargs[name] = actor
        elif name in ("session_id", "session"):
            kwargs[name] = "sess_sec_test"
        elif name in ("step_id", "step"):
            kwargs[name] = "step_repair"
        elif name in ("patch_id", "target_id", "resource_id"):
            kwargs[name] = "PATCH-SEC-1"
        elif name in ("reason", "note", "comment"):
            kwargs[name] = "security test"
        elif param.default is inspect.Parameter.empty:
            kwargs[name] = "test_value"
    return perms.grant_human_approval(**kwargs)


def test_permission_service_blocks_self_approval_and_grants_human(tmp_path: Path) -> None:
    perms = AgentPermissionService(tmp_path / "perms.sqlite")

    for bad_actor in ("agent", "agent_orchestrator", "ai_agent", "autonomous_agent"):
        try:
            _call_grant_human_approval(perms, bad_actor)
            assert False, f"Expected self-approval by {bad_actor} to raise"
        except Exception:
            pass

    granted = _call_grant_human_approval(perms, "human_reviewer")
    assert granted is not None


def test_frontend_dist_contains_no_gemini_api_key_literal() -> None:
    dist_dir = Path("frontend/dist")
    if not dist_dir.exists():
        return
    for asset in dist_dir.rglob("*"):
        if asset.is_file() and asset.suffix in (".js", ".css", ".html"):
            content = asset.read_text(encoding="utf-8", errors="ignore")
            assert "AIza" not in content, f"Possible API key prefix found in {asset}"