import shutil
from fastapi.testclient import TestClient

from app.main import app
from app.services.upload_service import EXTRACT_DIR


def test_load_shopflow_sample_creates_repo():
    client = TestClient(app)
    res = client.post("/repositories/sample/shopflow")
    assert res.status_code == 200
    data = res.json()
    assert data["name"] == "shopflow-demo"
    assert data["source_type"] == "sample"
    assert data["status"] == "extracted"
    assert data["files_extracted"] == 3

    repo_id = data["repository_id"]
    target_dir = EXTRACT_DIR / repo_id
    try:
        assert target_dir.is_dir()
        assert (target_dir / "backend" / "main.py").is_file()
        assert (target_dir / "frontend" / "src" / "types" / "product.ts").is_file()
    finally:
        shutil.rmtree(target_dir, ignore_errors=True)
