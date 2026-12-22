"""Single writer. Only bytes between paired PT-Accelerator markers belong to us."""

import os
import threading
from pathlib import Path

from app.models import Record
from app.storage import atomic_write, snapshot

START = b"# == PT-Accelerator START =="
END = b"# == PT-Accelerator END =="
BOM = b"\xef\xbb\xbf"


def split_hosts(raw: bytes) -> tuple[bytes, bytes, bytes]:
    prefix, block, suffix = bytearray(), bytearray(), bytearray()
    if raw.startswith(BOM):
        prefix.extend(BOM)
        raw = raw[len(BOM) :]
    inside = False
    for line in raw.splitlines(keepends=True):
        marker = line.strip()
        if marker == START:
            if inside:
                raise ValueError("Hosts 管理区标记嵌套，未写入")
            inside = True
        if marker == END and not inside:
            raise ValueError("Hosts 管理区结束标记不完整，未写入")
        if inside:
            block.extend(line)
        elif block:
            suffix.extend(line)
        else:
            prefix.extend(line)
        if marker == END:
            inside = False
    if inside:
        raise ValueError("Hosts 管理区缺少结束标记，未写入")
    return bytes(prefix), bytes(block), bytes(suffix)


def external_names(unmanaged: bytes) -> set[str]:
    names = set()
    for raw in unmanaged.removeprefix(BOM).splitlines():
        names.update(
            s.decode("ascii", "ignore").lower().rstrip(".") for s in raw.partition(b"#")[0].split()[1:]
        )
    return names


def render(sections, reserved: set[str]) -> tuple[bytes, int, int]:
    """Manual records > PT > subscriptions. Ownership is per name, not per IP."""
    lines = [START.decode()]
    count = 0
    blocked = set()
    seen = set(reserved)
    for title, entries in sections:
        pairs = set()
        for domain, ip in entries:
            # Last line of defense for hand-edited YAML and persisted runtime data.
            record = Record(domain=domain, ip=ip)
            domain, ip = record.domain, record.ip
            if domain in seen:
                if domain in reserved:
                    blocked.add(domain)
                continue
            pairs.add((domain, ip))
        if not pairs:
            continue
        seen.update(name for name, _ in pairs)
        lines.append(f"# ===== {title}开始 ===== #")
        lines.extend(f"{ip}\t{domain}" for domain, ip in sorted(pairs))
        lines.append(f"# ===== {title}结束 ({len(pairs)} 条记录) ===== #")
        count += len(pairs)
    lines.append(END.decode())
    return ("\n".join(lines).encode() if count else b""), count, len(blocked)


def merge(prefix, suffix, block):
    if not block:
        return prefix + suffix
    newline = b"\r\n" if b"\r\n" in prefix + suffix else b"\n"
    if prefix.removeprefix(BOM) and not prefix.endswith((b"\r", b"\n")):
        prefix += newline
    return (
        prefix + block.rstrip(b"\r\n").replace(b"\r\n", b"\n").replace(b"\n", newline) + newline + suffix
    )


class HostsFile:
    def __init__(self, path: Path, folder: Path, *, preview=False):
        self.path = path
        self.folder = folder
        self.backups = folder / "backups"
        self.paused_flag = folder / "hosts.paused"
        self.preview = preview
        self.lock = threading.RLock()
        if preview and not path.exists():
            atomic_write(path, b"127.0.0.1 localhost\n::1 localhost\n")
        if path.is_file() and not (self.backups / "hosts-original.bak").exists():
            atomic_write(self.backups / "hosts-original.bak", self.read())

    @property
    def paused(self):
        return self.paused_flag.exists()

    def read(self) -> bytes:
        with self.lock:
            return self.path.read_bytes()

    def available(self):
        return [
            p.name
            for p in sorted(self.backups.glob("hosts-*.bak"), reverse=True)
            if p.is_file() and not p.is_symlink()
        ]

    def apply(self, sections, *, resume=False):
        with self.lock:
            if self.paused and not resume:
                return {"paused": True, "changed": False}
            raw = self.read()
            before, _, after = split_hosts(raw)
            block, count, skipped = render(sections, external_names(before + after))
            changed = self._write(raw, merge(before, after, block))
            if resume:
                self.paused_flag.unlink(missing_ok=True)
            return {"changed": changed, "count": count, "skipped": skipped, "paused": False}

    def restore(self, name: str | None):
        """Restore a previous managed section, never roll back edits made by the NAS."""
        with self.lock:
            if name is not None and name not in self.available():
                raise ValueError("找不到该备份")
            raw = self.read()
            prefix, _, suffix = split_hosts(raw)
            block = split_hosts((self.backups / name).read_bytes())[1] if name else b""
            # Mark paused before changing anything so queued jobs cannot undo a recovery.
            atomic_write(self.paused_flag, b"paused\n")
            return self._write(raw, merge(prefix, suffix, block))

    def _write(self, original: bytes, new: bytes) -> bool:
        if original == new:
            return False
        if not (self.backups / "hosts-original.bak").exists():
            atomic_write(self.backups / "hosts-original.bak", original)
        # A single-file Docker bind mount has a stable inode. Renaming a temp file over
        # it fails with EBUSY, and replacing an inode breaks read-only consumer mounts.
        with self.path.open("r+b", buffering=0) as handle:
            if os.name == "posix":
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if handle.read() != original:
                raise ValueError("Hosts 文件刚刚被其他程序修改，请重试")
            snapshot(self.backups, "hosts-auto", original)
            try:
                self._commit(handle, new)
            except OSError:
                self._commit(handle, original)
                raise
        return True

    @staticmethod
    def _commit(handle, data):
        handle.seek(0)
        if handle.write(data) != len(data):
            raise OSError("Hosts 写入不完整")
        handle.truncate(len(data))
        os.fsync(handle.fileno())
        handle.seek(0)
        if handle.read() != data:
            raise OSError("Hosts 写入校验未通过")
