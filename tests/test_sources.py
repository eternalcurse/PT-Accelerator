import pytest

from app.config import builtin
from app.services.sources import SourceError, SourceService, parse

GOOD = b"""# comment
140.82.112.4 github.com API.GitHub.com. # other.net
185.199.110.133 raw.githubusercontent.com
127.0.0.1 github.com localhost
::1 github.com
10.0.0.1 foo.example.org
8.8.8.8 evilgithub.com docker.io unrelated.example.org
140.82.112.4 github.com
2606:4700:4700::1111 github.com
"""


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"<html> OK",
        b"127.0.0.1 localhost\n::1 localhost",
        b"not.an.ip github.com",
        b"185.199.110.133 raw.githubusercontent.com",
        b"\xff\xff",
        GOOD + b"<!DOCTYPE HTML>",
    ],
)
def test_untrusted_content(bad):
    with pytest.raises(SourceError):
        parse(bad, builtin("ineo6"))


def test_parser_limits_and_scopes():
    got = parse(GOOD, builtin("github520"))
    assert got == {
        "github.com": ["140.82.112.4", "2606:4700:4700::1111"],
        "api.github.com": ["140.82.112.4"],
        "raw.githubusercontent.com": ["185.199.110.133"],
    }
    assert parse(GOOD, {"profile": "custom", "domains": ["example.org"]}) == {
        "unrelated.example.org": ["8.8.8.8"]
    }
    with pytest.raises(SourceError):
        parse(GOOD, builtin("tmdb"))


def test_mirrors_persistence_expiration_and_disabling(tmp_path):
    now = [1000]
    source = builtin("ineo6")
    cfg = {
        "hosts_sources": [source],
        "cloudflare": {"ipv4": True, "ipv6": False},
        "subscriptions": {"cache_days": 2},
    }

    def fetch(url):
        return GOOD if url == source["mirrors"][0] else b"<html> maintenance"

    service = SourceService(tmp_path, fetch=fetch, probe=lambda name, ip: 12, clock=lambda: now[0])
    assert service.test(source)["count"] == 3
    assert service.collect(cfg)[0] == []
    status = service.refresh(cfg)["ineo6"]
    assert status["status"] == "healthy" and status["endpoint"] == 1
    assert len(service.collect(cfg)[0]) == 3
    cfg["cloudflare"]["ipv6"] = True
    assert len(service.collect(cfg)[0]) == 4
    now[0] += 86400
    service = SourceService(
        tmp_path, fetch=lambda url: b"", probe=lambda name, ip: 1, clock=lambda: now[0]
    )
    assert service.refresh(cfg)["ineo6"]["status"] == "cached"
    assert len(service.collect(cfg)[0]) == 4
    now[0] += 86401
    assert service.refresh(cfg)["ineo6"]["status"] == "expired"
    assert not service.collect(cfg)[0]
    service.fetch = fetch
    service.refresh(cfg)
    source["enable"] = False
    assert not service.collect(cfg)[0]
    service.prune(cfg)
    source["enable"] = True
    assert not service.collect(cfg)[0]


def test_all_unreachable_and_url_change(tmp_path):
    source = builtin("ineo6")
    cfg = {
        "hosts_sources": [source],
        "cloudflare": {"ipv4": True, "ipv6": False},
        "subscriptions": {"cache_days": 3},
    }
    service = SourceService(tmp_path, fetch=lambda url: GOOD, probe=lambda name, ip: None)
    assert service.refresh(cfg)["ineo6"]["status"] == "failed"
    assert service.collect(cfg)[0] == []
    service.probe = lambda name, ip: 10
    service.refresh(cfg)
    source["url"] = "https://example.org/changed"
    assert not service.collect(cfg)[0]
    assert service.collect(cfg)[1]["ineo6"]["status"] == "pending"


