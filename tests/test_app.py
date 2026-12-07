"""Tests for the web server's protections and endpoints (no AI service, no real folders)."""
import pytest

from pce import app as app_module


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Isolate settings: a temporary APPDATA, no .env values, nothing configured.
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(app_module.config, "_load_dotenv", lambda path: {})
    for k in ("LLM_API_KEY", "OPENAI_API_KEY", "SAP_EXPORT_DIR", "COMPANY_FILES_DIR", "USE_SAMPLE_DATA", "OUTPUT_DIR"):
        monkeypatch.delenv(k, raising=False)
    flask_app = app_module.create_app()
    return flask_app.test_client()


LOCAL = {"REMOTE_ADDR": "127.0.0.1"}
TOKEN = {"X-PCE-Token": app_module.SESSION_TOKEN}


def test_page_has_token_and_security_headers(client):
    r = client.get("/", environ_base=LOCAL)
    assert r.status_code == 200
    assert app_module.SESSION_TOKEN.encode() in r.data
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"


def test_other_computers_are_refused(client):
    assert client.get("/api/status", environ_base={"REMOTE_ADDR": "192.168.1.20"}).status_code == 403


def test_other_host_names_are_refused(client):
    # DNS rebinding: a web page using another host name that points at 127.0.0.1
    r = client.get("/api/status", environ_base=LOCAL, headers={"Host": "evil.example:8765"})
    assert r.status_code == 403


def test_post_without_token_is_refused(client):
    r = client.post("/api/setup/save", json={"api_key": "x" * 30}, environ_base=LOCAL)
    assert r.status_code == 403


def test_status_never_returns_the_key(client, tmp_path):
    app_module.config.save_settings({"LLM_API_KEY": "fake-test-key-1234567890abcdefWXYZ"})
    data = client.get("/api/status", environ_base=LOCAL).get_json()
    assert data["key"] == "****WXYZ"
    assert "fake-test-key" not in str(data)


def test_unconfigured_system_reports_it(client):
    data = client.get("/api/status", environ_base=LOCAL).get_json()
    assert data["configured"] is False
    assert client.get("/api/products", environ_base=LOCAL).status_code == 409


def test_folder_check_explains_what_it_found(client, tmp_path):
    (tmp_path / "exp").mkdir()
    r = client.post("/api/setup/check-folder", json={"kind": "exports", "path": str(tmp_path / "exp")},
                    headers=TOKEN, environ_base=LOCAL).get_json()
    assert r["ok"] is False and "No SAP export files" in r["message"]


def test_save_rejects_bad_folders_and_writes_nothing_else(client, tmp_path):
    r = client.post("/api/setup/save", json={"api_key": "k" * 30, "model": "m", "exports_dir": "C:/nope",
                                             "company_dir": "C:/nope"}, headers=TOKEN, environ_base=LOCAL)
    assert r.status_code == 400
    assert not (tmp_path / "PriceChangeExplainer" / "settings.json").exists()


def test_bad_product_id_is_rejected(client):
    assert client.get("/api/products/abc;drop", environ_base=LOCAL).status_code in (400, 409)


def test_request_size_is_limited(client):
    r = client.post("/api/setup/check-folder", data="{" + "a" * 70000 + "}",
                    headers={**TOKEN, "Content-Type": "application/json"}, environ_base=LOCAL)
    assert r.status_code == 413
