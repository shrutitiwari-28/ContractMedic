from __future__ import annotations

import time
from pathlib import Path

import pytest

from backend.app.services.agent_context_service import AgentContextService


def test_context_persistence_resume_and_staleness_invalidation(tmp_path: Path) -> None:
    repo = tmp_path / "shopflow"
    (repo / "backend").mkdir(parents=True)
    target = repo / "backend" / "routes.py"
    target.write_text("PRICE_TYPE = 'str'\n", encoding="utf-8")

    ctx_svc = AgentContextService(tmp_path / "context.sqlite")
    ctx_svc.save_session_context(
        session_id="sess_65",
        repository_id="repo_shopflow",
        context={"contracts_extracted": True, "mismatches_detected": 2},
        repo_path=str(repo),
    )
    ctx_svc.record_step_result(
        session_id="sess_65",
        repository_id="repo_shopflow",
        step_id="task_1",
        tool_name="inspect_repository",
        output={"files": ["backend/routes.py"]},
        repo_path=str(repo),
    )

    loaded = ctx_svc.load_session_context("sess_65", repository_id="repo_shopflow", current_repo_path=str(repo))
    assert loaded["stale_evidence"] is False
    assert loaded["context"]["mismatches_detected"] == 2
    assert len(loaded["reusable_steps"]) == 1

    time.sleep(0.02)
    target.write_text("PRICE_TYPE = 'float'\n", encoding="utf-8")

    after_edit = ctx_svc.load_session_context("sess_65", repository_id="repo_shopflow", current_repo_path=str(repo))
    assert after_edit["stale_evidence"] is True
    assert len(after_edit["reusable_steps"]) == 0
    assert len(after_edit["stale_steps"]) == 1


def test_repository_isolation_prevents_cross_repo_leakage(tmp_path: Path) -> None:
    ctx_svc = AgentContextService(tmp_path / "context.sqlite")
    ctx_svc.save_session_context(
        session_id="sess_isolated",
        repository_id="repo_alpha",
        context={"secret_flag": "alpha_only"},
    )

    with pytest.raises(PermissionError):
        ctx_svc.load_session_context("sess_isolated", repository_id="repo_beta")