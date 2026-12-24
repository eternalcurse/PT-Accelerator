# 开发与打包

## 本地预览

建议使用 Python 3.12 或 3.13。以下示例在项目根目录执行，Windows 可以用 `.venv\Scripts\python.exe` 替换 `.venv/bin/python`。

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 23333 --no-access-log
```

访问 [本机管理台](http://127.0.0.1:23333)。本地运行不设置 `HOSTS_PATH` 时，服务使用 `config/preview.hosts`。通过 `PTA_CONFIG_DIR` 和 `PTA_LOG_DIR` 可以更换目录。始终使用一个应用进程，调度和写入队列由这个进程统一管理。

本地开发可通过 `CFST_BIN` 选择对应平台的测速程序。订阅、Tracker 配置和管理页面可以独立使用。Docker 镜像在构建时按架构安装 CFST，校验摘要并只提取可执行文件。

## 测试

```sh
.venv/bin/python -m pytest -q
.venv/bin/ruff check app tests tools
.venv/bin/ruff format --check app tests tools
docker compose config --quiet
docker compose -f compose.preview.yml config --quiet
```

原版配置样例取自 1.0、1.1、1.2 版本库中的默认配置。测试使用独立临时目录、合成的 Tracker 和模拟的外部服务。浏览器测试会单独启动一个仅监听本机的 Web 服务，覆盖登录、明暗切换、订阅筛选、Hosts 搜索与复制、暂停和恢复写入、键盘操作及不同页面宽度。复制测试在浏览器上下文中截取文本，不写系统剪贴板。可在单独目录安装 Playwright 并指定本机浏览器。

```sh
npm install --prefix .venv/ui --ignore-scripts --no-audit --no-fund playwright@1.62.1
export NODE_PATH="$PWD/.venv/ui/node_modules"
export CHROME_PATH="$(command -v google-chrome)"
node tests/ui_smoke.cjs
```

浏览器截图默认保存在 `test-results/`。界面资源直接由应用提供，新增本地资源时请同步检查 `.dockerignore`、`tests/smoke_image.py` 和离线镜像内容。界面测试会检查所有请求都发往本机测试服务。

用 Docker 在指定架构上验证启动、登录、1.2 迁移、恢复和重启。脚本只将临时文件挂载到容器的 `/etc/hosts`，以 `--network none` 断开外部网络。成功路径使用容器自身的回环端口读取真实 CFST CSV，随后用一个样例 IP 验证解析器。另有离线路径验证固定记录在测速未获取结果时仍然保留。

```sh
docker buildx build --platform linux/amd64 --load -t pta-check:amd64 .
.venv/bin/python tests/smoke_image.py pta-check:amd64 --platform linux/amd64
```

使用 ARM64 本机或已经启用 ARM 模拟的 Docker 环境时，将上述两个命令中的 `amd64` 一并改为 `arm64`。

## 维护入口

| 文件 | 用途 |
| --- | --- |
| `app/config.py` | 原版配置迁移、来源预设、旧地址映射和对外字段 |
| `app/services/sources.py` | 订阅下载、域名范围、HTTPS 验证、备用地址、按地址过期的缓存 |
| `app/services/engine.py` | 任务处理、Tracker 归属与最终记录合并 |
| `app/services/hosts_manager.py` | Hosts 管理区、备份与恢复 |
| `app/services/scheduler.py` | 任务排队、Cron 计划、补跑与任务历史 |
| `app/services/torrent_clients.py` | qBittorrent 和 Transmission 的只读导入 |
| `app/services/cloudflare_speed_test.py` | 网段白名单、参数校验和 CSV 读取 |
| `app/templates`、`app/static` | 随镜像提供的原生 HTML、CSS 和 JavaScript |
| `tools/install.py` | CFST 固定版本和两个平台的 SHA-256 校验值 |

更换个人订阅时直接在页面编辑即可。调整新用户预设时维护 `BUILTINS`，已迁移用户的选择会继续保留。更新 CFST 时核对上游两个架构的发布文件、摘要和授权说明。Cloudflare 归属范围以 [官方公布的 IP 列表](https://www.cloudflare.com/ips/) 为准。

依赖由 `requirements.in` 和 `requirements-dev.in` 管理。安装 uv 后可运行 `sh tools/lock.sh` 刷新两份锁定清单，审阅差异后执行上述测试。隔离网络构建见 [离线输入说明](../offline/README.md)。

## 版本发布

工作流见 [release.yml](../.github/workflows/release.yml)。PR 及推送至 `main`、`release/**` 的提交会执行 Python 测试、浏览器测试和原生双架构容器验证。这些事件不会登录 Docker Hub。

将 `app/__init__.py` 和 `Dockerfile` 的版本保持一致，在确认发布的提交上创建并推送同名稳定标签，例如 `v1.3.0`。符合 `v主版本.次版本.修订号` 且与代码版本匹配的标签通过测试后，工作流会保留两个架构的镜像归档一天。

默认由维护者在本机发布。将两个已验证的镜像分别推到对应的架构标签，合并为版本标签，核对平台列表后再更新 `latest`。如需由工作流自动完成，在仓库的 Actions Secrets 同时配置 `DOCKERHUB_USERNAME` 和仅用于发版的 `DOCKERHUB_TOKEN`。工作流只在两者都已配置时登录 Docker Hub 并推送镜像。

不要把真实的 `config`、`logs`、`.env`、下载器地址、个人订阅或登录凭据加入源码和构建上下文。
