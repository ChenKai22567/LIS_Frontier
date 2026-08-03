# 运维与恢复

## 自动任务

- 02:30：Backup 容器执行 PostgreSQL 自定义格式备份。
- 06:30：Worker 抓取最近 14 天，随后把最近 180 天内缺摘要或缺必需译文的记录重新加入补全队列。
- 持续运行：Enricher 按批处理 `pending/processing` 记录，外部 API 失败不会回滚 Crossref 主数据。

Worker 与 Enricher 各自使用 PostgreSQL advisory lock，避免同类任务并发。容器设置为 `restart: unless-stopped`，服务器重启后会继续队列。

## 日常检查

```bash
docker compose ps
docker compose logs --since=24h worker enricher backup
curl -u '用户名:密码' https://lis.624work.club/api/v1/runs/latest
df -h
docker system df
```

重点关注：最近任务是否 `success`、46 种期刊是否全部成功、`requeued_for_enrichment` 是否异常升高、是否截断、429 数量、Enricher 是否持续提交、备份目录是否有当天文件、磁盘剩余空间是否充足。

日志不得包含完整请求 URL 中的认证参数。应用将 `httpx/httpcore` 请求日志提高到 WARNING，并对 `api_key`、`token`、`Bearer` 以及当前配置的密钥值再次过滤。

## 手工采集与补全

```bash
# 最近 14 天
docker compose run --rm worker python -m app.worker --once

# 指定闭区间
docker compose run --rm worker python -m app.worker --from-date 2026-07-01 --to-date 2026-08-02

# 处理一批或排空积压
docker compose run --rm enricher python -m app.enricher --once
docker compose run --rm enricher python -m app.enricher --drain
```

相同窗口可以安全重跑：DOI 或无 DOI 指纹命中时更新/判重，不产生第二条文献。手工执行采集也会触发 180 天缺失项扫描；已经处于 `pending/processing` 的记录不会重复排队或重复计数。手工 `--once`、指定日期与 `--backfill` 分别记录为人工/回溯批次，不会覆盖首页显示的最后一次成功自动采集时间。

## 备份策略

`backups/daily` 保留 7 天，`backups/weekly` 保留 28 天。两者都在服务器同一磁盘上，因此只能覆盖误操作、容器故障和局部数据库损坏，不能覆盖整盘损坏。

生成加密下载包：

```bash
docker compose exec backup /scripts/export-backup.sh
ls -lh backups/export
```

把 `.aes256` 文件下载到个人电脑后，再从服务器删除过期导出包。不要下载未加密 `.dump` 到不受控设备。

## 每月恢复演练

```bash
latest=$(find backups/daily -name 'lis-frontier-*.dump' -type f | sort | tail -n 1)
docker compose exec backup /scripts/verify-backup.sh "/backups/daily/$(basename "$latest")"
```

脚本创建临时数据库 `lis_frontier_restore_check`、执行 `pg_restore --exit-on-error`、统计文献数，最后删除临时库。把日期、文件名、恢复条数和结果记录在团队运维日志中。

## 常见故障

### Crossref 失败或 429

确认 `CROSSREF_MAILTO` 有效并检查错误摘要。客户端已经使用游标分页、退避与限速统计；不要通过增加并发绕过服务限制。

### OpenAlex/DeepSeek 失败

Crossref 文献仍会保留为 `pending/processing`。检查 Key 是否已轮换、额度、Base URL 和模型名，修复后重启 `enricher` 即可续跑。

### Key 暴露

先在提供方控制台撤销，再生成新 Key并更新服务器 `.env`；执行 `docker compose up -d --force-recreate worker enricher api`，随后检查日志与 Git 历史。仅从日志中删除字符串不能恢复安全性。

### 数据库不可用

先保留故障现场与最新备份，不执行 `down -v`。检查 `postgres` 日志和磁盘；若需要恢复，启动全新 PostgreSQL 实例并从最近一次通过验证的 `.dump` 恢复。
