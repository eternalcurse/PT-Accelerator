"""Treat remote hosts files as untrusted candidate lists, never as system files."""

import hashlib
import ipaddress
import json
import logging
import math
import os
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import dns.exception
import dns.resolver
import requests
import urllib3

from app.models import REGISTRIES, hostname, public_ip, source_url, within
from app.storage import read_json, write_json

LOG = logging.getLogger(__name__)
GITHUB = (
    "github.com",
    "github.io",
    "githubassets.com",
    "githubusercontent.com",
    "githubapp.com",
    "githubcloud.com",
    "githubstatus.com",
    "githubcopilot.com",
    "github.blog",
    "github-community.s3.amazonaws.com",
    "github-production-release-asset-2e65be.s3.amazonaws.com",
    "github-production-user-asset-6210df.s3.amazonaws.com",
    "github-production-repository-file-5c1aeb.s3.amazonaws.com",
    "github.global.ssl.fastly.net",
    "github.map.fastly.net",
    "github.githubassets.com",
)
TMDB = ("themoviedb.org", "tmdb.org")
PROFILES = {"github": GITHUB, "tmdb": TMDB, "both": GITHUB + TMDB, "custom": ()}
CORE_GITHUB = ("github.com", "raw.githubusercontent.com")
CORE_TMDB = ("api.themoviedb.org", "image.tmdb.org")
REQUIRED = {"github": CORE_GITHUB, "tmdb": CORE_TMDB, "both": CORE_GITHUB + CORE_TMDB, "custom": ()}
MAX_BYTES = 1024 * 1024
MAX_NAMES = 300
MAX_CANDIDATES = 6
# Keep candidate verification independent of the HTTP client's hostname settings.
TLS = ssl.create_default_context()


class SourceError(ValueError):
    """A short, safe message for the dashboard, with no URLs or raw payloads."""


def fingerprint(source: dict) -> str:
    identity = [source.get(key) for key in ("url", "mirrors", "profile", "domains")]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def _targets(host, port, proxy, allow_private):
    if proxy and allow_private:
        yield None
        return
    try:
        direct = list(
            dict.fromkeys(info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM))
        )
    except OSError as exc:
        raise SourceError("订阅地址解析失败") from exc
    if not direct or (not allow_private and any(not public_ip(ip) for ip in direct)):
        raise SourceError("订阅未解析到公网地址")
    if proxy:
        yield None
        return
    direct.sort(key=lambda ip: ":" in ip)
    yield direct[0]
    # A previous managed mapping for raw.githubusercontent.com can go stale.
    # Retry against the NAS resolver, independently of the hosts file. Never contact
    # an external DNS service and never use a private answer without explicit opt-in.
    if not allow_private and not public_ip(host):
        for kind in ("A", "AAAA"):
            try:
                answers = dns.resolver.resolve(host.rstrip(".") + ".", kind, lifetime=2, search=False)
                for answer in answers:
                    ip = answer.address
                    if ip not in direct and public_ip(ip):
                        yield ip
                        break
            except (dns.exception.DNSException, OSError, UnicodeError):
                continue
    yield from direct[1:3]


def _response_body(response, deadline):
    if response.status in {301, 302, 303, 307, 308}:
        location = response.headers.get("Location", "")
        if not location:
            raise SourceError("订阅跳转地址为空")
        return location
    if response.status != 200:
        raise SourceError(f"HTTP {response.status}")
    if "html" in response.headers.get("Content-Type", "").lower():
        raise SourceError("订阅返回了网页")
    if response.headers.get("Content-Encoding", "identity").lower() not in ("", "identity"):
        raise SourceError("不支持的订阅编码")
    body = bytearray()
    while block := response.read1(16384, decode_content=False):
        body.extend(block)
        if len(body) > MAX_BYTES:
            raise SourceError("订阅文件超过 1 MiB")
        if time.monotonic() > deadline:
            raise SourceError("下载超时")
    if not body:
        raise SourceError("订阅为空")
    return bytes(body)


