#!/usr/bin/env bash
# Cổng chất lượng local. Chạy trước khi báo DONE.
set -e
cd "$(dirname "$0")/.."
export AI_PROVIDER=offline DATA_DIR="$(mktemp -d)"

if [ -f ".venv/bin/python" ]; then
  PYTHON=".venv/bin/python"
else
  PYTHON="python3"
fi

$PYTHON -m compileall -q backend
if [ -d tests/backend ]; then
  $PYTHON -m pytest tests/backend -q
else
  echo "(chưa có tests/backend)"
fi
echo "CHECK OK"
