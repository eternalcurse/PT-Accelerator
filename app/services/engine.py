"""One commit path for scheduled and manual work. Never save stale config snapshots."""

import logging
import time

from app.config import ConfigStore
from app.models import Record, hostname, public_ip, within
from app.services.cloudflare_speed_test import (
    CloudflareSpeedTestService,
    classify,
    is_cf_ip,
)
from app.services.hosts_manager import HostsFile, split_hosts
from app.services.sources import GITHUB, TMDB, SourceService, fingerprint
from app.services.torrent_clients import DownloaderError, query
from app.storage import read_json, write_json

LOG = logging.getLogger(__name__)


def source_set(config):
    return sorted(fingerprint(item) for item in config["hosts_sources"] if item["enable"])


def old_records(hosts, section):
    """Read public addresses from exactly one managed 1.x section."""
    try:
        body = split_hosts(hosts.read())[1].decode("utf-8", "replace")
    except (ValueError, OSError):
        return []
    found = []
    inside = False
    for line in body.splitlines():
        if line.startswith(f"# ===== {section}开始"):
            inside = True
        elif line.startswith("#"):
            inside = False
        elif inside:
            parts = line.split()
            if len(parts) == 2 and public_ip(parts[0]):
                try:
                    domain = hostname(parts[1])
                except ValueError:
                    continue
                found.append([domain, parts[0]])
    return found


def provider(name):
    if any(within(name, d) for d in GITHUB):
        return "github"
    if any(within(name, d) for d in TMDB):
        return "tmdb"
    return None


