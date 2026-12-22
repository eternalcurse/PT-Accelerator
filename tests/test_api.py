import json
from pathlib import Path

import bcrypt
import pytest
import yaml
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.delenv("PTA_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("PTA_ADMIN_PASSWORD_FILE", raising=False)
    app = create_app(folder=tmp_path, log_dir=tmp_path / "logs", start_scheduler=False)
    with TestClient(app, headers={"X-PTA-Request": "1"}) as c:
        app.state.engine.sources.fetch = lambda url: (
            b"140.82.115.4 github.com\n185.199.110.133 raw.githubusercontent.com\n"
            b"3.1.2.3 api.themoviedb.org\n3.1.2.4 image.tmdb.org\n"
        )
        app.state.engine.sources.probe = lambda name, ip: 11
        app.state.engine.classify = lambda names, rules: {name: "cloudflare" for name in names}
        yield c


def login(c):
    password = (c.app.state.store.folder / "initial-password.txt").read_text().strip()
    r = c.post("/api/login", json=dict(username="admin", password=password))
    assert r.status_code == 200
    assert "httponly" in r.headers["set-cookie"].lower()
    return password


def wait(c):
    assert c.app.state.scheduler.idle.wait(8)
    assert c.get("/api/task-status").json()["status"] == "success"


def test_access_control_and_session_rotation(web):
    for endpoint in ["config", "current-hosts", "logs", "status", "torrent-clients", "task-status"]:
        assert web.get("/api/" + endpoint).status_code == 401
    for endpoint in [
        "settings",
        "trackers",
        "hosts/recover",
        "run/all",
        "torrent-clients",
        "test-client-connection",
    ]:
        assert web.post("/api/" + endpoint, json={}).status_code == 401
    assert web.get("/", follow_redirects=False).status_code == 303
    assert web.get("/healthz").json()["version"] == "1.3.0"
    password = login(web)
    old = web.cookies["pta_session"]
    assert web.get("/api/config").status_code == 200
    assert web.post("/api/run/all", headers={"Origin": "https://example.org"}).status_code == 403
    assert web.post("/api/run/all", headers={"X-PTA-Request": "0"}).status_code == 403
    assert (
        web.post(
            "/api/auth/config",
            json=dict(username="user", current_password=password, new_password="second-key"),
        ).status_code
        == 200
    )
    assert not (web.app.state.store.folder / "initial-password.txt").exists()
    assert web.get("/api/config").status_code == 200
    web.cookies.clear()
    web.cookies.set("pta_session", old)
    assert web.get("/api/config").status_code == 401


def test_legacy_password(tmp_path):
    raw = yaml.safe_load((Path(__file__).parent / "fixtures" / "1.2.yaml").read_bytes())
    raw["auth"].update(
        enable=True,
        username="older",
        secret_key="old",
        password_hash=bcrypt.hashpw(b"legacy", bcrypt.gensalt(4)).decode(),
    )
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(raw), encoding="utf8")
    app = create_app(folder=tmp_path, log_dir=tmp_path / "logs", start_scheduler=False)
    with TestClient(app, headers={"X-PTA-Request": "1"}) as c:
        assert c.post("/api/login", json=dict(username="older", password="legacy")).status_code == 200
        assert not (tmp_path / "initial-password.txt").exists()
        assert app.state.store.read()["auth"]["secret_key"] != "old"


def test_saved_credentials_stay_server_side(web):
    pw = login(web)
    data = dict(
        name="qb-1",
        type="qbittorrent",
        host="localhost",
        port=8080,
        password="secret-sample",
        api_key="a-secret-token",
    )
    assert web.post("/api/torrent-clients", json=data).status_code == 200
    item = web.get("/api/torrent-clients").json()["clients"][0]
    assert item["has_password"] and item["has_api_key"]
    path = "/api/torrent-clients/" + item["id"]
    assert web.patch(path, json=dict(password=None, api_key=None, enable=False)).status_code == 200
    assert web.app.state.store.read()["torrent_clients"][0]["password"] == data["password"]
    assert web.patch(path, json=dict(host="newhost")).status_code == 422
    for suffix in ["config", "torrent-clients", "logs", "status"]:
        text = web.get("/api/" + suffix).text
        for secret in [data["password"], data["api_key"], pw, "secret_key", "password_hash"]:
            assert secret not in text
    bad = web.post("/api/torrent-clients", json={**data, "port": -1})
    assert bad.status_code == 422 and "secret-sample" not in bad.text
    assert web.delete(path).status_code == 200


