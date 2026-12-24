"""Migrate old installations once. Only this class may commit changes to config.yaml."""

import copy
import logging
import os
import secrets
import threading
from pathlib import Path
from urllib.parse import urlsplit

import bcrypt
import yaml

from app import __version__
from app.models import ITEM_ID, Client, Record, Settings, Source, hostname, tracker_host
from app.storage import atomic_write, snapshot

LOG = logging.getLogger(__name__)
RAW = "https://raw.githubusercontent.com/"
TMDB = RAW + "cnwikee/CheckTMDB/refs/heads/main/Tmdb_host_ipv4"
CHECK = RAW + "ChenXinBest/hosts_check/refs/heads/master/hosts.txt"
BOTH = RAW + "kekylin/hosts/main/hosts"
GH520 = RAW + "521xueweihan/GitHub520/refs/heads/main/hosts"
HELLO = "https://raw.hellogithub.com/hosts"
JSDELIVR = "https://cdn.jsdelivr.net/gh/"
CDN = JSDELIVR + "cnwikee/CheckTMDB@main/Tmdb_host_ipv4"
CHECK_CDN = JSDELIVR + "ChenXinBest/hosts_check@master/hosts.txt"
BOTH_CDN = JSDELIVR + "kekylin/hosts@main/hosts"
GH520_CDN = JSDELIVR + "521xueweihan/GitHub520@main/hosts"
GITLAB = "https://gitlab.com/ineo6/hosts/-/raw/master/next-hosts"
GITEE = "https://gitee.com/godfather1103/github-hosts/raw/master/hosts"
BUILTINS = {
    "ineo6": ("GitHub · ineo6", "github", GITLAB, [RAW + "ineo6/hosts/master/hosts"]),
    "gitee": ("GitHub · Gitee", "github", GITEE, []),
    "tmdb-cdn": ("TMDB · CDN", "tmdb", CDN, [TMDB]),
    "tmdb": ("TMDB · CheckTMDB", "tmdb", TMDB, [CDN]),
    "hosts-check": ("TMDB · hosts_check", "tmdb", CHECK, [CHECK_CDN]),
    "kekylin": ("GitHub + TMDB · kekylin", "both", BOTH, [BOTH_CDN]),
    "github520": ("GitHub · GitHub520", "github", HELLO, [GH520, GH520_CDN]),
}
LEGACY = {
    GITLAB: "ineo6",
    GITEE: "gitee",
    "https://gitee.com/nirvanaalex/hosts/raw/master/hosts": "tmdb-cdn",
    "https://ghfast.top/" + TMDB: "tmdb",
    "https://ghfast.top/" + CHECK: "hosts-check",
    "https://ghfast.top/" + BOTH: "kekylin",
    "https://ghfast.top/" + GH520: "github520",
}
DEFAULT_SCHEDULES = {
    "cloudflare": {
        "enable": True,
        "cron": "0 0 * * *",
        "ipv4": True,
        "ipv6": False,
        "additional_args": "",
        "download": False,
    },
    "subscriptions": {"enable": True, "cron": "15 */6 * * *", "cache_days": 3},
    "auto_import": {"enable": False, "cron": "30 3 * * *"},
}
PUBLIC_KEYS = {
    "trackers": {"name", "domain", "enable", "ip", "ipv6"},
    "custom_hosts": set(Record.model_fields),
    "hosts_sources": {"id", *Source.model_fields},
    "torrent_clients": {"id", *Client.model_fields} - {"password", "api_key"},
}


def builtin(key):
    name, profile, url, mirrors = BUILTINS[key]
    return dict(
        id=key, name=name, profile=profile, url=url, mirrors=mirrors.copy(), domains=[], enable=True
    )


def new_id():
    return secrets.token_hex(8)


def items_with_ids(rows):
    used = set()
    for row in rows:
        key = str(row.get("id") or "")
        if not ITEM_ID.fullmatch(key) or key in used:
            key = new_id()
        row["id"] = key
        used.add(key)
        yield row


