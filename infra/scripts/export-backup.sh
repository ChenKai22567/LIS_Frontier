#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${BACKUP_PASSPHRASE:-}" ]]; then
  echo "BACKUP_PASSPHRASE is required" >&2
  exit 1
fi

latest="$(find /backups/daily -maxdepth 1 -type f -name 'lis-frontier-*.dump' -print | sort | tail -n 1)"
if [[ -z "${latest}" ]]; then
  echo "No daily backup found" >&2
  exit 1
fi

output="/backups/export/$(basename "${latest}").aes256"
openssl enc -aes-256-cbc -salt -pbkdf2 -iter 200000 -in "${latest}" -out "${output}" -pass env:BACKUP_PASSPHRASE
echo "Encrypted export created: ${output}"
