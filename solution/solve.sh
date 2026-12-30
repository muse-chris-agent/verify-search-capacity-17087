#!/usr/bin/env bash
# Apply a shipped implementation to the starter workspace.
# Usage: bash solution/solve.sh [target-root]
# ALT=1 selects the alternative implementation instead of the
# reference. Idempotent: running it twice leaves the tree as is.
# Patches are applied by apply_patch.py in pure Python, so no
# external patch or git binary is needed.
set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="${1:-$SCRIPT_DIR/..}"
PATCH="reference.patch"
if [ "${ALT:-0}" = "1" ]; then
  PATCH="alt_impl.patch"
fi
if python3 "$SCRIPT_DIR/apply_patch.py" --root "$ROOT" --check-applied "$SCRIPT_DIR/$PATCH" >/dev/null 2>&1; then
  echo "$PATCH already applied"
else
  python3 "$SCRIPT_DIR/apply_patch.py" --root "$ROOT" "$SCRIPT_DIR/$PATCH"
  echo "$PATCH applied"
fi
ROOT="$ROOT" python3 -c "import os, sys; sys.path.insert(0, os.path.join(os.environ['ROOT'], 'workspace')); import searchcap; print('searchcap ready')"
