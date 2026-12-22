"""APScheduler only triggers jobs. All data updates share one bounded in-process worker."""

import copy
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.services.engine import Engine
from app.storage import read_json, write_json

LOG = logging.getLogger(__name__)
JOBS = {"subscriptions": "sources", "cloudflare": "speed", "auto_import": "import"}
NAMES = {
    "all": "全部更新",
    "speed": "Cloudflare 优选",
    "sources": "订阅更新",
    "import": "下载器导入",
    "apply": "应用配置",
    "update": "更新 Hosts",
    "resume": "恢复自动写入",
}


class SchedulerService:
    def __init__(self, engine: Engine, timezone="Asia/Shanghai"):
        self.engine = engine
        self.timezone = ZoneInfo(timezone)
        self.scheduler = BackgroundScheduler(
            timezone=self.timezone,
            job_defaults={"misfire_grace_time": 3600, "coalesce": True, "max_instances": 1},
        )
        self.lock = threading.RLock()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pta-updates")
        self.active = None
        self.pending = []
        self.stopped = False
        self.history_path = engine.store.folder / "last-tasks.json"
        self.history = read_json(self.history_path)
        self.idle = threading.Event()
        self.idle.set()

    def configure(self):
        config = self.engine.store.read()
        for section, kind in JOBS.items():
            setting = config[section]
            if not setting["enable"]:
                if self.scheduler.get_job(kind):
                    self.scheduler.remove_job(kind)
                continue
            trigger = CronTrigger.from_crontab(setting["cron"], timezone=self.timezone)
            self.scheduler.add_job(
                self.submit, trigger, id=kind, args=[kind], name=NAMES[kind], replace_existing=True
            )

    def start(self):
        self.configure()
        self.scheduler.start()
        now = datetime.now(self.timezone)
        for job in self.scheduler.get_jobs():
            finished = self.history.get(job.id, {}).get("finished")
            if finished:
                last = datetime.fromtimestamp(finished, self.timezone)
                missed = job.trigger.get_next_fire_time(last, now)
                if missed and missed < now:
                    self.submit(job.id)

    def stop(self):
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
        with self.lock:
            self.stopped = True
        self.worker.shutdown(wait=True, cancel_futures=True)

    def submit(self, kind):
        if kind not in NAMES:
            raise ValueError("未知任务")
        with self.lock:
            if self.stopped:
                raise ValueError("正在关闭")
            if kind in self.pending:
                return "queued"
            if self.active and self.active["kind"] == kind and kind not in ("apply", "sources"):
                return "running"
            self.idle.clear()
            self.pending.append(kind)
            self.worker.submit(self._run, kind)
        return "queued"

    def _run(self, kind):
        with self.lock:
            self.pending.remove(kind)
            self.active = {"kind": kind, "started": time.time(), "message": "任务启动中"}
        try:
            state, detail = self.engine.perform(kind, self.progress)
        except Exception as exc:
            state = "failed"
            detail = "更新失败，请检查文件权限、管理区标记及配置"
            LOG.error("更新失败 (%s)", type(exc).__name__)
        with self.lock:
            item = {**self.active, "status": state, "message": detail, "finished": time.time()}
            self.history[kind] = item
            self.active = None
            LOG.info("%s [%s] %s", NAMES[kind], state, detail)
            try:
                write_json(self.history_path, self.history)
            except OSError:
                LOG.error("无法保存任务结果，请检查配置目录")
            if not self.pending:
                self.idle.set()

    def progress(self, message):
        with self.lock:
            if self.active:
                self.active["message"] = message

    def recover(self, name):
        with self.lock:
            if self.active or self.pending:
                raise ValueError("请等当前任务完成后再恢复 Hosts")
            result = self.engine.hosts.restore(name)
            LOG.info("已恢复指定 Hosts 管理区并暂停自动写入")
            return result

    def status(self):
        with self.lock:
            jobs = {
                j.id: j.next_run_time.timestamp()
                for j in self.scheduler.get_jobs()
                if getattr(j, "next_run_time", None)
            }
            return {
                "active": copy.deepcopy(self.active),
                "pending": self.pending.copy(),
                "history": copy.deepcopy(self.history),
                "next": jobs,
                "running": self.scheduler.running,
                "timezone": str(self.timezone),
            }
