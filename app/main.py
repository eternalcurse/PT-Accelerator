"""PT-Accelerator ASGI entry point. No I/O at import time."""

import logging
import os
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import __version__, auth
from app.api.routes import router
from app.config import ConfigStore
from app.services.engine import Engine
from app.services.hosts_manager import HostsFile
from app.services.scheduler import SchedulerService

APP = Path(__file__).parent
LOG = logging.getLogger("app")


def create_app(*, folder=None, hosts_path=None, log_dir=None, start_scheduler=True):
    @asynccontextmanager
    async def lifespan(app):
        root = Path(folder or os.getenv("PTA_CONFIG_DIR", "config")).resolve()
        logs = Path(log_dir or os.getenv("PTA_LOG_DIR", "logs")).resolve()
        logs.mkdir(mode=0o700, parents=True, exist_ok=True)
        log_file = logs / "pt-accelerator.log"
        handler = RotatingFileHandler(
            log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)s  %(message)s", "%Y-%m-%d %H:%M:%S")
        )
        LOG.setLevel(logging.INFO)
        LOG.addHandler(handler)
        try:
            app.state.log_file = log_file
            store = ConfigStore(root)
            target = hosts_path or os.getenv("HOSTS_PATH")
            hosts = HostsFile(
                Path(target) if target else root / "preview.hosts", root, preview=not target
            )
            app.state.store = store
            app.state.engine = Engine(store, hosts)
            app.state.attempts = auth.LoginAttempts()
            runner = SchedulerService(app.state.engine, os.getenv("TZ") or "Asia/Shanghai")
            app.state.scheduler = runner
            if start_scheduler:
                runner.start()
            LOG.info(
                "PT-Accelerator %s 已启动，%s",
                __version__,
                "预览模式" if hosts.preview else "管理区模式",
            )
            try:
                yield
            finally:
                runner.stop()
        finally:
            LOG.removeHandler(handler)
            handler.close()

    app = FastAPI(
        title="PT-Accelerator",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def secure(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if (
                request.headers.get("x-pta-request") != "1"
                or request.headers.get("sec-fetch-site") == "cross-site"
                or (
                    origin and urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower()
                )
            ):
                return JSONResponse({"detail": "请从本机管理页面发起请求"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
            "object-src 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValueError)
    async def bad_fields(request, exc):
        # Pydantic's default payload includes input values, including passwords.
        return JSONResponse({"detail": "输入格式无效，请检查字段和参数"}, status_code=422)

    @app.exception_handler(OSError)
    async def io_error(request, exc):
        LOG.error("文件读写错误 (%s)", type(exc).__name__)
        return JSONResponse({"detail": "无法读写文件，请检查挂载和权限"}, status_code=500)

    @app.get("/healthz")
    def health():
        return {"ok": True, "version": __version__}

    @app.get("/login")
    def login_page():
        return FileResponse(APP / "templates/login.html")

    @app.get("/")
    def home(request: Request):
        if not auth.authenticated(request):
            return RedirectResponse("/login", status_code=303)
        return FileResponse(APP / "templates/index.html")

    app.include_router(auth.router)
    app.include_router(router, prefix="/api")
    app.mount("/static", StaticFiles(directory=APP / "static"), name="static")
    return app


app = create_app()
