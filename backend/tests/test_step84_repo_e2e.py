from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def _make_zip_bytes(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


def _extract_session_and_report(repo_id: str, repo_path: str | None, goal: str) -> dict:
    payload: dict[str, object] = {"repository_id": repo_id, "goal": goal}
    if repo_path:
        payload["repo_path"] = repo_path
    start = client.post("/api/agent/start", json=payload)
    assert start.status_code in (200, 201), start.text
    start_data = start.json()
    session_id = start_data.get("session_id") or (start_data.get("session") or {}).get("session_id")
    assert session_id, f"Missing session_id in start response: {start_data}"
    rep = client.get(f"/api/agent/{session_id}/report")
    assert rep.status_code == 200, rep.text
    return rep.json()


def test_shopflow_zip_upload_extract_and_agent_report() -> None:
    zip_bytes = _make_zip_bytes(
        {
            "shopflow/backend/main.py": (
                "from fastapi import FastAPI\n"
                "app = FastAPI()\n"
                "@app.get('/api/products')\n"
                "def list_products():\n"
                "    return {'items': [{'id': 1, 'name': 'Widget', 'price_cents': 1999}]}\n"
            ),
            "shopflow/frontend/src/api.ts": (
                "export async function fetchProducts() {\n"
                "  const res = await fetch('/api/products');\n"
                "  return res.json();\n"
                "}\n"
            ),
        }
    )

    up = client.post(
        "/repositories/upload",
        files={"file": ("shopflow.zip", zip_bytes, "application/zip")},
    )
    assert up.status_code in (200, 201), up.text
    up_data = up.json()
    upload_id = up_data.get("upload_id") or up_data.get("id")
    assert upload_id

    ext = client.post(f"/repositories/{upload_id}/extract")
    assert ext.status_code in (200, 201), ext.text
    ext_data = ext.json()

    repo_id = str(ext_data.get("repository_id") or ext_data.get("repo_id") or upload_id)
    repo_path = ext_data.get("repo_path") or ext_data.get("extracted_path") or ext_data.get("path")
    rep_json = _extract_session_and_report(
        repo_id,
        repo_path,
        "Find all frontend/backend API mismatches and generate findings report.",
    )
    assert "report" in rep_json


def test_missing_frontend_and_backend_files_no_false_success() -> None:
    zip_bytes = _make_zip_bytes(
        {
            "docs_only/README.md": "# Documentation Only\nNo backend routes or frontend API calls.\n",
        }
    )
    up = client.post(
        "/repositories/upload",
        files={"file": ("docs_only.zip", zip_bytes, "application/zip")},
    )
    assert up.status_code in (200, 201), up.text
    upload_id = up.json().get("upload_id") or up.json().get("id")
    assert upload_id

    ext = client.post(f"/repositories/{upload_id}/extract")
    assert ext.status_code in (200, 201), ext.text
    ext_data = ext.json()
    repo_id = str(ext_data.get("repository_id") or ext_data.get("repo_id") or upload_id)
    repo_path = ext_data.get("repo_path") or ext_data.get("extracted_path") or ext_data.get("path")

    rep_json = _extract_session_and_report(repo_id, repo_path, "Inspect contracts")
    artifacts = ((rep_json.get("report") or {}).get("artifacts") or {})
    mismatches = artifacts.get("mismatches") or []
    assert isinstance(mismatches, list)
    assert len(mismatches) == 0


def test_aligned_repo_has_zero_mismatches() -> None:
    zip_bytes = _make_zip_bytes(
        {
            "aligned/backend/app.py": (
                "from fastapi import FastAPI\n"
                "app = FastAPI()\n"
                "@app.get('/api/health')\n"
                "def health():\n"
                "    return {'ok': True}\n"
            ),
            "aligned/frontend/client.ts": (
                "export async function getHealth() {\n"
                "  const r = await fetch('/api/health');\n"
                "  return r.json();\n"
                "}\n"
            ),
        }
    )
    up = client.post(
        "/repositories/upload",
        files={"file": ("aligned.zip", zip_bytes, "application/zip")},
    )
    assert up.status_code in (200, 201), up.text
    upload_id = up.json().get("upload_id") or up.json().get("id")
    assert upload_id

    ext = client.post(f"/repositories/{upload_id}/extract")
    assert ext.status_code in (200, 201), ext.text
    ext_data = ext.json()
    repo_id = str(ext_data.get("repository_id") or ext_data.get("repo_id") or upload_id)
    repo_path = ext_data.get("repo_path") or ext_data.get("extracted_path") or ext_data.get("path")

    rep_json = _extract_session_and_report(repo_id, repo_path, "Check for contract mismatches")
    artifacts = ((rep_json.get("report") or {}).get("artifacts") or {})
    mismatches = artifacts.get("mismatches") or []
    assert isinstance(mismatches, list)
    assert len(mismatches) == 0


def test_unsupported_file_type_rejected() -> None:
    res = client.post(
        "/repositories/upload",
        files={"file": ("notes.txt", b"plain text not zip", "text/plain")},
    )
    assert res.status_code in (400, 415, 422)


def test_malformed_zip_rejected_safely() -> None:
    res = client.post(
        "/repositories/upload",
        files={"file": ("corrupt.zip", b"not-a-real-zip-archive", "application/zip")},
    )
    assert res.status_code in (400, 422)


def test_empty_repo_zip_rejected_cleanly() -> None:
    empty_zip = _make_zip_bytes({})
    res = client.post(
        "/repositories/upload",
        files={"file": ("empty_repo.zip", empty_zip, "application/zip")},
    )
    assert res.status_code == 400
    assert "no files" in res.text.lower()


def test_invalid_github_url_rejected() -> None:
    res = client.post(
        "/repositories/github",
        json={"repository_url": "not-a-valid-url"},
    )
    assert res.status_code in (400, 422)