#!/usr/bin/env bash
set -euo pipefail

backup_file="${1:-}"
verify_db="lis_frontier_restore_check"
if [[ -z "${backup_file}" || ! -f "${backup_file}" ]]; then
  echo "Usage: verify-backup.sh /backups/daily/file.dump" >&2
  exit 1
fi
if [[ "${PGDATABASE}" == "${verify_db}" ]]; then
  echo "Production database name must not equal ${verify_db}" >&2
  exit 1
fi

dropdb --host "${PGHOST}" --username "${PGUSER}" --if-exists "${verify_db}"
createdb --host "${PGHOST}" --username "${PGUSER}" "${verify_db}"
pg_restore --host "${PGHOST}" --username "${PGUSER}" --dbname "${verify_db}" --exit-on-error "${backup_file}"
psql --host "${PGHOST}" --username "${PGUSER}" --dbname "${verify_db}" --command 'SELECT count(*) AS restored_papers FROM papers;'
dropdb --host "${PGHOST}" --username "${PGUSER}" "${verify_db}"
echo "Restore verification passed"
