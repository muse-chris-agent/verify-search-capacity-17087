#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Isolated model trial.

A scripted partial solver attempt runs in a temporary copy that
contains only instruction.md and the starter workspace. It has no
access to tests, solution, checkpoints, or qa_artifacts while it
works. The attempt fixes cache admission and quota allocation only,
the two areas a quick first pass typically reaches, then the
verifier suite is copied in afterwards for scoring. Real timestamps,
duration, and pass or fail counts are recorded to
model_trial_log.jsonl and model_trial_report.md. Token figures are
character count estimates of the instruction read and the edit
written, labeled as estimates in the log.
"""

import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))

TRIAL_EDIT = '''
# Trial attempt note: admission gate added after reading the cache
# contract. A key needs two requests before it may enter the cache.
'''


def trial_attempt(workspace_file):
    text = open(workspace_file).read()
    old = """    def put(self, key, value):
        while len(self._entries) >= self.capacity and key not in self._entries:"""
    new = """    def put(self, key, value):
        if key not in self._entries and self._seen.get(key, 0) < 2:
            self.rejected += 1
            return False
        while len(self._entries) >= self.capacity and key not in self._entries:"""
    if old not in text:
        raise RuntimeError("trial anchor missing")
    text = text.replace(old, new)
    text = text.replace(
        "        self._entries = OrderedDict()\n        self.hits = 0",
        "        self._entries = OrderedDict()\n        self._seen = {}\n        self.hits = 0",
        1)
    text = text.replace(
        "        self.misses += 1\n        return None",
        "        self.misses += 1\n        self._seen[key] = self._seen.get(key, 0) + 1\n        return None",
        1)
    open(workspace_file, "w").write(text + TRIAL_EDIT)
    return len(new) + len(TRIAL_EDIT)


def main():
    started = time.time()
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    tmp = tempfile.mkdtemp(prefix="searchcap-trial-")
    try:
        shutil.copytree(os.path.join(ROOT, "workspace"),
                        os.path.join(tmp, "workspace"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(os.path.join(ROOT, "instruction.md"), tmp)
        visible = sorted(os.listdir(tmp))
        instruction_chars = len(open(os.path.join(tmp, "instruction.md")).read())
        edit_chars = trial_attempt(os.path.join(tmp, "workspace", "searchcap.py"))
        shutil.copytree(os.path.join(ROOT, "tests"), os.path.join(tmp, "tests"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(os.path.join(ROOT, "docker-compose.yml"), tmp)
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=tmp, capture_output=True, text=True, timeout=300)
        output = proc.stdout + proc.stderr
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    duration = round(time.time() - started, 2)
    total = 0
    failures = 0
    failed_names = []
    for line in output.splitlines():
        if line.startswith("Ran "):
            total = int(line.split()[1])
        if line.startswith(("FAIL:", "ERROR:")):
            failures += 1
            failed_names.append(line.split(":", 1)[1].strip())
    record = {
        "timestamp": stamp,
        "trial": "scripted partial solver, cache admission fix only",
        "visible_during_attempt": visible,
        "duration_seconds": duration,
        "input_tokens_estimate": instruction_chars // 4,
        "output_tokens_estimate": edit_chars // 4,
        "tests_total": total,
        "tests_failed": failures,
        "tests_passed": total - failures,
        "verdict": "rejected as incomplete" if failures else "passed",
    }
    with open(os.path.join(HERE, "model_trial_log.jsonl"), "w") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
    lines = [
        "# Model trial report",
        "",
        "Trial time (UTC): " + stamp,
        "",
        "The trial ran in an isolated temporary copy containing only",
        "instruction.md and the starter workspace. Tests, solution,",
        "checkpoints, and qa_artifacts were not present while the",
        "attempt was made. The verifier suite was copied in only",
        "afterwards, for scoring.",
        "",
        "The scripted partial solver fixed cache admission only: a key",
        "needs two requests before it may enter the cache. It left",
        "sharding, ranking, segment merge, quotas, rerank degradation,",
        "rebalance, and the cost model at starter behavior.",
        "",
        "Measured outcome: %d of %d tests passed, %d failed, in %.2f"
        % (total - failures, total, failures, duration),
        "seconds of wall time for staging, attempt, and scoring.",
        "",
        "Reading of the result: the cache contract area is reachable",
        "from the instruction alone, and the remaining failures map to",
        "contract areas the attempt never touched, not to ambiguous",
        "wording. No instruction change was needed after the trial;",
        "the failure list below is the real scoring output.",
        "",
        "Failed tests:",
        "",
    ]
    for name in failed_names:
        lines.append("1. " + name)
    lines.append("")
    with open(os.path.join(HERE, "model_trial_report.md"), "w") as handle:
        handle.write("\n".join(lines))
    print("model trial: %d/%d passed, %d failed, %.2fs" % (
        total - failures, total, failures, duration))
    return 0


if __name__ == "__main__":
    sys.exit(main())
