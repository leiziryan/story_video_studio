#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo '请先运行 bash web/start.sh --setup 创建项目环境。' >&2
  exit 1
fi
export PATH="$PATH:$HOME/.yovoice/cli-bin"
exec .venv/bin/python scripts/yovoice_auth.py serve "$@"