def test_sources_refresh_and_removal(web):
    login(web)
    raw = {"name": "test", "url": "https://sample.example.org/list?token=secrettoken"}
    assert web.post("/api/hosts-sources", json=raw).status_code == 200
    wait(web)
    public = web.get("/api/config").json()["hosts_sources"][-1]
    assert "secrettoken" not in json.dumps(public)
    endpoint = "/api/hosts-sources/" + public["id"]
    assert web.post(endpoint + "/test").json()["count"] == 4
    assert web.patch(endpoint, json={"enable": False}).status_code == 200
    wait(web)
    assert web.app.state.store.read()["hosts_sources"][-1]["url"] == raw["url"]
    assert web.get("/api/status").json()["sources"][public["id"]]["status"] == "disabled"
    assert web.delete(endpoint).status_code == 200
    wait(web)


def test_config_writes_do_not_remove_settings(web):
    login(web)
    settings = {
        k: web.get("/api/config").json()[k] for k in ("cloudflare", "subscriptions", "auto_import")
    }
    settings["cloudflare"].update(additional_args="-n 50", ipv6=True)
    assert web.post("/api/settings", json=settings).status_code == 200
    wait(web)
    assert (
        web.post(
            "/api/batch-add-domains",
            json={
                "domains": [
                    "https://Track.EXAMPLE.org:8443/announce?passkey=secret",
                    "track.example.org",
                ]
            },
        ).status_code
        == 200
    )
    wait(web)
    data = web.get("/api/config").json()
    assert data["cloudflare"]["additional_args"] == "-n 50"
    assert len(data["trackers"]) == 1 and data["trackers"][0]["domain"] == "track.example.org"
    assert "passkey" not in web.app.state.store.path.read_text(encoding="utf-8")
    settings["cloudflare"].update(cron="not valid")
    assert web.post("/api/settings", json=settings).status_code == 422
    assert web.post("/api/clear-all-trackers", json={"confirm": True}).status_code == 200
    wait(web)
    assert web.get("/api/config").json()["trackers"] == []


def test_rollback_only_managed_rows(web):
    login(web)
    path = web.app.state.engine.hosts.path
    initial = path.read_bytes()
    assert (
        web.put("/api/custom-hosts", json=[{"domain": "local.example", "ip": "192.168.1.2"}]).status_code
        == 200
    )
    wait(web)
    assert b"local.example" in path.read_bytes()
    assert web.post("/api/hosts/recover", json={}).status_code == 422
    assert web.post("/api/hosts/recover").status_code == 422
    assert b"local.example" in path.read_bytes()
    assert web.post("/api/hosts/recover", json={"backup": "../config.yaml"}).status_code == 422
    assert web.post("/api/hosts/recover", json={"backup": None}).status_code == 200
    assert web.get("/api/status").json()["hosts"]["paused"]
    assert path.read_bytes() == initial
    web.post("/api/run/resume")
    wait(web)
    assert b"local.example" in path.read_bytes()


def test_deleted_preset_can_be_restored_without_readding_other_sources(web):
    login(web)
    before = web.get("/api/config").json()
    assert "ineo6" not in {r["id"] for r in before["source_presets"]}
    assert web.delete("/api/hosts-sources/ineo6").status_code == 200
    wait(web)
    config = web.get("/api/config").json()
    preset = next(row for row in config["source_presets"] if row["id"] == "ineo6")
    preset.pop("id")
    assert web.post("/api/hosts-sources", json=preset).status_code == 200
    wait(web)
    restored = web.get("/api/config").json()
    assert restored["hosts_sources"][:-1] == before["hosts_sources"][1:]
    assert web.post("/api/hosts-sources", json=preset).status_code == 409
