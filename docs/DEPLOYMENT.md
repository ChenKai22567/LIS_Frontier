# 部署指南

使用宝塔面板并希望直接复用本地 SQLite 真实数据时，请改用[宝塔面板 + SQLite 上线指南](DEPLOYMENT_BT_SQLITE.md)。本页保留 Docker Compose + PostgreSQL 方案。

目标结构是单台 Linux 云服务器上的 Docker Compose。只有 Caddy 暴露 80/443；PostgreSQL、API、采集 Worker、补全 Enricher 和 Backup 仅位于内部网络。

## 1. 上线前检查

- `lis.624work.club` 的 A/AAAA 记录已指向服务器公网地址。
- 中国内地服务器上的域名备案与接入商要求已经满足。
- 安全组仅开放 SSH、80、443；不要开放 5432 或 8000。
- 已安装 Docker Engine 与 Compose 插件，服务器时区可保持 UTC，容器内统一使用 `Asia/Shanghai`。
- 磁盘同时容纳数据库、镜像和至少 7 份日备份、4 份周备份。

## 2. 配置密钥

```bash
cp .env.example .env
chmod 600 .env
```

至少填写：

- `CROSSREF_MAILTO`：真实联系邮箱。
- `OPENALEX_API_KEY`：从未在聊天、日志或提交中出现的新 Key。
- `DEEPSEEK_BASE_URL`、`DEEPSEEK_API_KEY`、`DEEPSEEK_MODEL`：翻译与网络方法复核。
- `POSTGRES_PASSWORD`、`BACKUP_PASSPHRASE`：分别生成的长随机值，不得相同。
- `SITE_ADDRESS=lis.624work.club`。

Semantic Scholar Key 与 Ollama 均为可选项。真实 `.env` 不进入镜像上下文和 Git 历史，前端也没有任何服务端 Key。

## 3. 配置团队认证

```bash
cp infra/users.caddy.example infra/users.caddy
docker run --rm caddy:2.10 caddy hash-password --plaintext '每位成员的独立密码'
chmod 600 infra/users.caddy
```

把输出哈希写成 `用户名 哈希`，每位成员一行。不要共用账号，这样离组时可以只移除一行。

## 4. 首次启动

```bash
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=100 api worker enricher caddy
```

API 启动时自动执行 Alembic 迁移并同步 46 种期刊配置。空数据库启动后，常驻 Worker 自动回溯最近 730 天；若希望显式控制首次任务：

```bash
docker compose run --rm worker python -m app.worker --backfill
```

Crossref 阶段先提交可检索记录，Enricher 随后补充 OpenAlex、网络方法判定和译文。可用以下命令观察队列：

```bash
docker compose logs -f worker enricher
```

## 5. 验收

```bash
curl -I https://lis.624work.club/
curl -u '用户名:密码' https://lis.624work.club/api/v1/health
curl -u '用户名:密码' https://lis.624work.club/api/v1/stats
```

未认证的页面和 API 应返回 `401`。登录后检查中英文、明暗主题、筛选 URL、文献详情和手机端布局。

## 6. 更新版本

```bash
git pull --ff-only
docker compose build
docker compose up -d
docker compose exec api alembic current
```

Compose 使用命名卷 `lis_frontier_postgres_data`。重建容器不会清除数据，但绝对不要执行 `docker compose down -v`。数据库迁移应在创建当日备份后执行。

## 当前边界

本仓库提供完整部署配置，但 GitHub 推送本身不会把站点部署到云服务器。正式上线仍需要服务器 SSH 访问、DNS 控制权和备案状态；这些信息不应写入仓库。
