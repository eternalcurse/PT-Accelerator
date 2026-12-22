"""Authenticated API. Accept narrow edits, never a round trip of the entire private YAML."""

import copy
from collections import deque

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from app.auth import require_login
from app.config import new_id, public_config, safe_url
from app.models import (
    Client,
    Domains,
    Record,
    Recovery,
    Settings,
    Source,
    Tracker,
    hostname,
    tracker_host,
)
from app.services.cloudflare_speed_test import arguments
from app.services.scheduler import NAMES
from app.services.torrent_clients import DownloaderError, query

router = APIRouter(dependencies=[Depends(require_login)])


def find(items, key, value):
    for row in items:
        if row[key] == value:
            return row
    raise HTTPException(404, "找不到该条目，请刷新后重试")


def changed(request, change, kind="apply", message="已保存"):
    request.app.state.store.update(change)
    request.app.state.scheduler.submit(kind)
    return {"message": message, "queued": kind}


@router.get("/config")
def config(request: Request):
    return public_config(request.app.state.store.read())


@router.get("/status")
def status(request: Request):
    engine = request.app.state.engine
    with engine.store.lock:
        cfg = engine.store.read()
        state = copy.deepcopy(engine.state)
    hosts = engine.hosts
    _, sources = engine.sources.collect(cfg)
    try:
        args = arguments(cfg["cloudflare"])
    except ValueError:
        args = []
    return {
        "scheduler": request.app.state.scheduler.status(),
        "sources": sources,
        "speed": state["speed"],
        "checks": state["checks"],
        "current": {} if hosts.paused else state.get("current", {}),
        "applied": state.get("applied"),
        "hosts": {
            "backups": hosts.available(),
            "paused": hosts.paused,
            "preview": hosts.preview,
            "exists": hosts.path.is_file(),
        },
        "cfst": {"available": bool(engine.speed.binary), "args": args},
    }


@router.get("/task-status")
def task_status(request: Request):
    tasks = request.app.state.scheduler.status()
    if tasks["active"]:
        return {**tasks["active"], "status": "running"}
    if tasks["pending"]:
        return {"status": "queued", "message": "任务排队中"}
    return max(
        tasks["history"].values(),
        key=lambda value: value["finished"],
        default={"status": "idle", "message": "暂无任务记录"},
    )


@router.post("/run/{kind}")
def run(kind: str, request: Request):
    if kind not in NAMES:
        raise HTTPException(404, "找不到任务")
    return {"status": request.app.state.scheduler.submit(kind), "message": "已提交" + NAMES[kind]}


@router.post("/run-cfst-script")
@router.post("/run-cloudflare-test")
def run_combined(request: Request):
    return run("all", request)


@router.post("/update-hosts")
def update_hosts(request: Request):
    return run("sources", request)


@router.get("/current-hosts")
def current_hosts(request: Request):
    data = request.app.state.engine.hosts.read().decode("utf-8-sig", "replace")
    return {"hosts": data}


@router.post("/hosts/recover")
def recover(request: Request, data: Recovery):
    backup = data.backup
    changed_file = request.app.state.scheduler.recover(backup)
    return {
        "changed": changed_file,
        "message": "已恢复管理区并暂停写入" if backup else "已移除管理区并暂停写入",
    }


@router.get("/logs")
def logs(request: Request, lines: int = 200):
    with request.app.state.log_file.open(encoding="utf8", errors="replace") as stream:
        return {"logs": "".join(deque(stream, maxlen=max(1, min(1000, lines))))}


