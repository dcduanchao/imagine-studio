# Imagine Studio
独立 VPS AI 图片工作室，开发预览 v0.3（单用户）。

## 初始化
```sh
sh scripts/init-local.sh
docker compose up -d --build
```
按提示输入自己的初始密码（数据库和 admin 共用，仅开发环境）。不将真实密码提交 GitHub。
默认监听 0.0.0.0:17000，VPS 防火墙及云安全组放行 TCP 17000 后可从公网访问 `http://VPS_IP:17000`。浏览器 Basic Auth 用户 admin。此 HTTP 入口仅用于连通性检查或受信任网络；公网登录和提交 API Key 前必须配置 HTTPS（否则凭据可被窃听）。可在 .env 设置 STUDIO_BIND=127.0.0.1 并使用宿主机 HTTPS 反向代理，或由外部 HTTPS 入口代理 17000 并限制源站访问。数据库、Redis、API 不直接发布端口。不要使用默认共享密码长期公网运行。
已有部署保留原数据库密码，并生成 secrets/provider.key 后重启。务必备份密钥与数据库。

## 服务商
登录后进入设置，添加名称、HTTPS Base URL、API Key，选择 HF Gateway 或 OpenAI Compatible。
Token 用 Fernet 加密存入 PostgreSQL，密钥独立本地文件；生图任务只存服务商 ID。
标准服务商通过 GET /models 和 POST /images/generations 调用，手动选图片模型 ID；HF 扩展自动读取参数。
支持 b64_json 和公开 HTTPS 图片 URL。暂不支持私网地址、自签名 TLS、重定向或仅有非标准接口的服务商。
公共 URL 检查并非完整 DNS rebinding 防御；公网生产部署前需要网络层出站限制。
当前单用户开发版本，未完成多用户、图片编辑、PWA、任务恢复与生产安全验收。
 
## 公网端口

默认 TCP 17000，可通过 `.env` 的 `STUDIO_PORT` 修改，`STUDIO_BIND` 控制监听地址。修改后运行 `docker compose up -d`。已有部署若未设置这两个变量，重新创建 app 容器后使用新默认值。先用 `curl http://127.0.0.1:17000/api/health` 验证容器连通。不要在明文 HTTP 上传 Token 或登录。公网生产部署仍需 HTTPS、强密码、限速及出站网络防护。

## 一键更新部署

在 VPS 项目目录执行：

```bash
git pull --ff-only origin main
bash scripts/deploy.sh
```
首次获取脚本后，日常仅需 `bash scripts/deploy.sh`。脚本自动拉取 main、校验配置、构建新镜像、停止旧 web/API/worker 或合并后的 app、启动新容器并检查 HTTP 健康接口。保留 .env、加密密钥、PostgreSQL/Redis/图片卷；不会执行 down -v 或全局 Docker 清理。运行中的 Celery 任务最多等待 510 秒停止，队列任务仍取决于 Redis 持久化；不要将此视为零停机或可靠任务恢复。若构建失败，旧服务不停止；启动失败时保留日志，不自动回滚。若绑定特定 IP，可设置 STUDIO_HEALTH_URL 指定健康检查地址。

## 三容器部署

默认仅启动 app、db、redis 三个容器。app 镜像多阶段构建 Vue，FastAPI 直接提供静态页面与 API；容器内同时运行一个 Celery worker（并发 1），任一进程异常退出则重启 app。无需独立 Nginx 容器；公网 HTTPS 仍需宿主机或外部反向代理。

从旧五容器版本升级，必须先获取新版脚本，再执行：

```bash
git pull --ff-only origin main
bash scripts/deploy.sh
```

旧 web/api/worker 按 Compose 项目标签停止，up --remove-orphans 清除旧容器；db、redis 服务名称和三个命名卷不变。务必保留原目录、Compose 项目名、.env 和 secrets/provider.key。不会迁移或重建数据库；建议升级前备份。健康检查只验证 HTTP API 可达，不代表真实上游生图通过。

### 旧资源清理
部署成功并通过 HTTP 健康检查后，脚本自动删除当前 Compose 项目的旧 web/api/worker 镜像标签，并尝试删除更新前记录的、已无标签且无容器引用的应用镜像。旧容器由 Compose --remove-orphans 清理。不会强制删除镜像、全局 prune 或删除任何数据卷。首次使用新版脚本前先 git pull。清理旧镜像后本地快速回滚可能需要重新构建。

## 图片编辑（v0.4 开发预览）
创作页面切换文生图/图片编辑，按顺序上传 PNG、JPEG、WebP，每张最多 10 MB、1600 万像素；参考图在 VPS 暂存，任务结束后清理，历史仅记录数量。HF 网关通过 modes 过滤模型，普通模型 4 张、H3 8 张上限；专用换脸模型不纳入本次通用编辑界面。普通 OpenAI 兼容服务商以 multipart /images/edits 尝试调用，实际能力由服务商决定。HEIC 暂不支持。异常退出可能遗留临时参考图。宿主 Nginx 建议限制请求体至 85 MB。

## v0.5–v0.8
新版响应式首页、比例卡片、桌面侧栏、作品详情、收藏、参数复用和以作品作为参考图。收藏保存于新增 task_info 表，不改变原表结构。PWA 使用 HTTPS，离线仅显示提示页，不缓存私有 API/图片。启动时重新投递 queued 任务（原子领取防重复）；running 标为 interrupted 而非自动重复调用，避免重复扣费。编辑任务参考图已清理时需重新上传。错误码不暴露上游响应、URL 或 Token。仍是单用户开发版，未完成真实上游联调、真机及完整安全验收。

## 服务商 HTTP 调用日志
默认记录 provider_request / provider_response / provider_transport_error，包含调用编号、任务 ID、方法、上游 URL（无 query）、请求参数摘要、响应状态、耗时、类型、长度及正文摘要。摘要约 2000 字符，单字段最多 400 字符；大于 256 KiB 的响应只记长度，图片、Base64、凭据字段和常见 Token 形式隐藏。自由文本脱敏不能保证识别所有私密信息，提示词及错误摘要仍可能包含隐私，仅限管理员查看日志。可在 .env 设置 PROVIDER_HTTP_LOG=0 并重建 app 容器关闭请求/响应摘要。app Docker 日志轮转为 10 MB × 3 文件。
