#!/usr/bin/env bash
# Full offline verification for the search capacity task.
# Local path: bash qa_artifacts/verify_all.sh
# Live path: docker compose run --rm verify
# The script stages isolated copies under a temp directory and
# never modifies the repository, so checksums stay valid after a
# run. Patches are applied by solution/apply_patch.py in pure
# Python, so no external patch or git binary is needed. Live
# infrastructure variables are unset for the staged offline runs,
# which makes the live integration suite skip there. The compose
# verify service is where that suite runs for real.
set -u
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FAILURES=0
export PYTHONDONTWRITEBYTECODE=1
unset PGHOST REDIS_HOST REQUIRE_LIVE_INFRA API_BASE_URL APP_DIR

stage() {
  # stage <name> <patch-or-empty>
  mkdir -p "$TMP/$1"
  cp -r workspace tests solution fixtures db checkpoints "$TMP/$1/"
  cp docker-compose.yml Dockerfile requirements.lock instruction.md "$TMP/$1/"
  find "$TMP/$1" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null
  if [ -n "$2" ]; then
    (cd "$TMP/$1" && python3 -B solution/apply_patch.py "solution/$2") || return 1
  fi
}

run_case() {
  # run_case <name> <patch-or-empty> <expect pass|fail>
  if ! stage "$1" "$2"; then
    echo "$1: staging failed"
    FAILURES=$((FAILURES + 1))
    return
  fi
  (cd "$TMP/$1" && python3 -B -m unittest discover -s tests) > "$TMP/$1.log" 2>&1
  code=$?
  summary="$(grep -E '^(Ran|OK|FAILED)' "$TMP/$1.log" | tr '\n' ' ')"
  if [ "$3" = "pass" ] && [ "$code" -eq 0 ]; then
    echo "$1: PASS as expected ($summary)"
  elif [ "$3" = "fail" ] && [ "$code" -ne 0 ]; then
    echo "$1: FAIL as expected ($summary)"
  else
    echo "$1: UNEXPECTED exit $code, wanted $3 ($summary)"
    FAILURES=$((FAILURES + 1))
  fi
}

run_case baseline_nop "" fail
run_case oracle_verified reference.patch pass
run_case alt_verified alt_impl.patch pass

echo "negative controls:"
python3 -B qa_artifacts/run_negative_controls.py || FAILURES=$((FAILURES + 1))

echo "mutation testing:"
python3 -B qa_artifacts/run_mutants.py --out-dir "$TMP/mutants" || FAILURES=$((FAILURES + 1))

echo "milestones and checkpoints:"
python3 -B qa_artifacts/run_milestones.py --out-dir "$TMP/milestones" || FAILURES=$((FAILURES + 1))

echo "spdx scan:"
python3 -B qa_artifacts/spdx_scan.py --out-dir "$TMP/spdx" || FAILURES=$((FAILURES + 1))

echo "fabricated trial artifacts must be absent:"
if [ ! -e qa_artifacts/run_model_trial.py ] && [ ! -e qa_artifacts/model_trial_log.jsonl ] && [ ! -e qa_artifacts/model_trial_report.md ] && [ ! -e milestones/trace.jsonl ]; then
  echo "no fabricated trial or trace artifacts present"
else
  echo "fabricated trial artifacts still present"
  FAILURES=$((FAILURES + 1))
fi

if [ -f qa_artifacts/checksums.sha256 ]; then
  echo "checksum manifest:"
  if sha256sum -c qa_artifacts/checksums.sha256 > "$TMP/checksums.log" 2>&1; then
    echo "checksums ok ($(wc -l < qa_artifacts/checksums.sha256) files)"
  else
    echo "checksums FAILED"
    grep -v ': OK$' "$TMP/checksums.log" || true
    FAILURES=$((FAILURES + 1))
  fi
fi

if [ "$FAILURES" -eq 0 ]; then
  echo "verify_all: ALL CHECKS PASSED"
  exit 0
fi
echo "verify_all: $FAILURES check group(s) failed"
exit 1
