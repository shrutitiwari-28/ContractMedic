from __future__ import annotations

import json
from pathlib import Path

from backend.app.api.repair_routes import (
    ApproveApplyRepairRequest,
    ProposeRepairRequest,
    RollbackRepairRequest,
    approve_and_apply_repair,
    get_repair_history,
    propose_repair,
    rollback_repair_patch,
)
from backend.app.services.ai_provider_service import MockAIProvider
from backend.app.services.autonomous_repair_service import (
    execute_approved_repair_workflow,
    propose_repair_workflow,
)
from backend.app.services.repair_history_service import RepairHistoryService


def _sample_finding() -> dict:
    return {
        "issue_id": "ISSUE-E2E-01",
        "issue": "TYPE_MISMATCH",
        "severity": "HIGH",
        "method": "GET",
        "endpoint": "/api/products",
        "field": "price",
        "backend_location": "backend/routes/products.py:2",
        "frontend_location": "frontend/src/types.ts:2",
    }


def _sample_provider() -> MockAIProvider:
    payload = {
        "issue_id": "ISSUE-E2E-01",
        "root_cause": "Backend ProductOut.price is str while frontend expects float.",
        "affected_files": ["backend/routes/products.py", "frontend/src/types.ts"],
        "explanation": "String price causes client numeric parsing errors.",
        "confidence": 0.94,
        "recommended_action": "Update ProductOut.price annotation from str to float.",
        "target_side": "backend",
        "target_file": "backend/routes/products.py",
        "reason": "Aligns backend schema with numeric price contract.",
        "risk": "low",
        "original_snippet": "    price: str",
        "replacement_snippet": "    price: float",
        "test_file": "tests/test_price_contract.py",
        "framework": "pytest",
        "test_name": "test_price_type_float",
        "test_code": "def test_price_type_float():\n    price = 19.99\n    assert isinstance(price, float)\n",
    }
    return MockAIProvider({"text": json.dumps(payload)})


def test_end_to_end_propose_block_approve_verify_and_history(tmp_path: Path) -> None:
    routes_dir = tmp_path / "backend" / "routes"
    routes_dir.mkdir(parents=True)
    target_file = routes_dir / "products.py"
    original_src = "class ProductOut:\n    price: str\n"
    target_file.write_text(original_src, encoding="utf-8")

    history = RepairHistoryService(tmp_path / "repair_history.sqlite")
    finding = _sample_finding()
    provider = _sample_provider()

    proposed = propose_repair_workflow(tmp_path, finding, provider, history=history)
    assert proposed["stage"] == "PROPOSED"
    assert proposed["patch_proposal"]["status"] == "PROPOSED"

    blocked = execute_approved_repair_workflow(
        tmp_path,
        finding,
        proposed["patch_proposal"],
        approved=False,
        pre_patch_report={"mismatches": [finding]},
        inspector=lambda _p: {"mismatches": [finding]},
        history=history,
    )
    assert blocked["stage"] == "APPROVAL_REQUIRED"
    assert target_file.read_text(encoding="utf-8") == original_src

    completed = execute_approved_repair_workflow(
        tmp_path,
        finding,
        proposed["patch_proposal"],
        approved=True,
        pre_patch_report={"mismatches": [finding]},
        regression_test=proposed["regression_test"],
        inspector=lambda _p: {"mismatches": []},
        history=history,
    )
    assert completed["stage"] == "COMPLETED"
    assert completed["ok"] is True
    assert completed["test_run"]["passed"] is True
    assert completed["comparison"]["outcome"] == "RESOLVED"
    assert "    price: float" in target_file.read_text(encoding="utf-8")

    patch_id = proposed["patch_proposal"]["patch_id"]
    trail = history.get_patch_trail(patch_id)
    assert trail["event_count"] >= 3


def test_regression_auto_rollback_and_manual_rollback_endpoint(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "backend").mkdir(parents=True)
    target = tmp_path / "backend" / "app.py"
    target.write_text("AMOUNT = '100'\n", encoding="utf-8")

    prop = propose_repair(
        ProposeRepairRequest(
            repo_path=str(tmp_path),
            finding={"issue_id": "ISSUE-REG-01", "issue": "TYPE_MISMATCH", "backend_location": "backend/app.py:1"},
            use_mock_ai=True,
        )
    )
    assert prop["stage"] == "PROPOSED"

    manual_proposal = {
        "patch_id": "PATCH-MANUAL-01",
        "issue_id": "ISSUE-REG-01",
        "status": "PROPOSED",
        "target_file": "backend/app.py",
        "original_snippet": "AMOUNT = '100'",
        "replacement_snippet": "AMOUNT = 100",
    }

    applied = approve_and_apply_repair(
        ApproveApplyRepairRequest(
            repo_path=str(tmp_path),
            finding={"issue_id": "ISSUE-REG-01"},
            patch_proposal=manual_proposal,
            pre_patch_report={"mismatches": [{"issue_id": "ISSUE-REG-01"}]},
            approved=True,
        )
    )
    assert applied["application"]["status"] == "APPLIED"
    assert "AMOUNT = 100" in target.read_text(encoding="utf-8")

    rolled_back = rollback_repair_patch(
        RollbackRepairRequest(
            repo_path=str(tmp_path),
            issue_id="ISSUE-REG-01",
            patch_id="PATCH-MANUAL-01",
            target_file="backend/app.py",
            previous_content=applied["application"]["previous_content"],
        )
    )
    assert rolled_back["status"] == "ROLLED_BACK"
    assert target.read_text(encoding="utf-8") == "AMOUNT = '100'\n"

    hist = get_repair_history(issue_id="ISSUE-REG-01")
    assert hist["count"] >= 2