def migrate_sources(rows):
    result = []
    for raw in rows:
        row = raw.copy()
        key = LEGACY.get(row.get("url"))
        if key:
            target = builtin(key)
            # User labels and switches survive replacement of a stock transport.
            row = {**row, **target, "enable": raw.get("enable", True)}
            if raw.get("name") and not (key == "tmdb-cdn" and raw["name"] == "TMDB（Gitee源）"):
                row["name"] = raw["name"]
        else:
            row = {"enable": True, "profile": "custom", "domains": [], "mirrors": [], **row}
            row.setdefault("name", "自定义订阅")
        result.append(row)
    return list(items_with_ids(result))


def migrate_clients(raw):
    if isinstance(raw, dict):
        raw = [dict({"type": key, "id": key + "_migrated"}, **value) for key, value in raw.items()]
    clients = []
    for old in raw:
        typ = old["type"].lower()
        row = {
            "host": "localhost",
            "port": 9091 if typ == "transmission" else 8080,
            "enable": False,
            "use_https": False,
            "name": typ,
            "path": "/transmission/rpc",
            **old,
            "type": typ,
        }
        for key in ("username", "password", "api_key"):
            row[key] = "" if row.get(key) is None else str(row[key])
        row["path"] = row["path"] or "/transmission/rpc"
        clients.append(row)
    return list(items_with_ids(clients))


def migrate(old: dict) -> dict:
    data = copy.deepcopy(old)
    if data.get("config_version") == __version__:
        return data
    if data.get("config_version") not in (None, "1.0.0", "1.1.0", "1.2.0") or "schema_version" in data:
        raise ValueError("未识别的配置版本，请使用原版 1.x 配置")
    for key, fallback in DEFAULT_SCHEDULES.items():
        data[key] = {**fallback, **data.get(key, {})}
    if old and "subscriptions" not in old:
        # Do not silently schedule external requests on a formerly manual-only installation.
        data["subscriptions"].update({k: data["cloudflare"][k] for k in ("cron", "enable")})
    if "hosts_sources" in old:
        data["hosts_sources"] = migrate_sources(old["hosts_sources"])
    else:
        data["hosts_sources"] = [builtin(key) for key in ("ineo6", "github520", "tmdb", "hosts-check")]
    data["torrent_clients"] = migrate_clients(old.get("torrent_clients", []))
    data["trackers"] = []
    seen = {}
    for item in old.get("trackers", []):
        original = item["domain"].strip()
        domain = tracker_host(original)
        name = item.get("name") or domain
        if name == original or "://" in name:
            name = domain
        item = {**item, "name": name, "domain": domain, "enable": item.get("enable", True)}
        if domain == "tracker.example.com" and name == "示例Tracker":
            item["enable"] = False
        if domain in seen:
            # hosts is hostname-based. Keep an explicit opt-out when ports collapse.
            if not item["enable"]:
                seen[domain]["enable"] = False
            continue
        seen[domain] = item
        data["trackers"].append(item)
    domains = old.get("cloudflare_domains") or []
    if isinstance(domains, str):
        domains = [domains]
    data["cloudflare_domains"] = sorted({hostname(d) for d in domains if d.strip()})
    data.setdefault("custom_hosts", [])
    data.setdefault("excluded_trackers", [])
    data["config_version"] = __version__
    return data


def init_auth(data: dict, upgrading: bool) -> str | None:
    auth = data.setdefault("auth", {})
    auth["username"] = str(auth.get("username") or "admin")
    auth["enable"] = True
    if upgrading or not auth.get("secret_key") or not auth.get("password_hash"):
        auth["secret_key"] = secrets.token_hex(32)
    password = str(auth.pop("password", "") or "")
    if auth.get("password_hash"):
        return None
    auth.pop("initial", None)
    if not password:
        file = os.getenv("PTA_ADMIN_PASSWORD_FILE")
        password = (
            Path(file).read_text(encoding="utf-8").strip() if file else os.getenv("PTA_ADMIN_PASSWORD")
        )
        if password and not 8 <= len(password.encode()) <= 72:
            raise ValueError("初始密码需要 8 到 72 个 UTF-8 字节")
    if not password:
        password = secrets.token_urlsafe(15)
        auth["initial"] = True
    auth["password_hash"] = bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()
    return password if auth.get("initial") else None


