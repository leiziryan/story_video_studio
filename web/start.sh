#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "${1:-}" == "--setup" ]]; then
  command -v npm >/dev/null || { echo "请先安装 Node.js 22.12+ 与 npm"; exit 1; }
  if [[ ! -x .venv/bin/python ]]; then
    "${PYTHON:-python3}" -m venv .venv
  fi
  .venv/bin/python -m pip install -r web/requirements.txt
  (cd web/frontend && npm ci && npm run build)
fi
if [[ ! -x .venv/bin/python || ! -f web/frontend/dist/index.html ]]; then
  echo '首次使用请执行 bash web/start.sh --setup'
  exit 1
fi
export PATH="$PWD/.venv/bin:$PATH"
echo '浏览器打开 http://127.0.0.1:8000 ，按 Ctrl+C 停止'
exec .venv/bin/python scripts/yovoice_auth.py web
