import pytest

from app.config import ConfigStore
from app.services.cloudflare_speed_test import arguments, classify, parse_result
from app.services.engine import Engine
from app.services.hosts_manager import HostsFile
from app.services.scheduler import SchedulerService


@pytest.fixture()
def engine(tmp_path, monkeypatch):
    store = ConfigStore(tmp_path)
    h = HostsFile(tmp_path / "test-hosts", tmp_path, preview=True)
    e = Engine(store, h)
    e.sources.probe = lambda name, ip: 12
    e.sources.fetch = lambda url: b"140.82.112.4 github.com\n185.199.110.133 raw.githubusercontent.com"
    e.classify = lambda names, rules: classify(names, rules, lookup=lambda name: "cloudflare")

    def cf(family, cfg):
        return {"ip": "104.16.100.2" if family == 4 else "2606:4700:4700::1111"}

    e.speed.run = cf
    store.update(lambda c: c.update(hosts_sources=c["hosts_sources"][:1]))
    return e


def mute(text):
    pass


def test_independent_sources_and_empty_trackers(engine):
    def failed(*args):
        raise ValueError("测速未完成")

    engine.speed.run = failed
    engine.store.update(lambda c: c["cloudflare"].update(enable=False))
    scheduler = SchedulerService(engine)
    try:
        scheduler.start()
        assert set(scheduler.status()["next"]) == {"sources"}
        scheduler.submit("all")
        assert scheduler.idle.wait(5)
        assert scheduler.status()["history"]["all"]["status"] == "partial"
        assert b"raw.githubusercontent.com" in engine.hosts.read()
        scheduler.submit("speed")
        assert scheduler.idle.wait(5)
        assert scheduler.status()["history"]["speed"]["status"] == "failed"
    finally:
        scheduler.stop()


def test_new_config_not_lost_during_speed(engine):
    item = {"domain": "test.example.org", "name": "test", "enable": True}
    engine.store.update(lambda c: c.update(trackers=[item]))

    def speed(family, cf):
        engine.store.update(
            lambda c: c.update(torrent_clients=[dict(id="new", name="new", enable=False)])
        )
        return {"ip": "104.16.20.1"}

    engine.speed.run = speed
    assert engine.perform("speed", mute)[0] == "success"
    assert ConfigStore(engine.store.folder).read()["torrent_clients"][0]["id"] == "new"
    assert b"104.16.20.1\ttest.example.org" in engine.hosts.read()
    engine.classify = lambda names, rules: {n: "unknown" for n in names}
    engine.perform("update", mute)
    assert b"test.example.org" in engine.hosts.read()
    engine.classify = lambda names, rules: {n: "other" for n in names}
    engine.perform("update", mute)
    assert engine.store.read()["trackers"] == [item]
    assert b"test.example.org" not in engine.hosts.read()


def test_priority_and_user_choice(engine):
    def custom(c):
        c["custom_hosts"] = [dict(domain="github.com", ip="192.168.1.9", enable=True)]
        c["cloudflare"]["ipv6"] = True
        c["trackers"] = [
            dict(enable=False, domain="raw.githubusercontent.com"),
            dict(enable=True, domain="ok.example.org"),
        ]

    engine.store.update(custom)
    assert engine.perform("all", mute)[0] == "success"
    current = engine.hosts.read()
    assert b"192.168.1.9\tgithub.com" in current and b"140.82.112.4" not in current
    assert b"raw.githubusercontent.com" not in current
    assert b"2606:4700:4700::1111\tok.example.org" in current
    assert b"104.16.100.2\tok.example.org" in current


def test_import_is_additive_and_respects_deletions(engine):
    engine.store.update(
        lambda c: c.update(
            torrent_clients=[{"enable": True, "id": "1"}],
            excluded_trackers=["removed.example.org"],
            trackers=[dict(domain="old.example.org", enable=False)],
        )
    )
    engine.client = lambda *args, **kwargs: (
        "5.2",
        {"new.example.org", "removed.example.org", "old.example.org"},
    )
    engine.perform("import", mute)
    engine.perform("import", mute)
    items = engine.store.read()["trackers"]
    assert [i["domain"] for i in items] == ["old.example.org", "new.example.org"]
    assert not items[0]["enable"]


def test_safe_cfst_arguments_and_results(tmp_path):
    file = tmp_path / "result.csv"
    file.write_text(
        "IP,sent,received,loss,delay,speed\n127.0.0.1,1,1,0,10,9\n"
        "104.16.1.2,1,0,1,11,0\n104.16.1.1,1,1,0,12,12\n",
        encoding="utf8",
    )
    args = arguments({"additional_args": "-n 200 -dn 1 -tl 150 -sl 10 -p 0"})
    assert "-dd" not in args and "150" in args
    assert parse_result(file, 4, args)["ip"] == "104.16.1.1"
    with pytest.raises(ValueError):
        parse_result(file, 6, args)
    for bad in ("-o custom", "-ip 10.0.0.1", "-t -1", "-tlr 2", "-n 0", "-n 1;echo", "-dd -dd"):
        with pytest.raises(ValueError):
            arguments({"additional_args": bad})


