# Imagine Studio

独立 VPS 手机端 AI 图片创作工作室。开发预览 v0.1，单用户模式。

## 启动

复制 .env.example 为 .env，替换数据库密码及 DATABASE_URL 中的密码（两者一致），设置至少16字符的 STUDIO_PASSWORD 和个人 HF_TOKEN。

```sh
cp .env.example .env
# edit .env
docker compose up -d --build
```

仅监听 VPS 127.0.0.1:8080；通过 SSH 隧道或配置 HTTPS 反向代理访问。浏览器 Basic Auth 用户名 admin。不要在 HTTP 公网暴露。

已实现：动态文生图模型、参数表单、后台任务、轮询、图片保存、响应式深浅色 UI。

尚未实现：多用户、参考图片编辑、PWA 安装、任务重启恢复、幂等提交、额度限制、自动部署、完整安全验收。不要用于公开多用户生产环境。HF Gateway 保持独立。
