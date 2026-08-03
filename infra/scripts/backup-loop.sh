#!/usr/bin/env bash
# 严格模式：任一命令失败、读取未定义变量或管道中间命令失败时立即退出，
# 避免在备份不完整的情况下继续复制、清理旧文件并误报成功。
set -euo pipefail

# 预先创建日备份、周备份与手工导出目录；-p 使容器重启后的重复执行保持幂等。
mkdir -p /backups/daily /backups/weekly /backups/export

run_backup() {
  # 时间戳精确到秒，既便于按文件名排序，也避免正常调度下覆盖既有备份。
  stamp="$(date +%Y%m%d-%H%M%S)"
  output="/backups/daily/lis-frontier-${stamp}.dump"
  # 使用 PostgreSQL custom 格式，保留 pg_restore 的选择性恢复与校验能力；
  # pg_dump 失败会由严格模式终止本轮，后续周备份与清理均不会执行。
  pg_dump --host "${PGHOST}" --username "${PGUSER}" --dbname "${PGDATABASE}" --format custom --file "${output}"
  # 周日把本次已成功生成的日备份复制为周备份，形成更长的恢复时间窗口。
  if [[ "$(date +%u)" == "7" ]]; then
    cp "${output}" "/backups/weekly/lis-frontier-${stamp}.dump"
  fi
  # 仅删除命名规则匹配且超过保留期的普通文件，避免清理目录外或无关文件：
  # 日备份保留 7 天，周备份保留 28 天（约 4 周）。
  find /backups/daily -maxdepth 1 -type f -name 'lis-frontier-*.dump' -mtime +7 -delete
  find /backups/weekly -maxdepth 1 -type f -name 'lis-frontier-*.dump' -mtime +28 -delete
  echo "Backup completed: ${output}"
}

# 默认等待下一次定时点；显式开启时容器启动后先立即生成一份备份。
if [[ "${BACKUP_ON_STARTUP:-false}" == "true" ]]; then
  run_backup
fi

# 常驻循环每天计算下一次 02:30：若今日时间点已过，则调度到明日，避免负数 sleep。
while true; do
  now="$(date +%s)"
  target="$(date -d 'today 02:30' +%s)"
  if (( target <= now )); then target="$(date -d 'tomorrow 02:30' +%s)"; fi
  sleep "$((target - now))"
  run_backup
done
