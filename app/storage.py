"""Private atomic state on the config volume. The hosts bind mount is handled separately."""

import json
import os
import tempfile
import time
from pathlib import Path


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        if os.name == "posix":
            try:
                directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            except OSError:
                # Some network volumes do not support directory fsync.
                pass
    finally:
        Path(tmp).unlink(missing_ok=True)


def write_json(path: Path, payload: dict) -> None:
    atomic_write(path, json.dumps(payload, ensure_ascii=False, sort_keys=True).encode())


def read_json(path: Path) -> dict:
    try:
        obj = json.loads(path.read_bytes())
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def snapshot(folder: Path, prefix: str, data: bytes, keep: int = 5) -> Path:
    path = folder / f"{prefix}-{time.time_ns()}.bak"
    atomic_write(path, data)
    for old in sorted(folder.glob(f"{prefix}-*.bak"), reverse=True)[keep:]:
        old.unlink(missing_ok=True)
    return path