def _get(url, deadline):
    parsed = urlsplit(source_url(url))
    host = parsed.hostname
    secure = parsed.scheme == "https"
    port = parsed.port or (443 if secure else 80)
    proxy = requests.utils.select_proxy(url, requests.utils.get_environ_proxies(url))
    for ip in _targets(host, port, proxy, os.getenv("PTA_ALLOW_LAN_SOURCES") == "1"):
        left = deadline - time.monotonic()
        if left <= 0:
            raise SourceError("下载超时")
        if proxy:
            pool = urllib3.ProxyManager(proxy, ssl_context=ssl.create_default_context())
            target = url
        else:
            if secure:
                pool = urllib3.HTTPSConnectionPool(
                    ip,
                    port,
                    server_hostname=host,
                    assert_hostname=host,
                    ssl_context=ssl.create_default_context(),
                )
            else:
                pool = urllib3.HTTPConnectionPool(ip, port)
            target = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
        response = None
        try:
            response = pool.request(
                "GET",
                target,
                headers={
                    "User-Agent": "PT-Accelerator/1.3",
                    "Accept": "text/plain, */*",
                    "Accept-Encoding": "identity",
                    "Host": parsed.netloc,
                },
                redirect=False,
                preload_content=False,
                retries=False,
                timeout=urllib3.Timeout(connect=3, read=5, total=min(8, left)),
            )
            return _response_body(response, deadline)
        except (urllib3.exceptions.HTTPError, OSError):
            continue
        finally:
            if response is not None:
                response.close()
            if proxy:
                pool.clear()
            else:
                pool.close()
    raise SourceError("连接订阅地址失败")


def download(url: str) -> bytes:
    """Bounded HTTP retrieval. Pin direct requests to a validated address at each hop."""
    deadline = time.monotonic() + 15
    for _ in range(4):
        result = _get(url, deadline)
        if isinstance(result, bytes):
            return result
        following = urljoin(url, result)
        if url.lower().startswith("https://") and not following.lower().startswith("https://"):
            raise SourceError("禁止降级至 HTTP")
        url = following
    raise SourceError("订阅重定向过多")