def test_first_subscription_job_keeps_pt_and_failed_group_only(tmp_path):
    import yaml

    from app.config import GITLAB, TMDB
    from app.services.hosts_manager import END, START

    raw = {
        "trackers": [{"domain": "pt.example.org", "enable": True}],
        "hosts_sources": [dict(url=GITLAB), dict(url="https://ghfast.top/" + TMDB)],
    }
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    hosts = tmp_path / "hosts"
    old = (
        "# ===== PT站点加速开始 ===== #\n104.16.1.23 pt.example.org\n"
        "# ===== MergedHosts开始 ===== #\n140.82.112.2 github.com\n"
        "3.1.2.3 api.themoviedb.org\n3.1.2.4 image.tmdb.org\n8.8.8.8 unlisted.example.org\n"
    )
    hosts.write_bytes(START + b"\n" + old.encode() + END + b"\n")
    e = Engine(ConfigStore(tmp_path), HostsFile(hosts, tmp_path))
    e.classify = lambda names, rules: {n: "unknown" for n in names}
    e.sources.probe = lambda name, ip: 5
    e.sources.fetch = lambda url: b"140.82.112.4 github.com\n185.199.110.133 raw.githubusercontent.com"
    assert e.perform("sources", mute)[0] == "partial"
    data = hosts.read_bytes()
    assert b"104.16.1.23\tpt.example.org" in data and b"image.tmdb.org" in data
    assert b"140.82.112.4\tgithub.com" in data and b"140.82.112.2" not in data
    assert b"unlisted.example.org" not in data
    e.state["checks"]["pt.example.org"]["confirmed"] -= 4 * 86400
    e.perform("update", mute)
    assert b"pt.example.org" not in hosts.read_bytes()
    e.store.update(lambda c: c["hosts_sources"].pop())
    e.perform("apply", mute)
    assert b"tmdb.org" not in hosts.read_bytes()


def test_published_cfst_bounds():
    from app.services.cloudflare_speed_test import is_cf_ip

    assert is_cf_ip("104.27.255.255", 4)
    assert not is_cf_ip("104.28.0.1", 4)
    assert not is_cf_ip("127.0.0.1", 4)
    assert is_cf_ip("2606:4700::1111", 6)


def test_legacy_network_file_and_ipv6_arguments(tmp_path, monkeypatch):
    import subprocess
    from pathlib import Path

    from app.services.cloudflare_speed_test import CloudflareSpeedTestService

    service = CloudflareSpeedTestService(tmp_path)
    service.binary = str(tmp_path / "cfst")
    (tmp_path / "cfst").mkdir()
    v4 = tmp_path / "cfst" / "ip.txt"
    v4.write_text("104.16.0.0/12\n")
    (tmp_path / "cfst" / "ipv6.txt").write_text("2606:4700::/32\n")
    ips = ["104.16.1.1", "2606:4700::1111"]
    files = ["104.16.0.0/13\n104.24.0.0/14\n", "2606:4700::/32\n"]

    def fake(args, **kwargs):
        assert kwargs["timeout"] == 600 and "-dd" in args and "-ipv6" not in args
        assert not kwargs.get("shell") and len(set(args[1::2])) > 1
        assert Path(args[args.index("-f") + 1]).read_text() == files.pop(0)
        Path(args[args.index("-o") + 1]).write_text(ips.pop(0) + ",1,1,0,8.5,0\n")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", fake)
    for family in [4, 6]:
        assert service.run(family, {})["ms"] == 8.5
    v4.write_text("192.0.2.1/32\n")
    with pytest.raises(ValueError):
        service.run(4, {})


def test_running_update_serializes_changes_and_blocks_restore(engine):
    import threading

    started = threading.Event()
    release = threading.Event()
    visited = []

    def speed(family, cfg):
        visited.append("speed")
        started.set()
        assert release.wait(5)
        return {"ip": "104.16.1.9"}

    engine.speed.run = speed
    scheduler = SchedulerService(engine)
    try:
        scheduler.submit("speed")
        assert started.wait(3)
        assert scheduler.submit("speed") == "running"
        scheduler.submit("apply")
        scheduler.submit("apply")
        assert scheduler.status()["pending"] == ["apply"]
        with pytest.raises(ValueError):
            scheduler.recover(None)
        engine.store.update(
            lambda c: c.update(custom_hosts=[{"domain": "new.example.org", "ip": "192.0.2.1"}])
        )
        release.set()
        assert scheduler.idle.wait(5)
        assert visited == ["speed"]
        assert b"new.example.org" in engine.hosts.read()
        assert scheduler.status()["history"]["apply"]["status"] == "success"
    finally:
        release.set()
        scheduler.stop()


def test_missed_cron_catchup_runs_only_once(engine):
    import time

    engine.store.update(lambda c: c["cloudflare"].update(enable=False))
    scheduler = SchedulerService(engine)
    before = time.time() - 2 * 86400
    scheduler.history = {"sources": {"finished": before}}
    try:
        scheduler.start()
        assert scheduler.idle.wait(6)
        result = scheduler.status()["history"]["sources"]
        assert result["finished"] > before and result["status"] == "success"
        engine.store.update(lambda c: c["subscriptions"].update(enable=False))
        scheduler.configure()
        assert not scheduler.status()["next"]
    finally:
        scheduler.stop()
