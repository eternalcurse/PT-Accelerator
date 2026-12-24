from pathlib import Path

import pytest
import yaml

from app.config import ConfigStore, public_config
from app.services.hosts_manager import END, START, HostsFile, split_hosts

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("version", "sources", "clients"), [("1.0", 6, 0), ("1.1", 6, 0), ("1.2", 7, 2)]
)
def test_upgrade_and_restart(tmp_path, version, sources, clients):
    raw = (FIXTURES / f"{version}.yaml").read_bytes()
    file = tmp_path / "config.yaml"
    file.write_bytes(raw)
    first = ConfigStore(tmp_path)
    assert first.upgraded
    assert "ghfast.top" not in file.read_text(encoding="utf8")
    migrated = file.read_bytes()
    second = ConfigStore(tmp_path)
    assert not second.upgraded
    assert first.read() == second.read() and file.read_bytes() == migrated
    assert [p.read_bytes() for p in first.backups.glob("before-*.bak")] == [raw]
    view = public_config(second.read())
    assert len(view["hosts_sources"]) == sources
    by_id = {row["id"]: row for row in view["hosts_sources"]}
    for key in {"hosts-check", "kekylin"} | ({"github520"} if version == "1.2" else set()):
        assert by_id[key]["mirrors"][-1].startswith("https://cdn.jsdelivr.net/gh/")
    assert len(view["torrent_clients"]) == clients
    assert "password_hash" not in str(view)
    assert not view["trackers"][0]["enable"]


def test_user_preferences_survive(tmp_path):
    cfg = yaml.safe_load((FIXTURES / "1.2.yaml").read_bytes())
    cfg["cloudflare"].update(cron="23 7 * * *", enable=False)
    cfg["hosts_sources"] = cfg["hosts_sources"][-2:]
    cfg["hosts_sources"][0].update(enable=False, name="keep this")
    cfg["hosts_sources"][1].update(url="https://my.example.org/sub")
    cfg["trackers"] = [dict(domain="https://tt.example.org:8080/announce?key=foo", enable=False)]
    cfg["cloudflare_domains"] = "EXAMPLE.org."
    cfg["more"] = "future"
    cfg["torrent_clients"] = {"transmission": dict(username="a", password="b", port=7777, enable=True)}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    store = ConfigStore(tmp_path)
    data = store.read()
    assert data["more"] == "future"
    assert not data["subscriptions"]["enable"]
    assert data["cloudflare_domains"] == ["example.org"]
    assert data["cloudflare"]["cron"] == "23 7 * * *"
    assert data["torrent_clients"][0]["password"] == "b"
    assert data["trackers"] == [dict(domain="tt.example.org", name="tt.example.org", enable=False)]
    first, second = data["hosts_sources"]
    assert first["enable"] is False and first["name"] == "keep this"
    assert second["url"] == "https://my.example.org/sub"
    store.update(lambda fresh: fresh.update(hosts_sources=[], trackers=[]))
    assert not ConfigStore(tmp_path).read()["hosts_sources"]


@pytest.mark.parametrize("data", [b"foo: [", b"", b"null", b"config_version: '9.0'"])
def test_no_corrupt_overwrite(tmp_path, data):
    file = tmp_path / "config.yaml"
    file.write_bytes(data)
    with pytest.raises(ValueError):
        ConfigStore(tmp_path)
    assert file.read_bytes() == data


