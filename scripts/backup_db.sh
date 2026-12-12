#!/usr/bin/env bash
set -euo pipefail

DB_PATH="${1:-data/invoices.db}"
BACKUP_DIR="${2:-data/backups}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"

mkdir -p "$BACKUP_DIR"
DEST="${BACKUP_DIR}/invoices_${TIMESTAMP}.db"

sqlite3 "$DB_PATH" ".backup '${DEST}'"
echo "Backup created: ${DEST}"
