# 宝塔面板 + SQLite 上线指南

本方案把已完成的本地真实数据库直接迁移到阿里云轻量服务器，适用于当前 6,709 篇文献规模。API、每日采集 Worker 和补全 Enricher 共用服务器本地磁盘上的 SQLite 文件；代码更新不会覆盖数据目录。

## 1. 目录与组件

建议固定使用以下路径：

```text
/www/wwwroot/lis.624work.club/app/       Git 仓库
/www/wwwroot/lis.624work.club/data/      SQLite 数据库
/www/wwwroot/lis.624work.club/upload/    临时上传目录
/www/wwwroot/lis.624work.club/venv/      Python 虚拟环境
/www/backup/lis-frontier/                日/周备份
```

宝塔负责 Nginx、HTTPS 和站点配置；systemd 负责 API、Worker、Enricher 常驻。服务器需要 Python 3.12、Node.js 22、Git、`sqlite3`、`gzip` 和 `htpasswd`。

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

## 3. 上传本地真实数据库

本地先创建一致性压缩快照，不能在数据库可能仍有 WAL 数据时直接复制工作文件：

```powershell
cd D:\绘图\sites\lis_frontier\backend
.\.venv\Scripts\python -m app.transfer snapshot ..\transfer\lis-frontier-sqlite-20260802.db.gz
Get-FileHash ..\transfer\lis-frontier-sqlite-20260802.db.gz -Algorithm SHA256
```

使用宝塔“文件”页面把 `.db.gz` 上传到 `/www/wwwroot/lis.624work.club/upload/`；也可以从本地 PowerShell 使用：

```powershell
scp D:\绘图\sites\lis_frontier\transfer\lis-frontier-sqlite-20260802.db.gz root@服务器公网IP:/www/wwwroot/lis.624work.club/upload/
```

服务器端校验、解压和原子替换：

```bash
cd /www/wwwroot/lis.624work.club
sha256sum upload/lis-frontier-sqlite-20260802.db.gz
install -d -o www -g www -m 750 data
gzip -dc upload/lis-frontier-sqlite-20260802.db.gz > data/lis_frontier.db.new
sqlite3 data/lis_frontier.db.new 'PRAGMA quick_check;'
sqlite3 data/lis_frontier.db.new 'SELECT count(*) AS papers FROM papers;'
chown www:www data/lis_frontier.db.new
chmod 640 data/lis_frontier.db.new
mv data/lis_frontier.db.new data/lis_frontier.db
```

正确结果应为 `quick_check = ok`、`papers = 6709`。如果服务器已有正式数据库，先按第 9 节备份并停止三个服务，再执行替换。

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

曾在聊天、截图或日志中出现过的 Key必须先撤销并重新生成。不要把真实值写入 Git、命令历史、宝塔截图或前端环境变量。

执行迁移并核对数据库：

```bash
cd /www/wwwroot/lis.624work.club/app/backend
set -a; source ../.env; set +a
/www/wwwroot/lis.624work.club/venv/bin/alembic upgrade head
/www/wwwroot/lis.624work.club/venv/bin/alembic current
sqlite3 /www/wwwroot/lis.624work.club/data/lis_frontier.db 'SELECT enrichment_status,count(*) FROM papers GROUP BY enrichment_status;'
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
systemctl daemon-reload
systemctl enable --now lis-frontier-api
systemctl enable --now lis-frontier-worker lis-frontier-enricher
systemctl status lis-frontier-api lis-frontier-worker lis-frontier-enricher --no-pager
```

- `lis-frontier-api`：仅监听 `127.0.0.1:8000`。
- `lis-frontier-worker`：每天 06:30 抓取最近 14 天，随后重新排队最近 180 天缺摘要/必需译文的记录。
- `lis-frontier-enricher`：持续消费 `pending/processing`；队列为空时休眠，不退出。

SQLite 已启用 WAL、外键、`synchronous=NORMAL` 和 30 秒忙等待。只运行一个 Worker 和一个 Enricher，不要在宝塔计划任务中再重复启动同类常驻进程。

