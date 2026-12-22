"""Validation shared by manual edits, migration and downloader imports."""

import ipaddress
import re
from typing import Literal
from urllib.parse import urlsplit

from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
ITEM_ID = re.compile(r"[a-zA-Z0-9_.-]{1,80}\Z")
RESERVED = ("localhost", "localdomain", "local", "internal", "home.arpa", "docker.internal")
REGISTRIES = ("docker.com", "docker.io", "quay.io", "gcr.io", "ghcr.io")


def within(name: str, suffix: str) -> bool:
    return name == suffix or name.endswith("." + suffix)


def hostname(value: str, *, local=False) -> str:
    try:
        name = value.strip().removesuffix(".").encode("idna").decode("ascii").lower()
    except (AttributeError, UnicodeError) as exc:
        raise ValueError("域名格式无效") from exc
    if not name or len(name) > 253 or not all(LABEL.fullmatch(s) for s in name.split(".")):
        raise ValueError("域名格式无效")
    if not local and ("." not in name or any(within(name, s) for s in RESERVED)):
        raise ValueError("请填写完整的站点域名")
    if name.split(".")[-1].isdecimal() or name in {"localhost", "ip6-localhost", "ip6-loopback"}:
        raise ValueError("请填写域名，不要填写 IP 或 localhost")
    return name


def tracker_host(value: str) -> str:
    if not isinstance(value, str) or len(value) > 4096 or any(c.isspace() for c in value):
        raise ValueError("Tracker 地址格式无效")
    parsed = urlsplit(value if "://" in value else "//" + value)
    if parsed.scheme not in ("", "http", "https") or not parsed.hostname or parsed.username is not None:
        raise ValueError("Tracker 仅支持 HTTP 和 HTTPS")
    _ = parsed.port
    return hostname(parsed.hostname)


def source_url(url: str) -> str:
    url = url.strip()
    if not url or len(url) > 2048 or any(c.isspace() or ord(c) < 32 for c in url) or "\\" in url:
        raise ValueError("订阅地址格式无效")
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username is not None:
        raise ValueError("请填写无用户名和密码的 HTTP 或 HTTPS 地址")
    if parsed.fragment or parsed.port == 0:
        raise ValueError("订阅地址包含无效端口或片段")
    return url


def cron_expr(value: str) -> str:
    try:
        CronTrigger.from_crontab(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("需要有效的五段 Cron 表达式") from exc
    return " ".join(value.split())


def public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
        return addr.is_global and not addr.is_multicast and not addr.is_reserved and "%" not in ip
    except ValueError:
        return False


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=4096)


class Source(Input):
    name: str = Field(min_length=1, max_length=100)
    url: str
    mirrors: list[str] = Field(default_factory=list, max_length=5)
    profile: Literal["github", "tmdb", "both", "custom"] = "custom"
    domains: list[str] = Field(default_factory=list, max_length=200)
    enable: bool = True

    @field_validator("url")
    @classmethod
    def url_valid(cls, value):
        return source_url(value)

    @field_validator("mirrors")
    @classmethod
    def valid_mirrors(cls, urls):
        return list(dict.fromkeys(source_url(url) for url in urls))

    @field_validator("domains")
    @classmethod
    def valid_allowlist(cls, value):
        return list(dict.fromkeys(hostname(d) for d in value if d.strip()))


class Client(Input):
    name: str = Field(min_length=1, max_length=100)
    type: Literal["qbittorrent", "transmission"]
    host: str
    port: int = Field(ge=1, le=65535)
    use_https: bool = False
    username: str = ""
    password: str | None = None
    api_key: str | None = None
    path: str = "/transmission/rpc"
    enable: bool = True

    @field_validator("host")
    @classmethod
    def clean_address(cls, value):
        value = value.strip().removeprefix("[").removesuffix("]")
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            if value.lower() == "localhost":
                return "localhost"
            return hostname(value, local=True)

    @field_validator("path")
    @classmethod
    def valid_path(cls, value):
        if not re.fullmatch(r"/[a-zA-Z0-9._/-]*", value) or "//" in value or ".." in value:
            raise ValueError("RPC 路径应以 / 开始")
        return value


class Tracker(Input):
    domain: str
    name: str = Field(default="", max_length=180)
    enable: bool = True
    force_cloudflare: bool = False

    @field_validator("domain")
    @classmethod
    def normalize_domain(cls, value):
        return tracker_host(value.strip())


class Record(Input):
    domain: str
    ip: str
    enable: bool = True

    @field_validator("domain")
    @classmethod
    def clean_domain(cls, value):
        return hostname(value, local=True)

    @field_validator("ip")
    @classmethod
    def clean_ip(cls, value):
        if "%" in value:
            raise ValueError("不支持带接口标识的地址")
        return str(ipaddress.ip_address(value.strip()))


class Schedule(Input):
    enable: bool
    cron: str = Field(max_length=120)

    @field_validator("cron")
    @classmethod
    def valid_cron(cls, value):
        return cron_expr(value)


class Cloudflare(Schedule):
    ipv4: bool = True
    ipv6: bool = False
    download: bool = False
    additional_args: str = Field(default="", max_length=512)

    @model_validator(mode="after")
    def check_choices(self):
        if not self.ipv4 and not self.ipv6:
            raise ValueError("请至少选择一个测速协议")
        return self


class Subscription(Schedule):
    cache_days: int = Field(default=3, ge=1, le=30)


class Settings(Input):
    cloudflare: Cloudflare
    subscriptions: Subscription
    auto_import: Schedule


class Login(Input):
    username: str = Field(max_length=100)
    password: str = Field(max_length=1024)


class ChangePassword(Input):
    username: str = Field(min_length=1, max_length=100)
    current_password: str
    new_password: str = Field(min_length=8, max_length=72)


class Domains(Input):
    domains: list[str] = Field(max_length=2000)


class Recovery(Input):
    # An explicit JSON null removes the managed section. An absent key must not.
    backup: str | None = Field(max_length=100)
