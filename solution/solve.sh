#!/usr/bin/env bash
# Apply the reference implementation to the starter workspace.
# Idempotent: running it twice leaves the workspace unchanged.
set -eu
cd "$(dirname "$0")/.."
if patch -p1 -R --dry-run -s -i solution/reference.patch >/dev/null 2>&1; then
  echo "reference already applied"
else
  patch -p1 -i solution/reference.patch
fi
python3 -c "import sys; sys.path.insert(0, 'workspace'); import searchcap; print('searchcap reference ready')"