@pytest.mark.parametrize(
    ("key", "path", "required"),
    [
        ("github520", "521xueweihan/GitHub520@main/hosts", 2),
        ("hosts-check", "ChenXinBest/hosts_check@master/hosts.txt", 2),
        ("kekylin", "kekylin/hosts@main/hosts", 4),
    ],
)
def test_independent_delivery_when_raw_is_unreachable(tmp_path, key, path, required):
    source = builtin(key)
    cdn = "https://cdn.jsdelivr.net/gh/" + path
    attempts = []
    body = (
        b"140.82.112.4 github.com\n185.199.110.133 raw.githubusercontent.com\n"
        b"104.16.1.1 api.themoviedb.org\n104.16.1.2 image.tmdb.org\n"
    )

    def fetch(url):
        attempts.append(url)
        if url != cdn:
            raise SourceError("connection failed")
        return body

    service = SourceService(tmp_path, fetch=fetch, probe=lambda name, ip: 8)
    result = service.test(source)
    assert result["success"] and not result["partial"] and result["count"] == required
    assert attempts == [source["url"], *source["mirrors"]] and attempts[-1] == cdn
    assert result["endpoint"] == len(attempts) - 1
    # An operator can remove the CDN in the UI. Never add it behind their back.
    source["mirrors"].remove(cdn)
    attempts.clear()
    assert not service.test(source)["success"] and cdn not in attempts


def test_missing_required_tls_retries_mirror_and_retains_cache(tmp_path):
    item = builtin("github520")
    cfg = {
        "hosts_sources": [item],
        "cloudflare": {"ipv4": True, "ipv6": False},
        "subscriptions": {"cache_days": 1},
    }
    tried = []

    def fetch(url):
        tried.append(url)
        return GOOD if url != item["url"] else GOOD.replace(b"185.199.110.133", b"185.199.109.133")

    service = SourceService(
        tmp_path, fetch=fetch, probe=lambda name, ip: None if ip == "185.199.109.133" else 3
    )
    status = service.refresh(cfg)[item["id"]]
    assert status["endpoint"] == 1 and status["status"] == "healthy"
    assert tried == [item["url"], item["mirrors"][0]]
    service.probe = lambda name, ip: 1 if name == "api.github.com" else None
    assert not service.test(item, cfg)["success"]
    assert service.refresh(cfg)[item["id"]]["status"] == "cached"
    assert ("raw.githubusercontent.com", "185.199.110.133") in service.collect(cfg)[0]
    cfg["cloudflare"].update(ipv4=False, ipv6=True)
    assert service.collect(cfg)[0] == [("github.com", "2606:4700:4700::1111")]
    assert service.collect(cfg)[1][item["id"]]["status"] == "cached"
    assert not service.test(item, cfg)["success"]


def test_download_retries_stale_hosts_with_real_dns(monkeypatch):
    import ssl
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.services import sources

    monkeypatch.delenv("PTA_ALLOW_LAN_SOURCES", raising=False)
    monkeypatch.setattr(sources.requests.utils, "get_environ_proxies", lambda url: {})
    monkeypatch.setattr(
        sources.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, 0, ("185.199.108.133", 443))]
    )
    monkeypatch.setattr(
        sources.dns.resolver,
        "resolve",
        lambda *a, **k: [
            SimpleNamespace(address="127.0.0.1"),
            SimpleNamespace(address="185.199.109.133"),
        ],
    )
    calls = []

    def pool(ip, port, **opts):
        assert (
            port == 443
            and opts["server_hostname"] == opts["assert_hostname"] == "raw.githubusercontent.com"
        )
        assert opts["ssl_context"] is not sources.TLS
        calls.append(ip)
        conn = Mock()
        if len(calls) == 1:
            conn.request.side_effect = OSError()
        else:
            conn.request.return_value = Mock(status=200, headers={}, read1=Mock(side_effect=[GOOD, b""]))
        return conn

    monkeypatch.setattr(sources.urllib3, "HTTPSConnectionPool", pool)
    assert sources.download("https://raw.githubusercontent.com/list") == GOOD
    assert calls == ["185.199.108.133", "185.199.109.133"]
    assert sources.TLS.check_hostname and sources.TLS.verify_mode == ssl.CERT_REQUIRED


