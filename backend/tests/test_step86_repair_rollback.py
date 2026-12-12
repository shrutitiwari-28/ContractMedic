from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_repair_approval_gate_apply_and_rollback_on_repo(tmp_path: Path) -> None:
    routes_dir = tmp_path / "backend" / "routes"
    routes_dir.mkdir(parents=True)
    target_file = routes_dir / "products.py"
    original_content = "class ProductOut:\n    price: str\n"
    patched_content = "class ProductOut:\n    price: float\n"
    target_file.write_text(original_content, encoding="utf-8")

    proposal = {
        "patch_id": "PATCH-STEP86-01",
        "issue_id": "ISSUE-STEP86-01",
        "target_file": "backend/routes/products.py",
        "original_snippet": "    price: str",
        "replacement_snippet": "    price: float",
    }

    # Unapproved request must not mutate file
    unapproved = client.post(
        "/api/repairs/approve-and-apply",
        json={
            "repo_path": str(tmp_path),
            "finding": {"issue_id": "ISSUE-STEP86-01", "endpoint": "/api/products"},
            "patch_proposal": proposal,
            "approved": False,
            "actor": "human_reviewer",
        },
    )
    assert unapproved.status_code == 200, unapproved.text
    assert unapproved.json().get("stage") == "APPROVAL_REQUIRED"
    assert target_file.read_text(encoding="utf-8") == original_content

    # Explicitly approved request applies patch cleanly
    approved_res = client.post(
        "/api/repairs/approve-and-apply",
        json={
            "repo_path": str(tmp_path),
            "finding": {"issue_id": "ISSUE-STEP86-01", "endpoint": "/api/products"},
            "patch_proposal": proposal,
            "approved": True,
            "actor": "human_reviewer",
        },
    )
    assert approved_res.status_code == 200, approved_res.text
    assert target_file.read_text(encoding="utf-8") == patched_content

    # Rollback restores original file content
    rb = client.post(
        "/api/repairs/rollback",
        json={
            "repo_path": str(tmp_path),
            "issue_id": "ISSUE-STEP86-01",
            "patch_id": "PATCH-STEP86-01",
            "target_file": "backend/routes/products.py",
            "previous_content": original_content,
            "actor": "human_reviewer",
        },
    )
    assert rb.status_code == 200, rb.text
    assert target_file.read_text(encoding="utf-8") == original_content

    history = client.get("/api/repairs/history?issue_id=ISSUE-STEP86-01")
    assert history.status_code == 200, history.text
    assert history.json().get("count", 0) >= 1


def test_repair_rejects_missing_proposal_and_invalid_repo_path() -> None:
    missing_prop = client.post(
        "/api/repairs/approve-and-apply",
        json={"approved": True, "patch_proposal": {}},
    )
    assert missing_prop.status_code == 400

    bad_path = client.post(
        "/api/repairs/propose",
        json={
            "repo_path": "C:/definitely_nonexistent_path_999999",
            "finding": {"issue_id": "ISSUE-X"},
        },
    )
    assert bad_path.status_code == 400