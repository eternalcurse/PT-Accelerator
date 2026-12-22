"""Single administrator. Passwords and signing keys never enter page templates or logs."""

import secrets
import threading
import time
from collections import defaultdict, deque

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadData, URLSafeTimedSerializer

from app.models import ChangePassword, Login

COOKIE = "pta_session"
AGE = 7 * 24 * 3600
router = APIRouter()


def serializer(auth):
    return URLSafeTimedSerializer(auth["secret_key"], salt="pta-web-1.3")


def authenticated(request: Request):
    cookie = request.cookies.get(COOKIE)
    if not cookie:
        return False
    auth = request.app.state.store.read()["auth"]
    try:
        return serializer(auth).loads(cookie, max_age=AGE) == auth["username"]
    except BadData:
        return False


def require_login(request: Request):
    if not authenticated(request):
        raise HTTPException(status_code=401, detail="请先登录")


def set_cookie(request, response, auth):
    response.set_cookie(
        COOKIE,
        serializer(auth).dumps(auth["username"]),
        max_age=AGE,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path="/",
    )


def verify(password, auth):
    try:
        # Existing passlib/bcrypt hashes use the first 72 bytes.
        return bcrypt.checkpw(password.encode()[:72], auth["password_hash"].encode())
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


class LoginAttempts:
    def __init__(self):
        self.by_ip = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, host):
        with self.lock:
            now = time.monotonic()
            if len(self.by_ip) > 512:
                self.by_ip = defaultdict(
                    deque, {ip: q for ip, q in self.by_ip.items() if q and now - q[-1] < 60}
                )
            queue = self.by_ip[host]
            while queue and now - queue[0] >= 60:
                queue.popleft()
            if len(queue) >= 8:
                raise HTTPException(status_code=429, detail="登录尝试过多，请稍后重试")
            queue.append(now)

    def clear(self, host):
        with self.lock:
            self.by_ip.pop(host, None)


@router.post("/api/login")
def login(data: Login, request: Request, response: Response):
    host = request.client.host if request.client else "local"
    attempts = request.app.state.attempts
    attempts.check(host)
    auth = request.app.state.store.read()["auth"]
    if not verify(data.password, auth) or data.username != auth["username"]:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    attempts.clear(host)
    set_cookie(request, response, auth)
    return {"message": "登录成功"}


@router.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"message": "已退出"}


@router.post("/api/auth/config", dependencies=[Depends(require_login)])
def update_auth(data: ChangePassword, request: Request, response: Response):
    store = request.app.state.store
    old = store.read()["auth"]
    if not verify(data.current_password, old):
        raise HTTPException(status_code=403, detail="当前密码不正确")
    if not data.username.strip() or len(data.new_password.encode()) > 72:
        raise HTTPException(status_code=400, detail="用户名不能为空，密码最多 72 个 UTF-8 字节")
    hashed = bcrypt.hashpw(data.new_password.encode(), bcrypt.gensalt()).decode()

    def save(config):
        if config["auth"] != old:
            raise HTTPException(status_code=409, detail="账户已修改，请重新登录")
        config["auth"] = {
            "enable": True,
            "username": data.username.strip(),
            "password_hash": hashed,
            "secret_key": secrets.token_hex(32),
        }
        return config["auth"].copy()

    auth = store.update(save)
    set_cookie(request, response, auth)
    if old.get("initial"):
        (store.folder / "initial-password.txt").unlink(missing_ok=True)
    return {"message": "账户已更新，其他设备需要重新登录"}