def parse(data: bytes, source: dict) -> dict[str, list[str]]:
    """Ignore aliases outside the subscription's scope, comments and non-public records."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError as exc:
        raise SourceError("需要 UTF-8 文本") from exc
    if "\0" in text or "<html" in text.lower() or "<!doctype" in text.lower():
        raise SourceError("内容不是 Hosts 文件")
    profile = source.get("profile", "custom")
    allowed = PROFILES[profile] or tuple(source.get("domains", []))
    records = {}
    for line in text.splitlines():
        fields = line.partition("#")[0].split()
        if len(fields) < 2 or not public_ip(fields[0]):
            continue
        ip = str(ipaddress.ip_address(fields[0]))
        for raw in fields[1:]:
            try:
                name = hostname(raw)
            except ValueError:
                continue
            if any(within(name, suffix) for suffix in REGISTRIES):
                continue
            if allowed and not any(within(name, suffix) for suffix in allowed):
                continue
            ips = records.setdefault(name, [])
            if len(records) > MAX_NAMES:
                raise SourceError("订阅域名过多，请限制域名范围")
            if ip not in ips and len(ips) < MAX_CANDIDATES:
                ips.append(ip)
    if not records:
        raise SourceError("没有适用的公网域名记录")
    if profile in {"github", "both"} and not set(CORE_GITHUB) <= records.keys():
        raise SourceError("缺少 GitHub 主站或原始文件域名")
    if profile in {"tmdb", "both"} and not set(CORE_TMDB) <= records.keys():
        raise SourceError("缺少 TMDB 接口或图片域名")
    # Give essential domains a chance to finish before the per-source TLS deadline.
    return {name: records[name] for name in REQUIRED[profile]} | records


def active_names(source, entries, config):
    enabled = (
        {"4", "6"} if config is None else {f for f in ("4", "6") if config["cloudflare"]["ipv" + f]}
    )
    names = {name for name, families in entries.items() if enabled.intersection(families)}
    required = set(REQUIRED[source.get("profile", "custom")])
    return names if not required or names.intersection(required) else set()


def live_entries(state, cutoff):
    # Each address keeps its own validation time. A working main site must not
    # refresh the expiry of a broken image or raw file domain indefinitely.
    live = {}
    for name, families in state.get("entries", {}).items():
        for family, (ms, ip, seen) in families.items():
            if seen >= cutoff:
                live.setdefault(name, {})[family] = [ms, ip, seen]
    return live


def tls_latency(name: str, ip: str) -> float | None:
    """A TCP connection alone says nothing about whether the target host works."""
    if not public_ip(ip):
        return None
    started = time.monotonic()
    try:
        with (
            socket.create_connection((ip, 443), timeout=2) as conn,
            TLS.wrap_socket(conn, server_hostname=name),
        ):
            return round((time.monotonic() - started) * 1000, 2)
    except (OSError, ValueError):
        return None


def verified(records: dict, probe=tls_latency, budget=25) -> dict:
    deadline = time.monotonic() + budget

    def check(name, ip):
        if time.monotonic() >= deadline:
            return None
        return probe(name, ip)

    result = {}
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="hosts-tls") as workers:
        pending = {
            workers.submit(check, name, ip): (name, ip) for name, ips in records.items() for ip in ips
        }
        for future in as_completed(pending):
            latency = future.result()
            if latency is None:
                continue
            name, ip = pending[future]
            key = "6" if ":" in ip else "4"
            current = result.setdefault(name, {})
            pair = [latency, ip]
            if key not in current or pair < current[key]:
                current[key] = pair
    return result


class SourceService:
    def __init__(self, folder: Path, *, fetch=download, probe=tls_latency, clock=time.time):
        self.folder = folder / "sources"
        self.fetch = fetch
        self.probe = probe
        self.clock = clock

    def _file(self, source):
        return self.folder / (hashlib.sha256(source["id"].encode()).hexdigest() + ".json")

    def _read(self, source):
        saved = read_json(self._file(source))
        if saved.get("signature") != fingerprint(source):
            return {}
        # Cache is disposable. Treat invalid entries like an empty cache so one
        # broken source cannot prevent the others, the dashboard or recovery.
        try:
            allowed = PROFILES[source.get("profile", "custom")] or source.get("domains", [])
            if not math.isfinite(saved["last_attempt"]):
                return {}
            for name, families in saved.get("entries", {}).items():
                if (
                    hostname(name) != name
                    or any(within(name, d) for d in REGISTRIES)
                    or (allowed and not any(within(name, d) for d in allowed))
                ):
                    return {}
                for family, (ms, ip, seen) in families.items():
                    if (
                        not math.isfinite(ms)
                        or ms < 0
                        or not public_ip(ip)
                        or family != ("6" if ":" in ip else "4")
                        or not 0 <= seen <= saved["last_success"] <= saved["last_attempt"]
                    ):
                        return {}
        except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
            return {}
        return saved

    def _attempt(self, source, config=None):
        last_error = "下载失败"
        partial = None
        best_score = (0, 0)
        required = set(REQUIRED[source.get("profile", "custom")])
        for index, url in enumerate(dict.fromkeys([source["url"], *source.get("mirrors", [])])):
            try:
                records = parse(self.fetch(url), source)
                valid = verified(records, self.probe)
                names = active_names(source, valid, config)
                if not names:
                    raise SourceError("当前 IP 协议下关键域名未通过 HTTPS 验证")
                result = dict(
                    endpoint=index,
                    total=len(records),
                    entries=valid,
                    listed=list(records),
                    missing=sorted(required - names),
                )
                if not result["missing"]:
                    return result
                score = (len(required.intersection(names)), len(names))
                if score > best_score:
                    partial, best_score = result, score
            except SourceError as exc:
                last_error = str(exc)
            except (urllib3.exceptions.HTTPError, OSError, requests.RequestException, ValueError):
                last_error = "下载失败或地址无效"
        if partial:
            return partial
        raise SourceError(last_error)

    def test(self, source, config=None):
        try:
            result = self._attempt(source, config)
            return {
                "success": True,
                "partial": bool(result["missing"]),
                "endpoint": result["endpoint"],
                "total": result["total"],
                "count": len(active_names(source, result["entries"], config)),
                "message": "订阅检查完成，未写入 Hosts",
            }
        except SourceError as exc:
            return {"success": False, "message": str(exc)}

    def refresh_one(self, source, config=None):
        state = self._read(source)
        try:
            result = self._attempt(source, config)
            now = self.clock()
            cutoff = now - (config["subscriptions"]["cache_days"] if config else 3) * 86400
            previous = live_entries(state, cutoff)
            listed = set(result.pop("listed"))
            fresh = {
                name: {f: [ms, ip, now] for f, (ms, ip) in families.items()}
                for name, families in result["entries"].items()
            }
            for name in listed.intersection(previous):
                for family, record in previous[name].items():
                    fresh.setdefault(name, {}).setdefault(family, record)
            result["entries"] = fresh
            state.update(result, last_success=now, error="")
        except SourceError as exc:
            state["error"] = str(exc)
        state.update(last_attempt=self.clock(), signature=fingerprint(source))
        write_json(self._file(source), state)

    def refresh(self, config):
        active = [s for s in config["hosts_sources"] if s["enable"]]
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="hosts-source") as workers:
            list(workers.map(lambda source: self.refresh_one(source, config), active))
        return self.collect(config)[1]

    def collect(self, config):
        """Rebuild only from currently enabled sources. Never resolve through our own hosts."""
        merged = {}
        statuses = {}
        for item in config["hosts_sources"]:
            state = self._read(item)
            cutoff = self.clock() - config["subscriptions"]["cache_days"] * 86400
            entries = live_entries(state, cutoff)
            names = active_names(item, entries, config)
            recent = state.get("last_success") is not None and state["last_success"] >= cutoff
            fresh = {
                d: {f for f, entry in families.items() if entry[2] == state["last_success"]}
                for d, families in entries.items()
            }
            missing = set(REQUIRED[item.get("profile", "custom")]) - active_names(item, fresh, config)
            if not item["enable"]:
                status = "disabled"
            elif not state:
                status = "pending"
            elif not recent:
                status = "expired" if state.get("last_success") else "failed"
            elif not names:
                status = "failed"
                state["error"] = "当前 IP 协议下没有可用的关键域名，请刷新订阅"
            elif state.get("error"):
                status = "cached"
            elif missing:
                status = "partial"
                state["error"] = "未通过验证的域名 · " + "、".join(sorted(missing))
            else:
                status = "healthy"
            statuses[item["id"]] = {
                "status": status,
                "count": len(names) if recent and item["enable"] else 0,
                **{
                    key: state.get(key)
                    for key in ("last_success", "last_attempt", "error", "total", "endpoint")
                },
            }
            if status not in ("cached", "healthy", "partial"):
                continue
            for name, families in entries.items():
                for family, (ms, ip, seen) in families.items():
                    if family == "6" and not config["cloudflare"]["ipv6"]:
                        continue
                    if family == "4" and not config["cloudflare"]["ipv4"]:
                        continue
                    key = (name, family)
                    # Prefer fresh checks over previously verified data at a similar latency.
                    candidate = (status == "cached" or seen < state["last_success"], ms, ip)
                    if key not in merged or candidate < merged[key]:
                        merged[key] = candidate
        return [(name, v[2]) for (name, _), v in sorted(merged.items())], statuses

    def prune(self, config):
        keep = {self._file(source) for source in config["hosts_sources"] if source["enable"]}
        for path in self.folder.glob("*.json"):
            if path not in keep:
                path.unlink(missing_ok=True)
