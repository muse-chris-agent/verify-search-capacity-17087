#!/bin/sh
set -eu
export PYTHONDONTWRITEBYTECODE=1
ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
OUT_DIR=""
if [ "${1:-}" = "--out-dir" ]; then
  OUT_DIR=${2:?missing out dir}
  mkdir -p "$OUT_DIR"
  LOG="$OUT_DIR/m3.log"
else
  LOG=$(mktemp)
  trap 'rm -f "$LOG"' EXIT
fi
cd "$ROOT"
if python3 -B "checkpoints/m3/check_m3.py" > "$LOG" 2>&1; then
  cat "$LOG"
  echo "checkpoint m3 pass"
  exit 0
else
  code=$?
  cat "$LOG"
  echo "checkpoint m3 fail exit=$code"
  exit 1
fi
