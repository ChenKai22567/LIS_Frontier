#!/usr/bin/env bash
set -euo pipefail

database_path="${SQLITE_DB_PATH:?SQLITE_DB_PATH is required}"
backup_root="${SQLITE_BACKUP_DIR:-/www/backup/lis-frontier}"
timestamp="$(date '+%Y%m%d-%H%M%S')"
daily_dir="${backup_root}/daily"
weekly_dir="${backup_root}/weekly"
temporary="${daily_dir}/.lis-frontier-${timestamp}.db"
daily_file="${daily_dir}/lis-frontier-${timestamp}.db.gz"

mkdir -p "${daily_dir}" "${weekly_dir}"
sqlite3 "${database_path}" ".timeout 30000" ".backup '${temporary}'"
integrity="$(sqlite3 "${temporary}" 'PRAGMA quick_check;')"
if [[ "${integrity}" != "ok" ]]; then
  rm -f "${temporary}"
  echo "SQLite backup integrity check failed: ${integrity}" >&2
  exit 1
fi
gzip -9 "${temporary}"
mv "${temporary}.gz" "${daily_file}"
chmod 600 "${daily_file}"

if [[ "$(date '+%u')" == "7" ]]; then
  cp -p "${daily_file}" "${weekly_dir}/$(basename "${daily_file}")"
fi

find "${daily_dir}" -maxdepth 1 -type f -name 'lis-frontier-*.db.gz' -mtime +7 -delete
find "${weekly_dir}" -maxdepth 1 -type f -name 'lis-frontier-*.db.gz' -mtime +28 -delete
echo "SQLite backup created: ${daily_file}"
