#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
    echo "錯誤：找不到 python3（請先安裝 Python 3.8 以上版本）。" >&2
    exit 1
fi
exec python3 "$SCRIPT_DIR/scripts/patcher.py" uninstall "$@"
