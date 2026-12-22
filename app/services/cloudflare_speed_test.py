"""CFST is a read-only producer of candidates. Only HostsFile writes the system file."""

import csv
import ipaddress
import math
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import dns.exception
import dns.resolver

from app.models import within

# https://www.cloudflare.com/ips/ — allow local DNS answers only from published CDN ranges.
NETWORKS = tuple(
    map(
        ipaddress.ip_network,
        """
173.245.48.0/20 103.21.244.0/22 103.22.200.0/22 103.31.4.0/22 141.101.64.0/18
108.162.192.0/18 190.93.240.0/20 188.114.96.0/20 197.234.240.0/22 198.41.128.0/17
162.158.0.0/15 104.16.0.0/13 104.24.0.0/14 172.64.0.0/13 131.0.72.0/22 2400:cb00::/32 2606:4700::/32
2803:f800::/32 2405:b500::/32 2405:8100::/32 2a06:98c0::/29 2c0f:f248::/32
""".split(),
    )
)
FILES = {4: "ip.txt", 6: "ipv6.txt"}
DEFAULT_DATA = Path(__file__).resolve().parents[2] / "CloudflareST_linux_amd64"
NUMERIC = {
    "-n": (1, 500),
    "-t": (1, 20),
    "-dn": (1, 50),
    "-dt": (1, 60),
    "-tp": (1, 65535),
    "-tl": (1, 9999),
    "-tll": (0, 9999),
    "-tlr": (0, 1),
    "-sl": (0, 10000),
    "-p": (0, 100),
    "-httping-code": (0, 599),
}
FLAGS = {"-httping", "-dd"}


def is_cf_ip(value, family=None):
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return (family is None or ip.version == family) and any(ip in net for net in NETWORKS)


def arguments(config: dict) -> list[str]:
    """Keep paths, target networks and executable selection out of Web-supplied arguments."""
    parts = iter(shlex.split(config.get("additional_args") or ""))
    args = {}
    for entry in parts:
        key, sep, value = entry.partition("=")
        if key in args:
            raise ValueError("测速参数重复")
        if key in FLAGS and not sep:
            args[key] = None
            continue
        if not sep:
            value = next(parts, "")
        if key in NUMERIC and re.fullmatch(r"\d+(?:\.\d+)?", value):
            num = float(value)
            if not NUMERIC[key][0] <= num <= NUMERIC[key][1]:
                raise ValueError(f"{key} 的数值超出范围")
            if key not in ("-sl", "-tlr"):
                if not num.is_integer():
                    raise ValueError(f"{key} 需要整数")
                value = str(int(num))
            args[key] = value
        elif key == "-cfcolo" and re.fullmatch(r"[A-Za-z]{3}(,[A-Za-z]{3}){0,24}", value):
            args[key] = value.upper()
        else:
            raise ValueError("测速参数不受支持或缺少值，请检查参数说明")
    if int(args.get("-tll", 0)) > int(args.get("-tl", 9999)):
        raise ValueError("最低延迟不能高于延迟上限")
    args.setdefault("-n", "60")
    args.setdefault("-p", "0")
    if not config.get("download") and not any(key in args for key in ("-sl", "-dn", "-dt")):
        args["-dd"] = None
    return [part for pair in args.items() for part in pair if part is not None]


def detect(name: str) -> str:
    """Ask the NAS resolver directly instead of consulting our own /etc/hosts."""
    answered = False
    uncertain = False
    for record in ("A", "AAAA"):
        try:
            answers = dns.resolver.resolve(name + ".", record, lifetime=2.5, search=False)
            if any(is_cf_ip(answer.address) for answer in answers):
                return "cloudflare"
            answered = True
        except dns.resolver.NoAnswer:
            continue
        except (dns.exception.DNSException, OSError):
            uncertain = True
    return "other" if answered and not uncertain else "unknown"


def classify(domains, allowlist, lookup=detect):
    names = sorted(set(domains))

    def check(name):
        if any(within(name, rule) for rule in allowlist):
            return "manual"
        return lookup(name)

    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="tracker-dns") as pool:
        return dict(zip(names, pool.map(check, names), strict=True))


def parse_result(path, family, args):
    min_speed = float(args[args.index("-sl") + 1]) if "-sl" in args and "-dd" not in args else 0
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.reader(handle):
                if len(row) < 6 or not is_cf_ip(row[0], family):
                    continue
                try:
                    received = int(row[2])
                    loss, delay, speed = map(float, row[3:6])
                except ValueError:
                    continue
                if (
                    received > 0
                    and 0 <= loss < 1
                    and 0 <= delay < 60000
                    and math.isfinite(speed)
                    and speed >= min_speed
                ):
                    return {"ip": row[0], "ms": delay, "mbps": speed, "time": time.time()}
    raise ValueError(f"IPv{family} 未找到符合条件的 IP")


class CloudflareSpeedTestService:
    def __init__(self, folder: Path):
        self.folder = folder
        self.binary = os.getenv("CFST_BIN") or shutil.which("cfst") or shutil.which("CloudflareST")

    def input_file(self, family):
        path = self.folder / "cfst" / FILES[family]
        if not path.exists():
            path = DEFAULT_DATA / FILES[family]
        return path.resolve()

    def run(self, family: int, config: dict) -> dict:
        if not self.binary:
            raise ValueError("未安装 CFST，仍可独立更新订阅")
        args = arguments(config)
        source = self.input_file(family)
        if not source.is_file():
            raise ValueError(f"找不到 IPv{family} 数据文件")
        # Prevent raw command options or unrelated IP ranges from becoming probe targets.
        ranges = []
        for line in source.read_text(encoding="utf-8-sig").splitlines():
            item = line.partition("#")[0].strip()
            if item:
                net = ipaddress.ip_network(item, strict=False)
                if family == 4 and str(net) == "104.16.0.0/12":
                    # The 1.2 data file can still be bind-mounted by existing installations.
                    ranges.extend(["104.16.0.0/13", "104.24.0.0/14"])
                    continue
                if net.version != family or not any(
                    net.subnet_of(block) for block in NETWORKS if block.version == family
                ):
                    raise ValueError(f"IPv{family} 测速文件包含非 Cloudflare 网段")
                ranges.append(str(net))
        if not ranges:
            raise ValueError(f"IPv{family} 测速文件为空")
        with tempfile.TemporaryDirectory(prefix="pta-cfst-") as tmp:
            input_file = Path(tmp) / FILES[family]
            input_file.write_text("\n".join(ranges) + "\n", encoding="ascii")
            out = Path(tmp) / "result.csv"
            cmd = [str(Path(self.binary).resolve()), *args, "-f", str(input_file), "-o", str(out)]
            try:
                result = subprocess.run(
                    cmd,
                    cwd=tmp,
                    timeout=600,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ValueError("测速超过 10 分钟，已停止") from exc
            if result.returncode != 0:
                raise ValueError(f"CFST 退出码 {result.returncode}")
            return parse_result(out, family, args)