class Engine:
    def __init__(self, store: ConfigStore, hosts: HostsFile):
        self.store = store
        self.hosts = hosts
        self.sources = SourceService(store.folder)
        self.speed = CloudflareSpeedTestService(store.folder)
        self.classify = classify
        self.client = query
        self.path = store.folder / "runtime.json"
        self.state = read_json(self.path)
        self.state.setdefault("speed", {})
        self.state.setdefault("checks", {})
        if store.upgraded:
            cfg = store.read()
            now = time.time()
            self.state["legacy"] = {
                "time": now,
                "sources": source_set(cfg),
                "entries": [
                    [name, ip] for name, ip in old_records(hosts, "MergedHosts") if provider(name)
                ],
            }
            installed = {}
            for name, ip in old_records(hosts, "PT站点加速"):
                if is_cf_ip(ip):
                    installed.setdefault(name, {})["6" if ":" in ip else "4"] = ip
            self.state["checks"] = {}
            for item in cfg["trackers"]:
                name = item["domain"]
                if not item["enable"]:
                    continue
                fallback = installed.get(name, {})
                for family, key in ((4, "ip"), (6, "ipv6")):
                    if item.get(key) and is_cf_ip(item[key], family):
                        fallback.setdefault(str(family), item[key])
                if fallback:
                    # Preserve installed records during transient DNS failures only.
                    self.state["checks"][name] = dict(
                        time=0, state="unknown", confirmed=now, previous=fallback
                    )
            write_json(self.path, self.state)

    def refresh(self, progress):
        cfg = self.store.read()
        progress("正在获取订阅并验证域名证书")
        if not any(s["enable"] for s in cfg["hosts_sources"]):
            return "success", "没有启用的订阅"
        statuses = self.sources.refresh(cfg)
        active = [s for s in statuses.values() if s["status"] != "disabled"]
        good = sum(s["status"] == "healthy" for s in active)
        cached = sum(s["status"] == "cached" for s in active)
        partial = sum(s["status"] == "partial" for s in active)
        result = "success" if good == len(active) else ("partial" if good or partial else "failed")
        return result, f"订阅正常 {good}/{len(active)}，部分可用 {partial} 个，沿用缓存 {cached} 个"

    def speed_test(self, progress):
        settings = self.store.read()["cloudflare"]
        successful = {}
        errors = []
        for family in (4, 6):
            if not settings[f"ipv{family}"]:
                continue
            progress(f"正在优选 IPv{family}")
            try:
                result = self.speed.run(family, settings)
                successful[str(family)] = result
            except ValueError as exc:
                # Report only vetted messages. Never print arbitrary CLI input.
                msg = str(exc)
                if msg.startswith(("IPv", "CFST ", "测速", "未安装", "找不到", "最低延迟", "-")):
                    errors.append(msg[:100])
                else:
                    errors.append(f"IPv{family} 测速配置无效")
            except OSError:
                errors.append(f"IPv{family} 测速程序或文件不可用")
        with self.store.lock:
            current = self.store.read()["cloudflare"]
            if any(settings[k] != current[k] for k in ("ipv4", "ipv6", "download", "additional_args")):
                return "partial", "测速设置已变化，请重新测速"
            self.state["speed"].update(successful)
            write_json(self.path, self.state)
        label = "success" if not errors and successful else ("partial" if successful else "failed")
        lines = [f"IPv{k} 选用 {v['ip']}" for k, v in successful.items()] + errors
        return label, "，".join(lines) or "没有开启测速的协议"

    def import_trackers(self, progress):
        cfg = self.store.read()
        active = [client for client in cfg["torrent_clients"] if client["enable"]]
        if not active:
            return "failed", "没有启用的下载器"
        sources = []
        failed = 0
        for n, client in enumerate(active, 1):
            progress(f"读取下载器 {n}/{len(active)}")
            try:
                _, found = self.client(client, collect=True)
                sources.append((client, found))
            except DownloaderError:
                failed += 1
        if not sources:
            return "failed", "所有下载器读取失败，请在下载器页测试连接"
        progress("正在确认新域名是否使用 Cloudflare")
        names = set().union(*(names for _, names in sources))
        names.difference_update(t["domain"] for t in cfg["trackers"])
        names.difference_update(cfg["excluded_trackers"])
        detected = self.classify(names, cfg["cloudflare_domains"])
        valid = {name for name, v in detected.items() if v in ("manual", "cloudflare")}

        def merge(current):
            allowed = set()
            for previous, items in sources:
                if previous in current["torrent_clients"]:
                    allowed.update(items)
            allowed.intersection_update(valid)
            allowed.difference_update(t["domain"] for t in current["trackers"])
            allowed.difference_update(current["excluded_trackers"])
            if current["cloudflare_domains"] != cfg["cloudflare_domains"]:
                allowed = {
                    n
                    for n in allowed
                    if detected[n] == "cloudflare"
                    or any(within(n, rule) for rule in current["cloudflare_domains"])
                }
            for name in sorted(allowed):
                current["trackers"].append(dict(name=name, domain=name, enable=True))
            return allowed

        with self.store.lock:
            imported = self.store.update(merge)
            now = time.time()
            for name in imported:
                self.state["checks"][name] = dict(
                    time=now,
                    state=detected[name],
                    confirmed=now if detected[name] == "cloudflare" else 0,
                )
        added = len(imported)
        unknown = sum(v == "unknown" for v in detected.values())
        return (
            "partial" if failed or unknown else "success",
            f"新增 {added} 个 Tracker，{unknown} 个待确认，{failed} 个下载器未连接",
        )

    def check_trackers(self, progress, force=False):
        cfg = self.store.read()
        previous = self.state["checks"]
        pending = []
        now = time.time()
        for item in cfg["trackers"]:
            name = item["domain"]
            if not item["enable"]:
                continue
            saved = previous.get(name, {})
            expired = now - saved.get("time", 0) > (300 if saved.get("state") == "unknown" else 86400)
            changed = (saved.get("state") == "manual") != any(
                within(name, r) for r in cfg["cloudflare_domains"]
            )
            if force or expired or changed:
                pending.append(name)
        if not pending:
            return
        progress(f"检查 {len(pending)} 个 Tracker 的 Cloudflare 归属")
        checks = self.classify(pending, cfg["cloudflare_domains"])
        with self.store.lock:
            for name, value in checks.items():
                confirmed = previous.get(name, {}).get("confirmed", 0)
                if value == "cloudflare":
                    confirmed = now
                elif value != "unknown":
                    confirmed = 0
                prior = previous.get(name, {}).get("previous", {}) if value != "other" else {}
                previous[name] = dict(time=now, state=value, confirmed=confirmed, previous=prior)

    def retain_legacy(self, cfg, statuses, now):
        legacy = self.state.get("legacy")
        if not legacy:
            return []
        active = source_set(cfg)
        if (
            not active
            or legacy["sources"] != active
            or now - legacy["time"] > cfg["subscriptions"]["cache_days"] * 86400
        ):
            self.state.pop("legacy", None)
            return []
        # A successful GitHub update must not drop the TMDB fallback, and vice versa.
        pending = set()
        for profile in ("github", "tmdb"):
            group = [
                s for s in cfg["hosts_sources"] if s["enable"] and s["profile"] in (profile, "both")
            ]
            if group and not any(statuses[s["id"]]["status"] in ("healthy", "cached") for s in group):
                pending.add(profile)
        entries = [(d, ip) for d, ip in legacy["entries"] if provider(d) in pending]
        if not entries:
            self.state.pop("legacy", None)
        else:
            legacy["entries"] = entries
        return [(d, ip) for d, ip in entries if cfg["cloudflare"]["ipv6" if ":" in ip else "ipv4"]]

    def apply(self, *, resume=False):
        # Resolve settings at commit time. No network I/O is allowed while holding the lock.
        with self.store.lock:
            cfg = self.store.read()
            if self.hosts.paused and not resume:
                return {"paused": True, "changed": False}
            self.sources.prune(cfg)
            records, statuses = self.sources.collect(cfg)
            override = []
            for raw in cfg["custom_hosts"]:
                item = Record.model_validate(raw)
                if item.enable:
                    override.append((item.domain, item.ip))
            pt = []
            current = {}
            checks = self.state["checks"]
            now = time.time()
            tracking = {t["domain"] for t in cfg["trackers"]}
            self.state["checks"] = {k: v for k, v in checks.items() if k in tracking}
            for item in cfg["trackers"]:
                name = item["domain"]
                if not item["enable"]:
                    continue
                check = checks.get(name, {})
                manual = any(within(name, rule) for rule in cfg["cloudflare_domains"])
                if not manual and check.get("state") != "cloudflare":
                    if check.get("state") != "unknown" or now - check.get("confirmed", 0) > 3 * 86400:
                        continue
                current[name] = []
                for family, key in ((4, "ip"), (6, "ipv6")):
                    if not cfg["cloudflare"][f"ipv{family}"]:
                        continue
                    ip = (
                        self.state["speed"].get(str(family), {}).get("ip")
                        or check.get("previous", {}).get(str(family))
                        or item.get(key)
                    )
                    if ip and is_cf_ip(ip, family):
                        pt.append((name, ip))
                        current[name].append(ip)
            occupied = {(name, ":" in ip) for name, ip in records}
            records.extend(
                (name, ip)
                for name, ip in self.retain_legacy(cfg, statuses, now)
                if (name, ":" in ip) not in occupied
            )
            # Disabled or deleted trackers never re-enter through a third party or stale history.
            excluded = tracking | set(cfg["excluded_trackers"])
            records = [(d, ip) for d, ip in records if d not in excluded]
            sections = [("自定义", override), ("PT站点加速", pt), ("MergedHosts", records)]
            result = self.hosts.apply(sections, resume=resume)
            self.state["applied"] = {**result, "time": now}
            installed = {
                tuple(line.split())
                for line in split_hosts(self.hosts.read())[1].decode("utf-8", "replace").splitlines()
                if not line.startswith("#")
            }
            self.state["current"] = {
                name: [ip for ip in ips if (ip, name) in installed] for name, ips in current.items()
            }
            write_json(self.path, self.state)
            return result

    def perform(self, kind, progress):
        details = []
        steps = {"sources": self.refresh, "speed": self.speed_test, "import": self.import_trackers}
        actions = ("sources", "speed") if kind == "all" else (kind,)
        for action in actions:
            if action not in steps:
                continue
            try:
                details.append(steps[action](progress))
            except Exception as exc:
                LOG.error("任务步骤 %s 失败 (%s)", action, type(exc).__name__)
                details.append(("failed", "任务步骤执行失败，请检查配置及存储权限"))
        self.check_trackers(progress, force=kind in ("all", "speed", "update"))
        progress("正在合并并校验 Hosts")
        result = self.apply(resume=kind == "resume")
        if result.get("paused"):
            details.append(("partial", "Hosts 写入已暂停"))
        else:
            msg = f"管理区 {result['count']} 条记录" + (
                "，已写入" if result["changed"] else "，内容未变"
            )
            if result["skipped"]:
                msg += f"，保留外部同名记录 {result['skipped']} 条"
            if not details:
                details.append(("success", msg))
            else:
                details[-1] = (details[-1][0], details[-1][1] + "。" + msg)
        labels = {v for v, _ in details}
        return (
            next(iter(labels)) if len(labels) == 1 else "partial",
            "。".join(text for _, text in details),
        )