def safe_url(url: str) -> str:
    # Old users may have subscription tokens embedded in paths or query strings.
    parsed = urlsplit(url)
    if (
        parsed.query
        or parsed.username is not None
        or parsed.fragment
        or any(
            len(part) >= 24 and any(c.isdigit() for c in part) and any(c.isalpha() for c in part)
            for part in parsed.path.split("/")
        )
    ):
        return f"{parsed.scheme}://{parsed.hostname}/…"
    return url


def public_config(data):
    settings = Settings.model_validate(
        {key: {k: data[key][k] for k in default} for key, default in DEFAULT_SCHEDULES.items()}
    ).model_dump()
    obj = {
        **settings,
        "version": __version__,
        "cloudflare_domains": data["cloudflare_domains"],
        "source_presets": [
            builtin(key)
            for key in BUILTINS
            if key != "tmdb-cdn"
            and not any(row["url"] == BUILTINS[key][2] for row in data["hosts_sources"])
        ],
        "auth": {"username": data["auth"]["username"], "initial": bool(data["auth"].get("initial"))},
    }
    for section, keys in PUBLIC_KEYS.items():
        items = []
        for raw in data[section]:
            row = {k: raw[k] for k in keys if k in raw}
            if section == "torrent_clients":
                row.update(has_password=bool(raw.get("password")), has_api_key=bool(raw.get("api_key")))
            elif section == "hosts_sources":
                row["url"] = safe_url(raw["url"])
                row["mirrors"] = [safe_url(u) for u in raw.get("mirrors", [])]
            items.append(row)
        obj[section] = items
    return obj


class ConfigStore:
    """Serialize read/modify/write operations and refuse stale external overwrites."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.path = folder / "config.yaml"
        self.backups = folder / "backups"
        self.lock = threading.RLock()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.raw = self.path.read_bytes() if self.path.exists() else None
        try:
            old = yaml.safe_load(self.raw) if self.raw is not None else {}
            if not isinstance(old, dict) or (not old and self.raw is not None):
                raise ValueError("配置为空")
            self.upgraded = bool(old) and old.get("config_version") != __version__
            if self.upgraded:
                snapshot(self.backups, "before-1.3.0", self.raw)
            data = migrate(old)
            generated = init_auth(data, self.upgraded)
            public_config(data)
        except (yaml.YAMLError, ValueError, KeyError, TypeError, AttributeError):
            raise ValueError(
                "配置文件格式或版本无法识别，原配置未覆盖。请检查 config.yaml 及备份。"
            ) from None
        if generated:
            atomic_write(folder / "initial-password.txt", (generated + "\n").encode())
            LOG.info("管理员初始密码保存在配置目录的 initial-password.txt，登录后请修改。")
        if old != data:
            self._save(data)
        self.data = data

    def _save(self, data):
        raw = yaml.safe_dump(data, sort_keys=False, allow_unicode=True).encode()
        if self.path.exists() and self.path.read_bytes() != self.raw:
            raise ValueError("配置文件已被外部修改，请重启后操作")
        if self.raw is not None and not self.path.exists():
            raise ValueError("配置文件已移动，请重启后操作")
        atomic_write(self.path, raw)
        self.raw = raw

    def read(self) -> dict:
        with self.lock:
            return copy.deepcopy(self.data)

    def update(self, change):
        with self.lock:
            fresh = copy.deepcopy(self.data)
            result = change(fresh)
            if self.data != fresh:
                public_config(fresh)
                self._save(fresh)
                self.data = fresh
            return result