@router.post("/settings")
def settings(data: Settings, request: Request):
    try:
        arguments(data.cloudflare.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

    def merge(cfg):
        for section, values in data.model_dump().items():
            cfg[section].update(values)

    request.app.state.store.update(merge)
    request.app.state.scheduler.configure()
    request.app.state.scheduler.submit("apply")
    return {"message": "定时任务和测速设置已保存"}


@router.put("/custom-hosts")
def set_custom(rows: list[Record], request: Request):
    seen = set()
    for row in rows:
        key = (row.domain, ":" in row.ip)
        if key in seen:
            raise HTTPException(409, "同一域名在每个地址族最多保留一条固定记录")
        seen.add(key)
    return changed(request, lambda c: c.update(custom_hosts=[item.model_dump() for item in rows]))


@router.put("/cloudflare-domains")
def whitelist(data: Domains, request: Request):
    names = sorted({hostname(name) for name in data.domains if name.strip()})
    return changed(request, lambda c: c.update(cloudflare_domains=names), "update")


def add_names(cfg, rows):
    existing = {item["domain"] for item in cfg["trackers"]}
    added = 0
    for row in rows:
        name = row.domain
        if name in existing:
            continue
        cfg["trackers"].append(dict(domain=name, name=row.name.strip() or name, enable=row.enable))
        if row.force_cloudflare and name not in cfg["cloudflare_domains"]:
            cfg["cloudflare_domains"].append(name)
        existing.add(name)
        added += 1
    cfg["excluded_trackers"] = [d for d in cfg["excluded_trackers"] if d not in existing]
    if not added:
        raise HTTPException(409, "没有可添加的新域名")
    return added


@router.post("/trackers")
def add_tracker(data: Tracker, request: Request):
    return changed(request, lambda c: add_names(c, [data]))


@router.post("/batch-add-domains")
def batch(data: Domains, request: Request):
    items = [Tracker(domain=name.strip()) for name in data.domains if name.strip()]
    count = request.app.state.store.update(lambda c: add_names(c, items))
    request.app.state.scheduler.submit("apply")
    return {"message": f"已添加 {count} 个 Tracker"}


@router.patch("/trackers/{domain}")
def toggle_tracker(domain: str, request: Request, enable: bool = Body(embed=True)):
    def change(cfg):
        row = find(cfg["trackers"], "domain", tracker_host(domain))
        row["enable"] = enable

    return changed(request, change)


@router.delete("/trackers/{domain}")
def delete_tracker(domain: str, request: Request):
    def change(cfg):
        item = find(cfg["trackers"], "domain", tracker_host(domain))
        cfg["trackers"].remove(item)
        if item["domain"] not in cfg["excluded_trackers"]:
            cfg["excluded_trackers"].append(item["domain"])

    return changed(request, change)


@router.post("/clear-all-trackers")
def clear_trackers(request: Request, confirm: bool = Body(embed=True)):
    if not confirm:
        raise HTTPException(400, "请确认清空 Tracker")

    def clear(cfg):
        cfg["excluded_trackers"] = sorted(
            set(cfg["excluded_trackers"]) | {r["domain"] for r in cfg["trackers"]}
        )
        cfg["trackers"] = []

    return changed(request, clear)


@router.post("/import-trackers-from-clients")
def import_trackers(request: Request):
    return run("import", request)


def source_update(old, patch):
    values = {k: v for k, v in old.items() if k in Source.model_fields}
    values.update(patch)
    if old:
        if values["url"] == safe_url(old["url"]):
            values["url"] = old["url"]
        if values.get("mirrors") == [safe_url(u) for u in old.get("mirrors", [])]:
            values["mirrors"] = old.get("mirrors", [])
    result = Source.model_validate(values).model_dump()
    if "…" in result["url"] or any("…" in u for u in result["mirrors"]):
        raise HTTPException(422, "编辑带有隐藏参数的地址时，请重新填写完整地址")
    return result


def save_source(request, patch, key=None):
    def change(cfg):
        items = cfg["hosts_sources"]
        old = find(items, "id", key) if key else {}
        values = source_update(old, patch)
        if any(item["url"] == values["url"] and item is not old for item in items):
            raise HTTPException(409, "该订阅地址已存在")
        if key:
            old.update(values)
        else:
            items.append({"id": new_id(), **values})
        return values["enable"]

    enabled = request.app.state.store.update(change)
    request.app.state.scheduler.submit("sources" if enabled else "apply")
    return {"message": "订阅已保存，正在更新管理区"}


@router.post("/hosts-sources")
def add_source(data: Source, request: Request):
    return save_source(request, data.model_dump())


@router.patch("/hosts-sources/{key}")
def edit_source(key: str, data: dict, request: Request):
    return save_source(request, data, key)


@router.post("/hosts-sources/{key}/test")
def test_source(key: str, request: Request):
    engine = request.app.state.engine
    cfg = engine.store.read()
    source = find(cfg["hosts_sources"], "id", key)
    return engine.sources.test(source, cfg)


@router.delete("/hosts-sources/{key}")
def remove_source(key: str, request: Request):
    def change(cfg):
        sources = cfg["hosts_sources"]
        sources.remove(find(sources, "id", key))

    return changed(request, change)


def client_update(old, patch):
    public = {k: v for k, v in old.items() if k in Client.model_fields}
    values = Client.model_validate({**public, **patch}).model_dump()
    target_changed = old and any(
        str(values[k]) != str(old.get(k)) for k in ("host", "port", "type", "use_https", "path")
    )
    for field in ("password", "api_key"):
        if patch.get(field) is None:
            if old.get(field) and target_changed:
                raise HTTPException(422, "连接地址变更后，请重新输入凭据或明确清除")
            values[field] = old.get(field, "")
    if values["type"] == "transmission":
        values["api_key"] = ""
    return values


@router.get("/torrent-clients")
def get_clients(request: Request):
    return {"clients": config(request)["torrent_clients"], "success": True}


@router.post("/torrent-clients")
def add_client(data: Client, request: Request):
    values = client_update({}, data.model_dump())
    request.app.state.store.update(lambda c: c["torrent_clients"].append({"id": new_id(), **values}))
    return {"message": "下载器已添加"}


@router.patch("/torrent-clients/{key}")
def edit_client(key: str, data: dict, request: Request):
    def change(cfg):
        old = find(cfg["torrent_clients"], "id", key)
        old.update(client_update(old, data))

    request.app.state.store.update(change)
    return {"message": "下载器已保存"}


@router.delete("/torrent-clients/{key}")
def remove_client(key: str, request: Request):
    def change(cfg):
        rows = cfg["torrent_clients"]
        rows.remove(find(rows, "id", key))

    request.app.state.store.update(change)
    return {"message": "下载器已删除"}


@router.post("/test-client-connection")
def test_client_connection(data: dict, request: Request):
    key = data.pop("id", None)
    old = find(request.app.state.store.read()["torrent_clients"], "id", key) if key else {}
    candidate = client_update(old, data)
    try:
        version, _ = query(candidate)
        return {"success": True, "message": "已连接 · " + version}
    except DownloaderError as exc:
        return {"success": False, "message": str(exc)}
