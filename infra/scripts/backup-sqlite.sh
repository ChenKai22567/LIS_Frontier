#!/usr/bin/env bash
# 严格模式确保变量缺失、SQLite/压缩/移动失败或管道异常时立即停止，
# 防止不完整文件被当成有效备份进入保留与恢复流程。
set -euo pipefail

# 数据库路径必须显式提供；备份根目录则允许部署环境覆盖，并给出服务器默认值。
database_path="${SQLITE_DB_PATH:?SQLITE_DB_PATH is required}"
backup_root="${SQLITE_BACKUP_DIR:-/www/backup/lis-frontier}"
# 文件名采用可按字典序排列的本地时间戳，日备份与周备份共享同一恢复点标识。
timestamp="$(date '+%Y%m%d-%H%M%S')"
daily_dir="${backup_root}/daily"
weekly_dir="${backup_root}/weekly"
# 先写入隐藏临时文件，校验与压缩成功后才发布为正式文件，避免消费者读到半成品。
temporary="${daily_dir}/.lis-frontier-${timestamp}.db"
daily_file="${daily_dir}/lis-frontier-${timestamp}.db.gz"

# -p 允许定时任务重复运行，并兼容全新服务器首次部署。
mkdir -p "${daily_dir}" "${weekly_dir}"
# SQLite 在线备份 API 会生成事务一致快照；30 秒 busy timeout 给短暂写锁留出释放时间。
sqlite3 "${database_path}" ".timeout 30000" ".backup '${temporary}'"
# 在压缩前对独立快照做快速完整性检查，只有唯一结果 ok 才允许继续发布。
integrity="$(sqlite3 "${temporary}" 'PRAGMA quick_check;')"
if [[ "${integrity}" != "ok" ]]; then
  # 校验失败只清除本轮临时快照，保留所有既有可恢复备份，并向标准错误报告原因。
  rm -f "${temporary}"
  echo "SQLite backup integrity check failed: ${integrity}" >&2
  exit 1
fi
# 先压缩隐藏临时文件，再在同一日备份目录内改名；同文件系统 mv 使正式文件原子可见。
gzip -9 "${temporary}"
mv "${temporary}.gz" "${daily_file}"
# 备份可能包含文献与运行元数据，仅允许文件所有者读写。
chmod 600 "${daily_file}"

# 每周日复用已校验、已压缩的日备份生成周副本，并保留原权限与时间属性。
if [[ "$(date '+%u')" == "7" ]]; then
  cp -p "${daily_file}" "${weekly_dir}/$(basename "${daily_file}")"
fi

# 清理范围被目录深度、文件类型与固定前缀共同约束：日备份 7 天，周备份 28 天。
# 清理安排在正式文件发布后，因此本轮失败不会缩短已有恢复窗口。
find "${daily_dir}" -maxdepth 1 -type f -name 'lis-frontier-*.db.gz' -mtime +7 -delete
find "${weekly_dir}" -maxdepth 1 -type f -name 'lis-frontier-*.db.gz' -mtime +28 -delete
echo "SQLite backup created: ${daily_file}"
