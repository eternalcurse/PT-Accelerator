# PT-Accelerator

给 Linux NAS 用的 Hosts 管理工具。可以按域名验证 GitHub、TMDB 订阅，给使用 Cloudflare 的 PT 站点选择 IP，也可以只管理自己的固定记录。管理页面、图标和脚本都在镜像里。

**v1.3.0 · Linux amd64 / arm64**　[旧版升级](#从原版-1x-升级) · [先试跑](#先试跑) · [正式部署](#正式部署) · [设置与恢复](#设置与恢复) · [开发和打包](docs/development.md)

![PT-Accelerator 管理台，截图使用演示数据](docs/images/overview.png)

[深色模式](docs/images/dark.png) · [手机概览](docs/images/mobile-overview.png) · [手机订阅管理](docs/images/mobile-sources.png) · [登录页](docs/images/login.png)

截图使用演示数据。首次打开管理台时，配色跟随系统。右上角可切换明暗，浏览器会记住选择。

在概览里可以查看下次执行时间、复制优选 IP，或展开最近任务查看详情。点击需要检查的订阅提示会直接进入“需关注”列表。Hosts 文件和系统日志支持逐行搜索，筛选后只复制匹配的行。

## 从原版 1.x 升级

1. 记下原镜像的标签或镜像 ID，停止旧容器，保留原镜像。把原来的 `config` 目录和 NAS 的 `/etc/hosts` 分别复制一份到安全位置。
2. 可以先用下方的预览配置，复制旧的 `config.yaml` 到 `preview/config/config.yaml`。预览与正式容器使用独立目录。只运行一个实例管理正式 Hosts。
3. 正式升级时沿用原来的网络模式、`APP_PORT`、`TZ`、`/app/config`、`/app/logs` 和 `/etc/hosts` 挂载，只把镜像换成已准备好的 1.3.0。运行新容器前，确认正式配置目录里能看到原来的 `config.yaml`。
4. **1.3.0 统一要求登录。** 已设置账号密码的用户继续使用原账号和密码。原先没有密码的用户，使用原用户名（默认 `admin`）和配置目录里 `initial-password.txt` 中的随机密码。首次登录后到“账户设置”修改，文件随即删除。
5. 先检查“Tracker 管理”“下载器”和“Hosts 订阅”。需要 GitHub、TMDB 时点“仅更新订阅”。需要 PT 优选时点“全部更新”。在“Hosts 文件”核对生成结果。

首次转换前会在 `config/backups/before-1.3.0-*.bak` 保存原始 YAML。程序保留原来的 Tracker、下载器凭据、启用状态、自定义地址、空列表和定时设置。只对匹配旧版内置地址的条目更新预设。升级时订阅计划沿用原 Cloudflare 计划的开关和时间，此后可以分开设置。

同一主机的多个 Tracker 端口在 Hosts 中共享一个域名。合并时优先保留显式停用。旧版示例 Tracker 自动停用。首次更新时，已安装的 GitHub 与 TMDB 记录按组分别过渡，最长沿用订阅缓存期。

**回到旧版本**时，先在“Hosts 文件”选择“恢复备份 → 首次启动时的管理区”，再停止 1.3.0。将升级前保存的整个配置目录挂回旧容器，或用 `before-1.3.0-*.bak` 的副本恢复原 `config.yaml`，再启动原镜像。系统管理区之外的记录会保留。

## 准备镜像

从源码构建时，在项目根目录执行以下命令。Docker 构建需要能访问基础镜像仓库、PyPI 和 GitHub Releases。

```sh
docker build -t pt-accelerator:1.3.0 .
export PTA_IMAGE=pt-accelerator:1.3.0
```

使用离线包时，按 NAS 的 CPU 架构选一个文件。`x86_64` 对应 `amd64`，`aarch64` 对应 `arm64`。以下示例使用 amd64，ARM 设备将两处 `amd64` 替换为 `arm64`。

```sh
docker load -i PT-Accelerator-1.3.0-linux-amd64.tar.gz
export PTA_IMAGE=pt-accelerator-local:1.3.0-amd64
```

从 Docker Hub 部署时，确认版本标签已发布后使用 `eternalcurse/pt-accelerator:v1.3.0`。正式 Compose 兼容原来的 `latest`，可用环境变量或同目录的 `.env` 指定 `PTA_IMAGE` 来固定版本。若在 NAS 的容器管理器里操作，直接选择对应的本地镜像即可。

## 先试跑

[compose.preview.yml](compose.preview.yml) 使用桥接网络，将记录写入 `./preview/config/preview.hosts`。只挂载预览配置和预览日志，默认只在本机开放管理页面。

```sh
docker compose -f compose.preview.yml up -d
```

打开 [本机预览页面](http://127.0.0.1:23334)，初始密码位于 `./preview/config/initial-password.txt`。若从另一台电脑访问 NAS，运行命令前将 `PTA_BIND_ADDRESS` 设为 NAS 的局域网 IP，再打开该 IP 的 23334 端口。可通过 `PTA_PREVIEW_PORT` 更换端口。

预览模式仍会执行已启用的定时任务、下载订阅并访问配置的下载器。使用预览网络时，下载器地址应填它在局域网内可达的地址。试跑结束后执行 `docker compose -f compose.preview.yml down`，预览数据仍在原目录。

## 正式部署

在 Linux NAS 上使用 [docker-compose.yml](docker-compose.yml)。确保已选择目标镜像、当前目录正确、原有配置已备份，并允许程序写入挂载的 Hosts 文件。

```sh
docker compose up -d
```

管理台默认地址为 `http://NAS局域网IP:23333`。正式配置使用主机网络，建议通过防火墙仅让可信设备访问。使用反向代理时保留浏览器发来的 Host 和端口，建议启用 HTTPS。

| 用途 | 默认值或挂载 |
| --- | --- |
| 管理端口与时区 | `APP_PORT=23333`、`TZ=Asia/Shanghai` |
| 配置、备份、运行状态 | `./config:/app/config` |
| 轮转日志 | `./logs:/app/logs`，单文件约 2 MiB，另留 3 份 |
| NAS 的 Hosts | `/etc/hosts:/etc/hosts`，单文件可写挂载 |
| 初始化管理员 | 可选 `PTA_ADMIN_PASSWORD_FILE` 或 `PTA_ADMIN_PASSWORD`，仅用于尚无密码的配置，优先使用文件 |
| 自建订阅 | 默认使用公网地址。内网订阅需要在容器环境里显式设置 `PTA_ALLOW_LAN_SOURCES=1`，并只添加可信 URL |

`config` 和备份中包含连接下载器所需的凭据，请限制访问。长期使用一套配置，避免多个实例并行操作同一挂载。需要手工改 YAML 时先停容器，保存后再启动。

**其他容器如何使用这些记录**　Docker 容器通常各自维护 Hosts。请在需要共享记录的下载器或媒体服务中单独配置只读挂载 `/etc/hosts:/etc/hosts:ro`，再核对该容器实际读取到的内容。希望把影响范围限制在几个容器时，也可以先创建一份独立的 Hosts 文件，让 PT-Accelerator 可写挂载这份文件，其他服务只读挂载同一份。

## 设置与恢复

### GitHub 与 TMDB

- “Hosts 订阅”支持新增、编辑、测试、停用、删除和从预设填入。每个源可以有 5 个备用地址。测试只检查订阅，不改文件。修改地址或范围后使用新缓存。
- GitHub520、CheckTMDB、hosts_check 和 kekylin 预设提供同一仓库的 jsDelivr 备用地址。可在编辑页调整顺序或移除备用地址，保存后按自己的列表更新。
- 下载后按域名范围、地址类型与 HTTPS 证书筛选。GitHub 检查主站和原始文件域名，TMDB 检查接口与图片域名。主地址缺少关键结果时依次尝试备用地址。仍然部分可用时，保留通过验证的记录。
- 同一域名每个地址族优先使用本次验证成功且延迟较低的地址。历史结果按各自的验证时间到期，默认 3 天，可设为 1 至 30 天。更新管理区时清理过期记录。停用或删除立即停止使用该源的缓存。
- 自定义源使用 UTF-8 Hosts 文本，可指定允许的域名及子域名。每份最多 1 MiB、300 个域名，每个域名最多检查 6 个候选地址。只接收公网 IP，过滤 Docker 等镜像仓库域名。局域网服务、非 HTTPS 服务可使用“固定记录”。

### 下载器与 Tracker

在“下载器”添加并测试连接。qBittorrent 可用 WebUI 用户名和密码，支持 API Key 的版本也可直接填 Key，优先使用 Key。Transmission 默认 RPC 路径为 `/transmission/rpc`，自动协商新版和旧版 RPC。编辑凭据时留空保留原值，切换目标地址后需要重新填写或明确清除。

导入只读取 HTTP、HTTPS Tracker 的域名，去重后检查 Cloudflare 归属。路径、端口和 passkey 不会作为 Tracker 写入配置。现有域名与停用选择保留，删除后的域名在之后导入时跳过。手动添加即可恢复。

程序向系统配置的 DNS 查询 A 和 AAAA 记录，避免用自己写入的 Hosts 判断归属。暂时无法确认时，已确认站点可沿用最多 3 天。确认已离开 Cloudflare 时保留配置并停止写入。仅对已确认使用 Cloudflare 的域名使用白名单，规则同时覆盖子域名。

### 定时与测速

| 任务 | 新装默认计划 |
| --- | --- |
| Cloudflare IP 优选 | 每天 00:00，IPv4 延迟测试 |
| Hosts 订阅 | 每 6 小时的第 15 分钟 |
| 从下载器导入 | 默认关闭，可独立启用 |

使用五段 Cron，顺序为分、时、日、月、星期。星期一为 0，星期日为 6，也可使用 `mon` 至 `sun`。定时和手动任务共用一个队列。曾运行过的任务在重启时会检查漏跑时间，合并补跑一次。

IPv4、IPv6 可单独启用或同时启用，选择也适用于订阅。两个地址族各自运行测速并保存结果。默认关闭下载测速。设置 `-dn`、`-dt` 或 `-sl` 会启用下载测速，`-dd` 可强制关闭。额外参数示例为 `-n 200 -dn 1 -tl 150 -sl 10 -p 0`。完整支持项见“定时与测速”页面。自定义网段文件可放在 `config/cfst/ip.txt` 和 `config/cfst/ipv6.txt`，每行一个 Cloudflare CIDR。可通过 `CFST_BIN` 指定本地可执行程序。

### 固定记录、备份和密码

“Hosts 文件 → 固定记录”每行接受一个 IP 和一个域名，行首加 `#` 暂停该条。同一域名可保留一条 IPv4 和一条 IPv6。写入顺序为系统已有记录、固定记录、Tracker、订阅，前者优先。

工具只管理 `# == PT-Accelerator START ==` 和 `# == PT-Accelerator END ==` 之间的内容。在配置目录的 `backups` 下保留首次快照与最近 5 份自动备份。支持“恢复备份”和“移除管理区并暂停”。恢复只涉及本项目管理区，保留其他应用之后添加的内容。确认后点击“恢复写入”重新生成管理区。

若忘记管理密码，停止容器，另存一份 `config.yaml`，将 `auth` 下的 `password_hash` 内容改为 `''`，保留其他设置，再启动容器。程序会更新会话密钥，并按上面的初始化规则生成或读取新密码。

## 参考与许可

感谢 [KoWming/PT-Accelerator](https://github.com/KoWming/PT-Accelerator) 和 [Aeolus2025/PT-Accelerator](https://github.com/Aeolus2025/PT-Accelerator) 提供的维护思路。订阅预设包括 [ineo6/hosts](https://gitlab.com/ineo6/hosts)、[GitHub520](https://github.com/521xueweihan/GitHub520)、[CheckTMDB](https://github.com/cnwikee/CheckTMDB) 和 [hosts_check](https://github.com/ChenXinBest/hosts_check)。

本项目代码沿用 MIT License。镜像调用独立的 [CloudflareSpeedTest](https://github.com/XIU2/CloudflareSpeedTest) 程序，其版本、源码和许可证见 [第三方说明](third_party/README.md)。
