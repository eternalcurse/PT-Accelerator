"""Install reproducible dependencies and a verified, architecture-specific CFST release."""

import hashlib
import io
import os
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

CFST_VERSION = "2.3.5"
SHA256 = {
    "amd64": "c4c8fc76b4e1bf2bdb5ced8b765956d82dda7bc4eb59df5c04053f0f7db98d90",
    "arm64": "0ac992fcf24d4684caed33620deb9b83ce82f32d2418dc1f90be490ce5900300",
}


def install_cfst(root: Path, arch: str):
    name = f"cfst_linux_{arch}.tar.gz"
    local = root / "offline" / name
    if local.exists():
        content = local.read_bytes()
    else:
        url = f"https://github.com/XIU2/CloudflareSpeedTest/releases/download/v{CFST_VERSION}/{name}"
        with urllib.request.urlopen(url, timeout=60) as response:
            content = response.read(16 * 1024 * 1024)
    if hashlib.sha256(content).hexdigest() != SHA256[arch]:
        raise RuntimeError("CFST artifact checksum mismatch")
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as tar:
        binary = tar.extractfile(f"cfst_linux_{arch}/cfst")
        if binary is None:
            raise RuntimeError("CFST binary missing")
        dest = Path("/opt/pta/bin/cfst")
        dest.write_bytes(binary.read())
        dest.chmod(0o755)
        dest.with_name("CloudflareST").symlink_to(dest.name)


def main():
    root = Path(__file__).resolve().parents[1]
    arch = os.environ["TARGETARCH"]
    if arch not in SHA256:
        raise SystemExit("PT-Accelerator supports linux/amd64 and linux/arm64")
    pip = [sys.executable, "-m", "pip", "--python", "/opt/pta"]
    cmd = [
        *pip,
        "install",
        "--disable-pip-version-check",
        "--no-cache-dir",
        "--no-compile",
        "--only-binary=:all:",
        "-r",
        str(root / "requirements.txt"),
    ]
    wheels = root / "offline" / arch
    if wheels.is_dir():
        cmd.extend(["--no-index", "--find-links", str(wheels)])
    subprocess.run(cmd, check=True)
    subprocess.run([*pip, "check"], check=True)
    install_cfst(root, arch)


if __name__ == "__main__":
    main()
