#!/usr/bin/env bash
# 严格模式避免缺失变量、查找失败或加密失败后仍输出“导出成功”。
set -euo pipefail

# 加密口令只从环境变量读取，不作为命令行明文参数或写入生成文件名。
if [[ -z "${BACKUP_PASSPHRASE:-}" ]]; then
  echo "BACKUP_PASSPHRASE is required" >&2
  exit 1
fi

# 固定命名格式可以安全按字典序选择最新日备份；限制 maxdepth 防止误选子目录文件。
latest="$(find /backups/daily -maxdepth 1 -type f -name 'lis-frontier-*.dump' -print | sort | tail -n 1)"
if [[ -z "${latest}" ]]; then
  echo "No daily backup found" >&2
  exit 1
fi

output="/backups/export/$(basename "${latest}").aes256"
# PBKDF2 与独立随机 salt 提高口令派生强度；只有 openssl 完整成功后才报告导出路径。
openssl enc -aes-256-cbc -salt -pbkdf2 -iter 200000 -in "${latest}" -out "${output}" -pass env:BACKUP_PASSPHRASE
echo "Encrypted export created: ${output}"