def test_backup_rollback_preserves_outside_bytes(tmp_path):
    file = tmp_path / "hosts"
    header = b"\xef\xbb\xbf127.0.0.1 localhost\r\n# user \xff\n192.168.1.2 nas my.example.org\r\n"
    old = START + b"\r\n1.1.1.1 old.example.org\r\n" + END + b"\r\n"
    footer = b"# footer\r\n"
    file.write_bytes(header + old + footer)
    writer = HostsFile(file, tmp_path)
    new = [("manual", [("my.example.org", "1.2.3.4"), ("ok.example.org", "::1")])]
    assert writer.apply(new) == dict(count=1, skipped=1, paused=False, changed=True)
    assert not writer.apply(new)["changed"]
    assert b"1.2.3.4" not in file.read_bytes()
    file.write_bytes(file.read_bytes() + b"# later\n")
    writer.restore("hosts-original.bak")
    assert file.read_bytes() == header + old + footer + b"# later\n"
    assert writer.apply([])["paused"]
    writer.restore(None)
    assert file.read_bytes() == header + footer + b"# later\n"
    assert not writer.apply(new, resume=True)["paused"]


@pytest.mark.parametrize(
    "malformed", [START, END, END + b"\n" + START, START + b"\n" + START + b"\n" + END]
)
def test_broken_markers_are_not_touched(tmp_path, malformed):
    file = tmp_path / "hosts"
    file.write_bytes(malformed)
    with pytest.raises(ValueError):
        HostsFile(file, tmp_path).apply([])
    assert file.read_bytes() == malformed


def test_duplicate_blocks_collapse():
    block = START + b"\n1.1.1.1 old.example\n" + END + b"\n"
    head, _, tail = split_hosts(b"# a\n" + block + b"# b\n" + block + b"# c\n")
    assert head + tail == b"# a\n# b\n# c\n"


def test_in_place_write_failure_rolls_back_and_keeps_snapshot(tmp_path, monkeypatch):
    hosts = tmp_path / "hosts"
    initial = b"# protected\n127.0.0.1 localhost\n"
    hosts.write_bytes(initial)
    writer = HostsFile(hosts, tmp_path)
    commit = writer._commit

    def partial(handle, contents):
        if contents != initial:
            handle.seek(0)
            handle.write(b"partial")
            raise OSError("interrupted")
        commit(handle, contents)

    monkeypatch.setattr(writer, "_commit", partial)
    with pytest.raises(OSError):
        writer.apply([("custom", [("demo.example.org", "192.0.2.12")])])
    assert hosts.read_bytes() == initial
    assert [p.read_bytes() for p in writer.backups.glob("hosts-auto-*.bak")] == [initial]


def test_external_config_change_is_preserved(tmp_path):
    store = ConfigStore(tmp_path)
    external = store.path.read_bytes() + b"# user change\n"
    store.path.write_bytes(external)
    with pytest.raises(ValueError):
        store.update(lambda c: c.update(trackers=[{"domain": "foo.example.org"}]))
    assert store.path.read_bytes() == external
    assert not store.read()["trackers"]


def test_invalid_schedule_does_not_replace_an_existing_bootstrap_file(tmp_path):
    raw = b"cloudflare:\n  cron: broken\n"
    (tmp_path / "config.yaml").write_bytes(raw)
    initial = tmp_path / "initial-password.txt"
    initial.write_bytes(b"unchanged")
    with pytest.raises(ValueError):
        ConfigStore(tmp_path)
    assert initial.read_bytes() == b"unchanged"
    assert (tmp_path / "config.yaml").read_bytes() == raw


def test_reset_rotates_signing_key_and_preserves_other_preferences(tmp_path):
    store = ConfigStore(tmp_path)
    before = store.read()
    raw = store.read()
    raw["auth"]["password_hash"] = ""
    store.path.write_text(yaml.safe_dump(raw), encoding="utf8")
    after = ConfigStore(tmp_path).read()
    assert after["auth"]["secret_key"] != before["auth"]["secret_key"]
    assert after["auth"]["password_hash"] != before["auth"]["password_hash"]
    assert after["hosts_sources"] == before["hosts_sources"]


def test_unexpected_extra_hosts_line_is_never_written(tmp_path):
    writer = HostsFile(tmp_path / "hosts", tmp_path, preview=True)
    before = writer.read()
    with pytest.raises(ValueError):
        writer.apply([("test", [("good.example\n127.0.0.1 second.example", "192.0.2.1")])])
    assert writer.read() == before
