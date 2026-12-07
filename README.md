# LIS Frontier · LIS 文献前沿

LIS Frontier 是面向图书情报学及相邻研究方向的文献追踪站。系统定时从 Crossref 采集监测期刊的公开元数据，在后台补充摘要、译文和研究方法标签，并提供可复现的文献检索与周报证据。

[访问公站](https://lis.624work.club/) · [公开周报数据](https://lis.624work.club/api/weekly) · [API 参考](docs/API.md)

## 主要功能

- **文献检索**支持中英文关键词、日期、期刊与期刊池、相关性、文献类型、网络分析方法和摘要或译文状态。筛选、排序及分页写入 URL。首页默认显示近 7 天，文献详情提供来源、原文链接和 BibTeX。
- **期刊分区**支持 JCR 和川大社科分区展示与多选筛选。JCR 使用当前已导入的 JIF 学科分区快照，详情逐学科列出分区及版次。川大表内沿用 A、B、C 类，表外按最优 JCR 分区映射，Q1 或 Q2 对应 B，Q3 或 Q4 对应 C。缺少两类数据的期刊留空。
- **读者账号与收藏**支持邮箱验证码注册、密码登录和重置。已登录读者可在文献卡片和详情页收藏，并按「只看已收藏」筛选。记录随账号跨设备同步。游客可直接检索和阅读。
- **采集与补全**由独立 Worker 完成。Crossref 数据先入库，按 DOI 或标题、年份与第一作者指纹去重。Enricher 再使用 OpenAlex、可选的 Semantic Scholar 和已配置的模型补充数据。
- **周报与月报**通过只读 API 交付任务说明和可追溯的文献证据。网页聊天或 [LIS Frontier Weekly Skill](https://github.com/ChenKai22567/LIS-Frontier-Skill) 可读取同一数据。界面提供中英文、明暗主题及移动端布局。

## 技术栈与环境

| 层级 | 技术与要求 |
| --- | --- |
| 前端 | Next.js 15.5、React 19、TypeScript、Tailwind CSS 4。Node.js 22 或更高版本，使用 `npm ci` 安装依赖 |
| 后端 | Python 3.12 或更高版本，FastAPI、Uvicorn、SQLAlchemy 2、Alembic |
| 数据库 | 本地预览和公站使用 SQLite。Docker Compose 方案使用 PostgreSQL 16 |
| 部署与邮件 | 公站以宝塔 Nginx 提供静态前端和 API 反向代理，systemd 常驻运行。事务邮件接入 Resend SMTP，Windows 本地预览默认使用 Mailpit |

## 目录结构

```text
backend/
  app/              API、账号与收藏、期刊分区、采集及补全
  app/config/       监测期刊、分类规则、术语及周报提示
  alembic/          数据库迁移
  tests/            后端测试
frontend/
  src/              Next.js 页面、组件、API 客户端和中英文文案
  out/              npm run build 生成的静态文件
scripts/            Windows 预览启动、停止与同源服务
infra/              systemd 单元、备份脚本和 Compose 的 Caddy 配置
docs/               API、数据管线、部署与运维文档
.env.example        环境变量样例
docker-compose.yml  PostgreSQL 与 Caddy 部署方案
```

## 配置说明

自建环境可从 [`.env.example`](.env.example) 创建私有 `.env`。Windows 预览脚本会覆盖本地数据库、站点地址和 Mailpit 配置。

| 配置 | 用途 |
| --- | --- |
| `APP_ENV`、`APP_TIMEZONE`、`DATABASE_URL` | 运行环境、采集时区和数据库连接。SQLite 生产部署使用绝对路径，定时采集默认按 `Asia/Shanghai` 运行 |
| `PUBLIC_SITE_URL` | 浏览器访问本站的完整源，生产使用实际 HTTPS 地址。账号和收藏写入会验证请求来源 |
| `AUTH_CODE_SECRET` | 验证码签名密钥，使用独立、持久的随机值，至少 32 个字符。Windows 预览脚本自动生成本地值 |
| `SMTP_HOST`、`SMTP_PORT`、`SMTP_STARTTLS`、`SMTP_USER`、`SMTP_PASSWORD`、`MAIL_FROM` | 注册和找回密码的发信服务。Resend 使用 `smtp.resend.com`、`587`、STARTTLS，用户名为 `resend`。密码使用绑定到已验证发信域的 Sending access API 密钥，发件地址必须属于该域 |
| `MAIL_DAILY_LIMIT` | 全站验证码发送尝试上限，按 UTC 日期统计，默认每天 100 封。Resend 另有账号用量限制 |
| `CROSSREF_MAILTO`、`OPENALEX_API_KEY`、`SEMANTIC_SCHOLAR_API_KEY` | Crossref 联系邮箱和补全服务凭据。Semantic Scholar 可选 |
| `DEEPSEEK_BASE_URL`、`DEEPSEEK_API_KEY`、`DEEPSEEK_MODEL`、`OLLAMA_BASE_URL`、`OLLAMA_MODEL` | 网络方法判定与翻译的模型服务配置。按实际启用的服务填写 |
| `AUTO_BACKFILL_ON_EMPTY`、`INITIAL_BACKFILL_DAYS`、`RUN_SCHEDULED_INGESTION`、`INGESTION_OVERLAP_DAYS` | 控制首次回溯和日常采集。默认回溯约两年，日常窗口 14 天 |
| `NEXT_PUBLIC_API_BASE_URL` | 前端开发分端口时指定 API 地址。正式静态构建使用同源 `/api/v1`，变量内只放公开地址 |

向任意读者投递验证码前，需在 Resend 验证发信域，配置该域的发送密钥。真实 `.env`、账号数据库和备份应留在受控环境。[Resend 发信域](https://resend.com/docs/add-a-domain) · [Resend SMTP 配置](https://resend.com/docs/send-with-smtp)

## 启动方式

### Windows 本地预览

在仓库根目录运行。首次启动需要联网安装依赖、下载 Mailpit。已有文献库可通过 SQLite 在线备份复制到 `.preview/library.db`。新建数据库需自行采集或导入文献。

```powershell
powershell -NoProfile -File .\scripts\start-preview.ps1
```

打开[本地文献库](http://127.0.0.1:18100/)和 [Mailpit 收件箱](http://127.0.0.1:18025/)即可测试注册和收藏。前端修改后用 `-Build` 重新构建。更新后端或迁移时，先运行 `scripts/stop-preview.ps1`，再运行启动脚本。测试真实发信时先在本地 `.env` 配置 `SMTP_PASSWORD` 和 `MAIL_FROM`，停止已有预览后用 `-Resend` 启动。

### 分端口开发

先在 `backend/` 运行以下命令。示例使用独立的开发数据库。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:APP_ENV = 'development'
$env:DATABASE_URL = 'sqlite:///./lis_frontier.db'
$env:PUBLIC_SITE_URL = 'http://127.0.0.1:3000'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

另开终端，在 `frontend/` 运行以下命令。测试邮件流程时可直接使用同源预览。

```powershell
npm ci
$env:NEXT_PUBLIC_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
npm run dev -- --hostname 127.0.0.1 --port 3000
```

### 采集、补全与分区

在 `backend/` 使用项目 Python 环境，并令 `DATABASE_URL` 指向目标库。首次采集执行 `python -m app.worker --backfill`，手动更新近期文献执行 `python -m app.worker --once`，持续补全执行 `python -m app.enricher`。公站采集 Worker 每天 06:30 启动一个滚动窗口，JCR 单元每天 07:15 检查快照更新，时间均为北京时间。

```bash
python -m app.journal_rankings refresh-jcr
python -m app.journal_rankings import-scu --csv /path/to/scu-journal-ranks.csv
```

川大表由管理员提供，使用带 `分区`、`期刊名称`、`ISSN` 列的 CSV。导入前可给两条命令加 `--dry-run`。自动校验失败时保留最近成功的 JCR 快照。

### 公站与自建部署

公站使用 **宝塔 Nginx、systemd、SQLite**。先备份并校验数据库，再执行 `alembic upgrade head`、导入分区数据、更新 `frontend/out/` 和重启受影响的服务。`/api/` 与网页由同一个 HTTPS 域名提供。部署后检查 `/api/v1/health`、文献检索和公开周报。具体步骤见[宝塔 Nginx 与 SQLite](docs/DEPLOYMENT_BT_SQLITE.md)。

也可选用 [Docker Compose、PostgreSQL 与 Caddy](docs/DEPLOYMENT.md)。这套配置包含面向私有部署的站点 Basic Auth 和容器备份。应用内邮箱账号用于读者身份与个人收藏。

## 测试与备份

- 后端在 `backend/` 执行 `python -m pytest`。前端在 `frontend/` 执行 `npm run lint`、`npm run typecheck` 和 `npm run build`。
- SQLite 整库备份包含账号、收藏和期刊分区。`app.transfer` 的 JSONL 业务归档适合迁移期刊、文献、来源、译文和采集批次。使用该归档恢复文献后，应重新导入分区。
- 公站备份和回滚方式见[宝塔部署文档](docs/DEPLOYMENT_BT_SQLITE.md)，分区命令、数据校验与 Compose 备份见[运维文档](docs/OPERATIONS.md)。

## 其他文档

[系统架构](docs/ARCHITECTURE.md) · [采集与补全](docs/DATA_PIPELINE.md) · [分类规则](docs/CLASSIFICATION.md) · [前端交互](docs/FRONTEND.md) · [贡献指南](CONTRIBUTING.md) · [安全策略](SECURITY.md)

项目使用 [MIT 许可证](LICENSE)。上游服务和内容来源见 [NOTICE.md](NOTICE.md)。
