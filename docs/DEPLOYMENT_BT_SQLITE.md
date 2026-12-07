# 宝塔面板 + SQLite 上线指南

公站使用宝塔 Nginx 提供静态前端和 API 反向代理。API、采集 Worker、补全 Enricher 和分区刷新任务共用服务器本地磁盘上的 SQLite 数据库，其中也保存读者账号和收藏。代码更新时保留仓库外的数据目录。

## 1. 目录与组件

建议固定使用以下路径：

```text
/www/wwwroot/lis.624work.club/app/       Git 仓库
/www/wwwroot/lis.624work.club/data/      SQLite 数据库
/www/wwwroot/lis.624work.club/upload/    临时上传目录
/www/wwwroot/lis.624work.club/venv/      Python 虚拟环境
/www/backup/lis-frontier/                日/周备份
```

宝塔负责 Nginx、HTTPS 和站点配置。systemd 负责运行后台服务和每日 JCR 刷新。服务器需要 Python 3.12、Git、`sqlite3` 和 `gzip`。在服务器构建前端时还需要 Node.js 22 和 npm。

## 2. 获取代码

在宝塔终端中执行：

```bash
mkdir -p /www/wwwroot/lis.624work.club
cd /www/wwwroot/lis.624work.club
git clone https://github.com/ChenKai22567/LIS_Frontier.git app
cd app
git switch main
```

若仓库已存在：

```bash
cd /www/wwwroot/lis.624work.club/app
git fetch origin
git switch main
git pull --ff-only origin main
```

## 3. 首次部署时导入已有数据库

本地先创建一致性压缩快照，不能在数据库可能仍有 WAL 数据时直接复制工作文件：

```powershell
Set-Location backend
.\.venv\Scripts\python -m app.transfer snapshot ..\transfer\lis-frontier.db.gz
Get-FileHash ..\transfer\lis-frontier.db.gz -Algorithm SHA256
```

使用宝塔“文件”页面把 `.db.gz` 上传到 `/www/wwwroot/lis.624work.club/upload/`；也可以从本地 PowerShell 使用：

```powershell
scp ..\transfer\lis-frontier.db.gz root@服务器公网IP:/www/wwwroot/lis.624work.club/upload/
```

在站点根目录校验压缩包并解压到待导入文件。

```bash
cd /www/wwwroot/lis.624work.club
sha256sum upload/lis-frontier.db.gz
gzip -t upload/lis-frontier.db.gz
install -d -o www -g www -m 750 data
gzip -dc upload/lis-frontier.db.gz > data/lis_frontier.db.new
sqlite3 data/lis_frontier.db.new 'PRAGMA quick_check;'
sqlite3 data/lis_frontier.db.new 'SELECT count(*) AS papers FROM papers;'
chown www:www data/lis_frontier.db.new
chmod 640 data/lis_frontier.db.new
test ! -e data/lis_frontier.db && mv data/lis_frontier.db.new data/lis_frontier.db
```

执行最后一行前，确认 SHA-256 与上传前一致，`quick_check` 返回 `ok`，文献数与源数据库快照一致。有正式数据库的站点按第 10 节原地迁移。

## 4. Python 与环境变量

```bash
cd /www/wwwroot/lis.624work.club
python3.12 -m venv venv
./venv/bin/python -m pip install --upgrade pip
./venv/bin/python -m pip install -e 'app/backend'
cp app/.env.example app/.env
chmod 600 app/.env
chown www:www app/.env
```

编辑 `/www/wwwroot/lis.624work.club/app/.env`：

```dotenv
APP_ENV=production
APP_TIMEZONE=Asia/Shanghai
DATABASE_URL=sqlite:////www/wwwroot/lis.624work.club/data/lis_frontier.db
PUBLIC_SITE_URL=https://lis.624work.club
LOG_LEVEL=INFO

AUTH_CODE_SECRET=
SMTP_HOST=smtp.resend.com
SMTP_PORT=587
SMTP_STARTTLS=true
SMTP_USER=resend
SMTP_PASSWORD=
MAIL_FROM=
MAIL_DAILY_LIMIT=100

CROSSREF_MAILTO=你的联系邮箱
OPENALEX_API_KEY=轮换后的新Key
SEMANTIC_SCHOLAR_API_KEY=
DEEPSEEK_BASE_URL=你的兼容接口Base URL
DEEPSEEK_API_KEY=轮换后的新Key
DEEPSEEK_MODEL=你的模型名
OLLAMA_MODEL=

INGESTION_OVERLAP_DAYS=14
ENRICHMENT_REQUEUE_DAYS=180
AUTO_BACKFILL_ON_EMPTY=false
RUN_SCHEDULED_INGESTION=true
```

