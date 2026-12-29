#!/usr/bin/env bash
# Apply the reference implementation to the starter workspace.
# Idempotent: running it twice leaves the workspace unchanged.
set -eu
cd "$(dirname "$0")/.."
if python3 solution/apply_patch.py --check-applied solution/reference.patch >/dev/null 2>&1; then
  echo "reference already applied"
else
  python3 solution/apply_patch.py solution/reference.patch
fi
python3 -c "import sys; sys.path.insert(0, 'workspace'); import searchcap; print('searchcap reference ready')"
