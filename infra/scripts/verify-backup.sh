#!/usr/bin/env bash
# 严格模式让建库、恢复或查询中的任一失败立即中止，避免把不可恢复的备份误判为通过。
set -euo pipefail

# 第一个位置参数是待验证 custom dump；验证库使用固定隔离名称，绝不直接恢复到生产库。
backup_file="${1:-}"
verify_db="lis_frontier_restore_check"
if [[ -z "${backup_file}" || ! -f "${backup_file}" ]]; then
  echo "Usage: verify-backup.sh /backups/daily/file.dump" >&2
  exit 1
fi
# 双重保护：若部署误把生产库命名为验证库，立即退出，禁止后续 dropdb。
if [[ "${PGDATABASE}" == "${verify_db}" ]]; then
  echo "Production database name must not equal ${verify_db}" >&2
  exit 1
fi

# 清除上次异常中断遗留的验证库，再创建空库，保证本次恢复结果不受旧数据污染。
dropdb --host "${PGHOST}" --username "${PGUSER}" --if-exists "${verify_db}"
createdb --host "${PGHOST}" --username "${PGUSER}" "${verify_db}"
# --exit-on-error 要求任一 SQL 恢复错误即失败；随后读取 papers 数量验证核心业务表可查询。
pg_restore --host "${PGHOST}" --username "${PGUSER}" --dbname "${verify_db}" --exit-on-error "${backup_file}"
psql --host "${PGHOST}" --username "${PGUSER}" --dbname "${verify_db}" --command 'SELECT count(*) AS restored_papers FROM papers;'
# 仅在恢复与查询均成功后删除临时验证库；生产数据库从始至终不参与写入。
dropdb --host "${PGHOST}" --username "${PGUSER}" "${verify_db}"
echo "Restore verification passed"