生产环境需为 `AUTH_CODE_SECRET` 填入随机生成的长密钥。发信域经 Resend 验证后，将仅限该域的 Sending access 密钥写入 `SMTP_PASSWORD`，并在 `MAIL_FROM` 填入该域的发件地址。真实凭据保存在权限为 `600` 的 `.env` 中。出现在聊天、截图或日志中的密钥需要撤销并重新生成。[Resend 发信域验证](https://resend.com/docs/add-a-domain) · [Resend SMTP](https://resend.com/docs/send-with-smtp)

执行迁移并核对数据库：

```bash
cd /www/wwwroot/lis.624work.club/app/backend
/www/wwwroot/lis.624work.club/venv/bin/alembic upgrade head
/www/wwwroot/lis.624work.club/venv/bin/alembic current
sqlite3 /www/wwwroot/lis.624work.club/data/lis_frontier.db 'SELECT enrichment_status,count(*) FROM papers GROUP BY enrichment_status;'
```

将川大原表的 CSV 放在站点的私有数据目录。运行下面的命令导入并检查 JCR 与川大分区。

```bash
/www/wwwroot/lis.624work.club/venv/bin/python -m app.journal_rankings refresh-jcr
/www/wwwroot/lis.624work.club/venv/bin/python -m app.journal_rankings import-scu \
  --csv /www/wwwroot/lis.624work.club/data/scu-journal-ranks.csv
```

## 5. 构建静态前端

```bash
cd /www/wwwroot/lis.624work.club/app/frontend
npm ci
NEXT_PUBLIC_API_BASE_URL=/api/v1 npm run build
chown -R www:www out
```

Next.js 静态文件输出到 `frontend/out/`，API Key不会进入前端构建。

## 6. 安装并启动常驻服务

```bash
cp /www/wwwroot/lis.624work.club/app/infra/systemd/lis-frontier-*.service /etc/systemd/system/
cp /www/wwwroot/lis.624work.club/app/infra/systemd/lis-frontier-jcr-refresh.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now lis-frontier-api
systemctl enable --now lis-frontier-worker lis-frontier-enricher
systemctl enable --now lis-frontier-jcr-refresh.timer
systemctl status lis-frontier-api lis-frontier-worker lis-frontier-enricher --no-pager
```

- `lis-frontier-api`：仅监听 `127.0.0.1:8000`。
- `lis-frontier-worker`：每天 06:30 抓取最近 14 天，随后重新排队最近 180 天缺摘要/必需译文的记录。
- `lis-frontier-enricher`：持续消费 `pending/processing`；队列为空时休眠，不退出。
- `lis-frontier-jcr-refresh.timer`：每天 07:15 检查公开 JCR 表，通过校验后替换分区数据。

SQLite 已启用 WAL、外键、`synchronous=NORMAL` 和 30 秒忙等待。只运行一个 Worker 和一个 Enricher，不要在宝塔计划任务中再重复启动同类常驻进程。

## 7. 宝塔 Nginx 与 HTTPS

在宝塔“网站 → lis.624work.club → 配置文件”中保留面板生成的 SSL 配置，并在同一个 `server {}` 中设置：

```nginx
root /www/wwwroot/lis.624work.club/app/frontend/out;
index index.html;

location ^~ /api/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 60s;
}

location / {
    try_files $uri $uri/ $uri.html /404.html;
}
```

公站游客可直接检索和浏览。账号及收藏由应用的 `/api/v1/auth/` 和 `/api/v1/me/` 接口管理。保存配置前检查 Nginx 语法。

```bash
/www/server/nginx/sbin/nginx -t
/www/server/nginx/sbin/nginx -s reload
```

服务器安全组只开放 22、80、443；不要开放 8000 或 SQLite 数据文件所在目录。

## 8. 上线验收

```bash
curl -I https://lis.624work.club/
curl -f https://lis.624work.club/api/v1/health
curl -f 'https://lis.624work.club/api/v1/papers?jcr_quartile=Q1&scu_social_tier=A&page_size=1'
curl -f 'https://lis.624work.club/api/weekly?format=json'
systemctl list-timers lis-frontier-jcr-refresh.timer
journalctl -u lis-frontier-worker -u lis-frontier-enricher --since today --no-pager
```

健康检查中的 `status` 和 `database` 均应为 `ok`。检查公站首页、详情页、分区筛选、公开周报，以及电脑和手机上的中英文布局。配置生产邮件后，再通过公站注册和找回密码验证实际收信，并确认登录、收藏和退出流程。

## 9. 宝塔计划任务备份

给脚本执行权限：

```bash
chmod +x /www/wwwroot/lis.624work.club/app/infra/scripts/backup-sqlite.sh
install -d -o www -g www -m 750 /www/backup/lis-frontier
```

在宝塔“计划任务”中新建 Shell 脚本，每天 02:30 执行：

```bash
SQLITE_DB_PATH=/www/wwwroot/lis.624work.club/data/lis_frontier.db \
SQLITE_BACKUP_DIR=/www/backup/lis-frontier \
/www/wwwroot/lis.624work.club/app/infra/scripts/backup-sqlite.sh
```

脚本使用 SQLite 在线 `.backup`，执行 `quick_check` 后压缩；保留 7 天日备份和 28 天周备份。仍应定期从宝塔下载周备份到个人电脑，因为服务器整盘故障会同时损坏站点和本机备份。

恢复数据库前先单独解压和校验候选快照，核对迁移版本和关键表。停用 JCR 定时器并停止正在运行的刷新任务、API、Worker 和 Enricher。保留现用数据库及其 WAL 等伴随文件作为独立的恢复点，再在同一文件系统内以校验通过的快照换入正式位置。恢复文件归属 `www:www`，权限为 `640`。服务和定时器恢复后复查公开检索、分区及账号收藏。

## 10. 后续代码更新

发布前备份并校验 SQLite，保留上一版静态文件、提交号及权限受限的 `.env` 副本。先在备份副本上演练迁移和分区导入，提前构建静态文件，再切换正式站点。

```bash
cd /www/wwwroot/lis.624work.club/app
git pull --ff-only origin main
/www/wwwroot/lis.624work.club/venv/bin/python -m pip install -e backend
cd backend && ../../venv/bin/alembic upgrade head
systemctl restart lis-frontier-api lis-frontier-worker lis-frontier-enricher
```

在后端通过健康检查后切换 `frontend/out/`，按第 6 节更新新增或变更的服务单元，再完成第 8 节验收。回滚应用时先恢复上一版代码和静态文件，保留现有数据库中的新写入。数据恢复前核对回滚版本的兼容性和恢复点时间。
