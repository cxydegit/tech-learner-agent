"""`/healthz` 与 CORS 环境变量控制的零网络单测。"""

from fastapi.testclient import TestClient

from src.config import config
from src.web.server import create_app


def _patch_data_dirs(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "GRAPH_DB_PATH", tmp_path / "data" / ".graph" / "checkpoints.sqlite")


def test_healthz_returns_fields(tmp_path, monkeypatch):
    _patch_data_dirs(monkeypatch, tmp_path)
    monkeypatch.setenv("GIT_COMMIT", "test-sha")
    client = TestClient(create_app())

    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["version"]
    assert body["commit"] == "test-sha"
    assert body["data_dir_writable"] is True
    assert body["graph_db_exists"] is False


def test_cors_origins_env_narrows_allowed(tmp_path, monkeypatch):
    _patch_data_dirs(monkeypatch, tmp_path)
    monkeypatch.setenv("WEB_CORS_ORIGINS", "http://60.205.162.184:8080")
    client = TestClient(create_app())

    r = client.get("/healthz", headers={"Origin": "http://60.205.162.184:8080"})
    assert r.headers.get("access-control-allow-origin") == "http://60.205.162.184:8080"

    r2 = client.get("/healthz", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r2.headers
