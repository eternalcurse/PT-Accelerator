"""Read-only downloader clients. Only normalized hostnames may leave this module."""

import re
import time
from contextlib import suppress

import requests

from app.models import Client, tracker_host


class DownloaderError(ValueError):
    pass


def domains(urls):
    result = set()
    for url in urls:
        if isinstance(url, str) and url.lower().startswith(("https://", "http://")):
            with suppress(ValueError):
                result.add(tracker_host(url))
    return result


class Downloader:
    def __init__(self, config, session):
        self.config = config
        host = config.host
        host = f"[{host}]" if ":" in host else host
        self.origin = f"{'https' if config.use_https else 'http'}://{host}:{config.port}"
        self.session = session
        self.session.trust_env = False  # LAN credentials must not be forwarded to a proxy.
        self.end = time.monotonic() + 180

    def request(self, method, path, **kwargs):
        if time.monotonic() > self.end:
            raise DownloaderError("下载器响应超时")
        response = self.session.request(
            method, self.origin + path, timeout=(4, 20), allow_redirects=False, **kwargs
        )
        if response.status_code in (401, 403):
            raise DownloaderError("下载器拒绝访问，请检查身份验证和 WebUI 设置")
        if 300 <= response.status_code < 400:
            raise DownloaderError("下载器返回跳转，请直接填写 WebUI 终点地址")
        return response

    @staticmethod
    def data(response):
        if response.status_code != 200:
            raise DownloaderError(f"下载器返回 HTTP {response.status_code}")
        return response.json()


class QBittorrent(Downloader):
    def connect(self):
        self.session.headers.update({"Referer": self.origin + "/", "Origin": self.origin})
        self.by_login = False
        if self.config.api_key:
            self.session.headers["Authorization"] = "Bearer " + self.config.api_key
        elif self.config.username or self.config.password:
            r = self.request(
                "POST",
                "/api/v2/auth/login",
                data={"username": self.config.username, "password": self.config.password or ""},
            )
            # 5.2+ uses 204 and a port-qualified cookie. Let the session handle its name.
            if r.status_code != 204 and not (
                r.status_code == 200 and r.text.strip().lower() in ("ok.", "ok")
            ):
                raise DownloaderError("qBittorrent 登录失败，请检查用户名和密码")
            self.by_login = True
        resp = self.request("GET", "/api/v2/app/version")
        if resp.status_code != 200 or not re.fullmatch(r"v?\d+\.\d+[\w.+~-]*", resp.text.strip()):
            raise DownloaderError("无法读取 qBittorrent 版本，请检查 WebUI 地址")
        return resp.text.strip()

    def disconnect(self):
        if self.by_login:
            with suppress(requests.RequestException, DownloaderError):
                self.request("POST", "/api/v2/auth/logout")

    def trackers(self):
        # A full sync can expose the complete tracker -> torrents index in one request.
        r = self.request("GET", "/api/v2/sync/maindata", params={"rid": 0})
        if r.status_code == 200:
            state = self.data(r)
            if isinstance(state.get("trackers"), dict) and state.get("full_update", True):
                return domains(state["trackers"])
        items = self.data(self.request("GET", "/api/v2/torrents/info"))
        found = set()
        for item in items:
            if not item.get("hash"):
                continue
            result = self.request("GET", "/api/v2/torrents/trackers", params={"hash": item["hash"]})
            if result.status_code == 404:
                continue  # torrent was removed during import
            found.update(domains(entry.get("url") for entry in self.data(result)))
        return found


class Transmission(Downloader):
    def rpc(self, name, args):
        payload = (
            {"jsonrpc": "2.0", "id": 1, "method": name, "params": args}
            if self.modern
            else {"method": name.replace("_", "-"), "arguments": args}
        )
        for _ in range(2):
            response = self.request("POST", self.config.path, json=payload)
            if response.status_code == 409 and "X-Transmission-Session-Id" in response.headers:
                self.session.headers["X-Transmission-Session-Id"] = response.headers[
                    "X-Transmission-Session-Id"
                ]
                continue
            return self.data(response)
        raise DownloaderError("Transmission 会话初始化失败")

    def connect(self):
        if self.config.username or self.config.password:
            self.session.auth = (self.config.username, self.config.password or "")
        self.modern = True
        result = self.rpc("session_get", {})
        if result.get("jsonrpc") != "2.0":
            self.modern = False
            result = self.rpc("session_get", {})
        version = self.unwrap(result).get("version")
        if not version:
            raise DownloaderError("无法读取 Transmission 版本")
        return str(version)[:60]

    def unwrap(self, result):
        if self.modern and isinstance(result.get("result"), dict):
            return result["result"]
        if not self.modern and result.get("result") == "success":
            return result.get("arguments", {})
        raise DownloaderError("Transmission RPC 调用失败，请检查 RPC 版本和路径")

    def trackers(self):
        items = self.unwrap(self.rpc("torrent_get", {"fields": ["trackers"]}))
        return domains(t.get("announce") for item in items["torrents"] for t in item.get("trackers", []))

    def disconnect(self):
        pass


def query(raw: dict, *, collect=False, session_factory=requests.Session):
    try:
        cfg = Client.model_validate({k: raw[k] for k in Client.model_fields if k in raw})
        with session_factory() as session:
            cls = QBittorrent if cfg.type == "qbittorrent" else Transmission
            client = cls(cfg, session)
            version = client.connect()
            try:
                return version, client.trackers() if collect else set()
            finally:
                client.disconnect()
    except DownloaderError:
        raise
    except requests.exceptions.SSLError:
        raise DownloaderError("HTTPS 证书校验失败，请检查证书与域名") from None
    except requests.RequestException:
        raise DownloaderError("无法连接下载器，请检查主机、端口和协议") from None
    except (KeyError, ValueError, TypeError, AttributeError, UnicodeError):
        raise DownloaderError("下载器配置或响应格式无效") from None
