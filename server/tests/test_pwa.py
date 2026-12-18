"""Hey for web as an installable app: manifest + service worker are served with the right type and caching."""
import json

import pytest

import app.main as main


@pytest.fixture()
def web(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<!doctype html><title>Hey</title>")
    (tmp_path / "sw.js").write_text("self.addEventListener('fetch', () => {});")
    (tmp_path / "manifest.webmanifest").write_text(json.dumps({"name": "Hey", "start_url": "/", "display": "standalone"}))
    (tmp_path / "icons").mkdir()
    (tmp_path / "icons" / "icon-192.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setattr(main, "WEB_DIR", tmp_path)
    return tmp_path


def test_manifest_type_and_no_cache(client, web):
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/manifest+json")
    assert r.headers["cache-control"] == "no-cache"
    assert r.json()["display"] == "standalone"


def test_service_worker_headers(client, web):
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["service-worker-allowed"] == "/"


def test_icons_and_spa_fallback(client, web):
    assert client.get("/icons/icon-192.png").headers["content-type"] == "image/png"
    r = client.get("/chats/anything")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"] and r.headers["cache-control"] == "no-cache"
    assert "service-worker-allowed" not in client.get("/icons/icon-192.png").headers
    assert client.get("/api/does-not-exist").status_code == 404