## 7. 宝塔 Nginx 与 Basic Auth

在宝塔“网站 → lis.624work.club → 配置文件”中保留面板生成的 SSL 配置，并在同一个 `server {}` 中设置：

```nginx
root /www/wwwroot/lis.624work.club/app/frontend/out;
index index.html;

auth_basic "LIS Frontier";
auth_basic_user_file /www/server/pass/lis-frontier.htpasswd;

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

创建多个独立账号：

```bash
mkdir -p /www/server/pass
htpasswd -c /www/server/pass/lis-frontier.htpasswd 成员1
htpasswd /www/server/pass/lis-frontier.htpasswd 成员2
chown root:www /www/server/pass/lis-frontier.htpasswd
chmod 640 /www/server/pass/lis-frontier.htpasswd
/www/server/nginx/sbin/nginx -t
/www/server/nginx/sbin/nginx -s reload
```

服务器安全组只开放 22、80、443；不要开放 8000 或 SQLite 数据文件所在目录。

## 8. 上线验收

```bash
curl -I https://lis.624work.club/
curl -u '成员1:密码' https://lis.624work.club/api/v1/health
curl -u '成员1:密码' https://lis.624work.club/api/v1/stats
curl -u '成员1:密码' https://lis.624work.club/api/v1/runs/latest
journalctl -u lis-frontier-worker -u lis-frontier-enricher --since today --no-pager
```

未认证访问应返回 `401`；认证后健康状态为 `ok`、文献数为 `6709`。再检查首页、详情页、中英文、筛选、移动端和 DOI 链接。

## 9. 宝塔计划任务备份

给脚本执行权限：

```bash
chmod +x /www/wwwroot/lis.624work.club/app/infra/scripts/backup-sqlite.sh
mkdir -p /www/backup/lis-frontier
chown -R www:www /www/backup/lis-frontier
```

在宝塔“计划任务”中新建 Shell 脚本，每天 02:30 执行：

```bash
SQLITE_DB_PATH=/www/wwwroot/lis.624work.club/data/lis_frontier.db \
SQLITE_BACKUP_DIR=/www/backup/lis-frontier \
/www/wwwroot/lis.624work.club/app/infra/scripts/backup-sqlite.sh
```

脚本使用 SQLite 在线 `.backup`，执行 `quick_check` 后压缩；保留 7 天日备份和 28 天周备份。仍应定期从宝塔下载周备份到个人电脑，因为服务器整盘故障会同时损坏站点和本机备份。

恢复时先停止写入服务：

```bash
systemctl stop lis-frontier-worker lis-frontier-enricher lis-frontier-api
gzip -dc /www/backup/lis-frontier/daily/具体文件.db.gz > /tmp/lis_frontier.restore.db
sqlite3 /tmp/lis_frontier.restore.db 'PRAGMA quick_check; SELECT count(*) FROM papers;'
chown www:www /tmp/lis_frontier.restore.db
chmod 640 /tmp/lis_frontier.restore.db
mv /tmp/lis_frontier.restore.db /www/wwwroot/lis.624work.club/data/lis_frontier.db
systemctl start lis-frontier-api lis-frontier-worker lis-frontier-enricher
```

## 10. 后续代码更新

先执行一次备份，再更新：

```bash
cd /www/wwwroot/lis.624work.club/app
git pull --ff-only origin main
/www/wwwroot/lis.624work.club/venv/bin/python -m pip install -e backend
cd backend && set -a && source ../.env && set +a && ../../venv/bin/alembic upgrade head
cd ../frontend && npm ci && NEXT_PUBLIC_API_BASE_URL=/api/v1 npm run build
systemctl restart lis-frontier-api lis-frontier-worker lis-frontier-enricher
/www/server/nginx/sbin/nginx -t && /www/server/nginx/sbin/nginx -s reload
```

数据库位于仓库外的 `data/`，因此 `git pull`、前端重建和服务重启都不会删除文献。不要把数据文件放进 Git，也不要在未备份时覆盖它。
