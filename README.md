# Imagine Studio
独立 VPS AI 图片工作室，开发预览 v0.2（单用户）。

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

默认 TCP 17000，可通过 `.env` 的 `STUDIO_PORT` 修改，`STUDIO_BIND` 控制监听地址。修改后运行 `docker compose up -d`。已有部署若未设置这两个变量，重新创建 web 容器后使用新默认值。先用 `curl http://127.0.0.1:17000/api/health` 验证容器连通。不要在明文 HTTP 上传 Token 或登录。公网生产部署仍需 HTTPS、强密码、限速及出站网络防护。
