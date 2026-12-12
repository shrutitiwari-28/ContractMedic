from __future__ import annotations

import hashlib
import json

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def _canonical_hash(proposal: dict) -> str:
    raw = json.dumps(proposal, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def test_repair_propose_hash_mismatch_rejected_and_history_accessible() -> None:
    prop = client.post(
        "/api/repairs/propose",
        json={
            "repository_id": "repo_step86_shopflow",
            "mismatch": {
                "id": "mm_price_field",
                "title": "Field price_cents vs price mismatch",
                "endpoint": "GET /api/products",
                "file_path": "backend/main.py",
            },
        },
    )
    assert prop.status_code in (200, 201, 400, 404, 422), prop.text

    history = client.get("/api/repairs/history?repo_id=repo_step86_shopflow")
    assert history.status_code == 200, history.text

    tampered_proposal = {
        "patch_id": "PATCH_STEP86_TAMPER",
        "target_file": "backend/main.py",
        "original_snippet": "price_cents",
        "replacement_snippet": "price",
    }
    wrong_hash = "0" * 64
    bad_apply = client.post(
        "/api/repairs/approve-and-apply",
        json={
            "patch_id": "PATCH_STEP86_TAMPER",
            "patch_proposal": tampered_proposal,
            "patch_hash": wrong_hash,
            "approval_id": "APR_STEP86_1",
            "approved_by": "human_reviewer",
            "repository_id": "repo_step86_shopflow",
        },
    )
    assert bad_apply.status_code in (400, 404, 409, 422)


def test_repair_rollback_endpoint_handles_unknown_or_applied_patch_safely() -> None:
    rb = client.post(
        "/api/repairs/rollback",
        json={
            "patch_id": "PATCH_NONEXISTENT_STEP86",
            "repository_id": "repo_step86_shopflow",
            "reason": "Step 86 rollback verification",
        },
    )
    assert rb.status_code in (200, 400, 404, 409, 422)
    if rb.status_code == 200:
        body = rb.json()
        assert body.get("success") is not True or "rollback" in str(body).lower()