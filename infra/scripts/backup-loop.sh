#!/usr/bin/env bash
set -euo pipefail

mkdir -p /backups/daily /backups/weekly /backups/export

run_backup() {
  stamp="$(date +%Y%m%d-%H%M%S)"
  output="/backups/daily/lis-frontier-${stamp}.dump"
  pg_dump --host "${PGHOST}" --username "${PGUSER}" --dbname "${PGDATABASE}" --format custom --file "${output}"
  if [[ "$(date +%u)" == "7" ]]; then
    cp "${output}" "/backups/weekly/lis-frontier-${stamp}.dump"
  fi
  find /backups/daily -maxdepth 1 -type f -name 'lis-frontier-*.dump' -mtime +7 -delete
  find /backups/weekly -maxdepth 1 -type f -name 'lis-frontier-*.dump' -mtime +28 -delete
  echo "Backup completed: ${output}"
}

if [[ "${BACKUP_ON_STARTUP:-false}" == "true" ]]; then
  run_backup
fi

while true; do
  now="$(date +%s)"
  target="$(date -d 'today 02:30' +%s)"
  if (( target <= now )); then target="$(date -d 'tomorrow 02:30' +%s)"; fi
  sleep "$((target - now))"
  run_backup
done
