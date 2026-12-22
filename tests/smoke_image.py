"""Exercise the actual Linux startup and a disposable single-file hosts bind on Docker."""

import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).parent
INITIAL = b"127.0.0.1 localhost\n# PT-Accelerator disposable fixture\n192.0.2.1 nas.example\n"
CHECK = r"""
import os, time, sys, platform
from pathlib import Path
import requests
from app import __version__
phase=sys.argv[1]
session=requests.Session()
session.trust_env=False
session.headers["X-PTA-Request"]="1"
root="http://127.0.0.1:"+os.environ["APP_PORT"]
for _ in range(180):
    try:
        health=session.get(root+"/healthz",timeout=2)
        if health.ok:break
    except requests.RequestException: pass
    time.sleep(.5)
else: raise RuntimeError("startup timeout")
assert health.json()=={"ok":True,"version":__version__}
assert not list(Path("/app/app").rglob("*.pyc")), "Local bytecode must not ship"
assert not Path("/app/.env").exists() and not Path("/app/tests").exists()
assert session.get(root+"/api/config",timeout=10).status_code==401
for name in ("js/main.js", "js/dashboard.js", "js/theme.js", "style.css", "mark.svg", "mark-dark.svg", "stack.svg"):
    asset=session.get(root+"/static/"+name,timeout=10)
    assert asset.ok and asset.content and "text/html" not in asset.headers["Content-Type"], name
def call(method,path,data=None):
    response=session.request(method,root+"/api/"+path,json=data,timeout=12)
    assert response.status_code==200,(path,response.status_code)
    return response.json()
def wait():
    for _ in range(180):
        status=call("GET","status")
        if not status["scheduler"]["active"] and not status["scheduler"]["pending"]:
            return status
        time.sleep(.5)
    raise RuntimeError("task timeout")
folder=Path("/app/config")
hosts=Path("/etc/hosts")
password=(folder/"initial-password.txt").read_text().strip()
call("POST","login",dict(username="admin",password=password))
assert call("GET","config")["version"]==__version__
status=wait()
assert status["scheduler"]["running"] and status["cfst"]["available"]
assert not status["hosts"]["preview"]
assert "hosts-original.bak" in status["hosts"]["backups"]
if phase=="upgrade":
    # Verify the packaged binary and its real CSV format on our own loopback port.
    import subprocess
    from app.services.cloudflare_speed_test import parse_result
    csv=Path("/tmp/loopback.csv")
    subprocess.run(["cfst","-ip","127.0.0.1","-tp",os.environ["APP_PORT"],"-n","1",
        "-t","1","-p","0","-dd","-o",str(csv)],timeout=25,check=True,stdout=subprocess.DEVNULL)
    text=csv.read_text(encoding="utf-8-sig")
    assert "127.0.0.1," in text
    # The service rejects loopback IPs. Use a CDN fixture address only for the parser.
    csv.write_text(text.replace("127.0.0.1,","104.16.1.2,"),encoding="utf-8")
    assert parse_result(csv,4,["-dd"])["ip"]=="104.16.1.2"
    assert not status["hosts"]["paused"]
    call("PUT","custom-hosts",[{"domain":"test.example.org","ip":"192.0.2.12"},
                              {"domain":"nas.example","ip":"192.0.2.13"}])
    status=wait()
    assert status["applied"]["count"]==1 and status["applied"]["skipped"]==1,status["applied"]
    assert b"192.0.2.12\ttest.example.org" in hosts.read_bytes()
    assert b"192.0.2.13" not in hosts.read_bytes()
    # CFST runs with one /32 and an isolated network. Failure must not undo fixed entries.
    call("POST","run/speed")
    task=wait()["scheduler"]["history"]["speed"]
    assert task["status"]=="failed" and "未找到符合条件的 IP" in task["message"],task["message"]
    assert b"test.example.org" in hosts.read_bytes()
    call("POST","hosts/recover",{"backup":"hosts-original.bak"})
    assert wait()["hosts"]["paused"]
else:
    assert status["hosts"]["paused"] and b"test.example.org" not in hosts.read_bytes()
    call("POST","run/resume")
    status=wait()
    assert not status["hosts"]["paused"] and b"test.example.org" in hosts.read_bytes()
    call("POST","hosts/recover",{"backup":None})
    assert b"test.example.org" not in hosts.read_bytes()
assert password not in call("GET","logs")["logs"]
print(__version__,platform.machine(),phase,"OK")
"""


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, **kwargs)


def exercise(root, platform, image):
    folder = root / "config"
    (folder / "cfst").mkdir(parents=True)
    (folder / "cfst" / "ip.txt").write_text("104.16.1.2/32\n", encoding="ascii")
    hosts = root / "hosts"
    hosts.write_bytes(INITIAL)
    raw = yaml.safe_load((HERE / "fixtures" / "1.2.yaml").read_bytes())
    raw["cloudflare"].update(enable=False, additional_args="-n 1 -t 1 -p 0")
    for source in raw["hosts_sources"]:
        source["enable"] = False
    old = yaml.safe_dump(raw, allow_unicode=True).encode()
    (folder / "config.yaml").write_bytes(old)
    # Linux CI runners must retain access to private 0600 snapshots on the bind mount.
    user = ["--user", f"{os.getuid()}:{os.getgid()}"] if os.name == "posix" else []
    for phase in ["upgrade", "restart"]:
        ref = docker(
            "run",
            "--pull",
            "never",
            "--rm",
            "-d",
            "--platform",
            platform,
            "--network",
            "none",
            *user,
            "--mount",
            f"type=bind,source={hosts},target=/etc/hosts",
            "--mount",
            f"type=bind,source={folder},target=/app/config",
            "-e",
            "APP_PORT=23469",
            "-e",
            "PTA_LOG_DIR=/tmp/pta-smoke-logs",
            image,
            stdout=subprocess.PIPE,
            text=True,
        ).stdout.strip()
        assert re.fullmatch(r"[a-f0-9]{64}", ref)
        try:
            docker("exec", "-i", ref, "python", "-", phase, input=CHECK.encode("utf-8"), timeout=300)
        except Exception:
            subprocess.run(["docker", "logs", "--tail", "25", ref], check=False)
            raise
        finally:
            subprocess.run(
                ["docker", "stop", "--time", "8", ref], stdout=subprocess.DEVNULL, check=False
            )
        assert hosts.read_bytes() == INITIAL
        assert [p.read_bytes() for p in (folder / "backups").glob("before-*.bak")] == [old]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("--platform", choices=["linux/amd64", "linux/arm64"], default="linux/amd64")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pt-smoke-") as temp:
        exercise(Path(temp).resolve(), args.platform, args.image)