def test_redirects_and_limits(monkeypatch):
    import time
    from unittest.mock import Mock

    from app.services import sources

    monkeypatch.delenv("PTA_ALLOW_LAN_SOURCES", raising=False)
    monkeypatch.setattr(sources.requests.utils, "get_environ_proxies", lambda url: {})

    def lookup(host, *a, **k):
        return [
            (0, 0, 0, 0, ("127.0.0.1" if host == "internal.example.org" else "185.199.108.133", 443))
        ]

    monkeypatch.setattr(sources.socket, "getaddrinfo", lookup)
    pool = Mock()
    monkeypatch.setattr(sources.urllib3, "HTTPSConnectionPool", pool)
    for url in ["http://example.org/hosts", "https://internal.example.org/hosts"]:
        pool.return_value.request.return_value = Mock(status=302, headers={"Location": url})
        with pytest.raises(SourceError):
            sources.download("https://list.example.org")
    assert pool.call_count == 2
    for payload in [b"", b"z" * (sources.MAX_BYTES + 1)]:
        with pytest.raises(SourceError):
            sources._response_body(
                Mock(status=200, headers={}, read1=Mock(return_value=payload)), time.monotonic() + 3
            )


def test_only_edited_or_disabled_sources_lose_cache(tmp_path):
    a, b = builtin("ineo6"), builtin("github520")
    cfg = {
        "hosts_sources": [a, b],
        "cloudflare": {"ipv4": True, "ipv6": False},
        "subscriptions": {"cache_days": 3},
    }
    service = SourceService(tmp_path, fetch=lambda _: GOOD, probe=lambda name, ip: 2)
    service.refresh(cfg)
    a["url"] = "https://example.org/other"
    assert service.collect(cfg)[1][a["id"]]["status"] == "pending"
    assert service.collect(cfg)[1][b["id"]]["status"] == "healthy"
    cfg["hosts_sources"] = [a]
    service.prune(cfg)
    assert not service._read(b)
    assert not service.collect(cfg)[0]


def test_partial_success_cannot_extend_a_stale_address(tmp_path):
    now = [100]
    item = builtin("github520")
    cfg = {
        "hosts_sources": [item],
        "cloudflare": {"ipv4": True, "ipv6": False},
        "subscriptions": {"cache_days": 2},
    }
    service = SourceService(
        tmp_path, fetch=lambda url: GOOD, probe=lambda name, ip: 10, clock=lambda: now[0]
    )
    assert service.refresh(cfg)[item["id"]]["status"] == "healthy"
    raw = ("raw.githubusercontent.com", "185.199.110.133")
    service.probe = lambda name, ip: None if name == raw[0] else 7
    now[0] += 86400
    status = service.refresh(cfg)[item["id"]]
    assert status["status"] == "partial" and raw[0] in status["error"]
    assert raw in service.collect(cfg)[0]
    assert service.test(item, cfg)["partial"]
    now[0] += 86401
    service.refresh(cfg)
    collected, statuses = service.collect(cfg)
    assert statuses[item["id"]]["status"] == "partial"
    assert raw not in collected and ("github.com", "140.82.112.4") in collected
    service.probe = lambda name, ip: 4
    now[0] += 1
    assert service.refresh(cfg)[item["id"]]["status"] == "healthy"
    assert raw in service.collect(cfg)[0]


def test_corrupt_cache_is_isolated_and_rebuilt(tmp_path):
    from app.storage import read_json, write_json

    source = builtin("ineo6")
    other = builtin("github520")
    cfg = {
        "hosts_sources": [source, other],
        "cloudflare": {"ipv4": True, "ipv6": False},
        "subscriptions": {"cache_days": 1},
    }
    service = SourceService(tmp_path, fetch=lambda url: GOOD, probe=lambda name, ip: 10)
    service.refresh(cfg)
    path = service._file(source)
    state = read_json(path)
    for record in ([1, "127.0.0.1", state["last_success"]], [1, "140.82.112.4"], "broken"):
        state["entries"]["github.com"]["4"] = record
        write_json(path, state)
        records, status = service.collect(cfg)
        assert status[source["id"]]["status"] == "pending"
        assert status[other["id"]]["status"] == "healthy"
        assert ("github.com", "140.82.112.4") in records
    assert service.refresh(cfg)[source["id"]]["status"] == "healthy"
