# LIS Frontier

面向小型研究团队的只读图书情报学文献追踪站。系统每天从 Crossref 抓取 46 种期刊的开放元数据，使用 OpenAlex 与可选 Semantic Scholar 补全，进行可解释的相关性分类，并以与 `624work.club` 一致的双语界面展示。

## 主要能力

- 最近两年首次回溯，每天 06:30 自动重叠采集最近 14 天。
- DOI 规范化去重；无 DOI 时使用“标题 + 年份 + 第一作者”指纹。
- Crossref 先入库，OpenAlex/DeepSeek/翻译异步补全，任一外部服务失败不回滚文献。
- 每日日更后自动重试最近 180 天内缺摘要或缺必需译文的文献，并记录重排队数量。
- `core / proxy / eco / other` 可解释分级，并保存命中词作为判定依据。
- DeepSeek 二次判定社会网络分析与复杂网络分析，仅高置信度结果成为正式标签。
- 中英文、明暗主题、URL 同步搜索/筛选/排序/分页，并提供年份日历、期刊/期刊池联动多选、详情、摘要与 BibTeX；长摘要在第三行原省略号处下拉展开，且只显示当前语言的一份内容。
- 默认显示近 7 天并按相关性排序；手机端 10 篇/页、桌面端 25 篇/页，页码和每页数量均可选择。
- Docker Compose 部署、Caddy HTTPS + 多用户 Basic Auth、PostgreSQL 持久卷与本机加密备份。

## 文档导航

- [完整原理说明](docs/PRINCIPLES.md)
- [系统架构](docs/ARCHITECTURE.md)
- [采集、补全与去重](docs/DATA_PIPELINE.md)
- [相关性与网络方法分类](docs/CLASSIFICATION.md)
- [前端设计与交互](docs/FRONTEND.md)
- [API 参考](docs/API.md)
- [阿里云/Docker 部署](docs/DEPLOYMENT.md)
- [宝塔面板/SQLite 部署与本地数据迁移](docs/DEPLOYMENT_BT_SQLITE.md)
- [运维、备份与故障恢复](docs/OPERATIONS.md)
- [贡献指南](CONTRIBUTING.md) 与 [安全策略](SECURITY.md)

## 结构

- `backend/`：FastAPI、PostgreSQL 模型、Alembic、采集 Worker、独立补全 Worker 与测试。
- `frontend/`：Next.js 静态导出、搜索筛选、文献卡片和详情页。
- `infra/`：Caddy、Basic Auth、本机备份与恢复验证脚本。
- `docker-compose.yml`：PostgreSQL、API、Worker、Enricher、Backup、Caddy。

## 安全前置条件

曾在聊天或日志中出现过的 OpenAlex Key必须先在 OpenAlex 控制台撤销。重新生成后，只把新值写入服务器 `.env` 的 `OPENALEX_API_KEY`，不要发送到聊天、提交到 Git 或放入前端环境变量。

API 日志会对名为 `api_key`、`key`、`token` 的 URL 查询参数脱敏。Caddy 对前端和 `/api/*` 统一认证。

## 本地开发

后端（PowerShell）：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m app.seed
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

前端：

```powershell
cd frontend
npm install
$env:NEXT_PUBLIC_API_BASE_URL="http://127.0.0.1:8000/api/v1"
npm run dev -- --hostname 127.0.0.1 --port 3000
```

测试：

```powershell
cd backend
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check app tests
cd ..\frontend
npm run lint
npm run typecheck
npm run build
```

## 首次采集与日常调度

复制 `.env.example` 为 `.env`，填写新的 OpenAlex Key、Crossref 联系邮箱和强密码。项目不包含演示文献；页面数据全部来自数据库中的真实采集记录。首次两年回溯：

```bash
docker compose run --rm worker python -m app.worker --backfill
```

手动执行最近 14 天：

```bash
docker compose run --rm worker python -m app.worker --once
```

常驻 Worker 启动时如发现数据库为空，会自动执行最近两年的首次回溯；此后每天 06:30（Asia/Shanghai）自动执行最近 14 天的重叠窗口。PostgreSQL advisory lock 防止并发任务重复运行。

采集批次记录会区分定时、人工、回溯与首次自动回填。首页“最近更新”取最近一次成功自动批次的启动时间，并固定按 `Asia/Shanghai` 展示；人工维护和异步摘要/翻译补全不会污染该时间。

采集使用两阶段提交：Worker 先将完整 Crossref 真实元数据分批提交，页面可立即检索；Enricher 再独立补充 OpenAlex/可选 Semantic Scholar、DeepSeek 网络方法判定和翻译。模型或翻译超时不会回滚已入库文献；Enricher 每 10 篇提交一次，容器重启后会继续处理 `pending/processing` 队列。

正式数据保存在服务器 Docker 的持久卷 `lis_frontier_postgres_data` 中，删除或重建应用容器不会删除数据库。`backups/` 是服务器宿主机目录，每天保留 7 份日备份和 4 份周备份。不要使用 `docker compose down -v`，该命令会删除数据库卷。

## 阿里云部署

1. 将 `lis.624work.club` 的 A/AAAA 记录指向轻量服务器，并确认域名备案适用于该部署。
2. 安装 Docker Engine 与 Compose 插件，放行 80/443；不要开放 PostgreSQL 端口。
3. `cp .env.example .env`，修改全部密码与 API 配置，执行 `chmod 600 .env`。
4. `cp infra/users.caddy.example infra/users.caddy`，为每位成员生成独立密码哈希：

   ```bash
   docker run --rm caddy:2.10 caddy hash-password --plaintext 'replace-this-password'
   ```

5. 将用户名和哈希逐行写入 `infra/users.caddy`，执行 `chmod 600 infra/users.caddy`。
6. 运行 `docker compose up -d --build`，随后执行首次回溯命令。
7. 检查 `docker compose ps`、`docker compose logs api worker enricher caddy` 和 `https://lis.624work.club/api/v1/health`。

## 无 OSS 备份

Backup 容器每天 02:30 写入 `backups/daily/`，保留 7 天；每周日复制到 `backups/weekly/`，保留 4 周。

生成可下载到个人电脑的加密包：

```bash
docker compose exec backup /scripts/export-backup.sh
```

验证最新备份能恢复到临时数据库：

```bash
docker compose exec backup /scripts/verify-backup.sh /backups/daily/具体文件.dump
```

这些备份仍位于同一台服务器。磁盘整体损坏会同时丢失数据库和备份，因此应定期下载 `backups/export/*.aes256` 到个人电脑。

## 只读 API

- `GET /api/v1/papers`
- `GET /api/v1/papers/{id}`
- `GET /api/v1/stats`
- `GET /api/v1/runs/latest`
- `GET /api/v1/health`

列表接口支持 `q`、日期、期刊、期刊池、相关性、类型、来源、摘要/译文状态、排序与分页。v1 不提供写入接口。

## 本地 Agent 周报

[LIS-Frontier-Skill](https://github.com/ChenKai22567/LIS-Frontier-Skill) 通过上述只读 API 生成最近一周与上一等长窗口的可追溯对比，支持主题趋势、期刊池动态、社会/复杂网络方法、用户指定方向、文章检索与单篇详情。生产站账号只通过本地环境变量注入 Skill，不写入提示词、命令行或仓库。

## License

MIT。上游来源见 [NOTICE.md](NOTICE.md)。
