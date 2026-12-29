#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Negative controls: partial or cheating variants must be rejected.

Each control starts from the reference implementation and breaks one
contract area the way a shortcut submission would. The verifier suite
must fail every control. Exit code 0 means all controls rejected.
"""

import importlib.util, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def _apply_patch(patch_name, tmp):
    # Pure Python unified diff applier: python:3.12-slim has no
    # external patch or git binary.
    spec = importlib.util.spec_from_file_location(
        "apply_patch", os.path.join(ROOT, "solution", "apply_patch.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.apply_patch(os.path.join(tmp, "solution", patch_name), root=tmp)

def stage(patch_name=None):
    tmp = tempfile.mkdtemp(prefix="searchcap-qa-")
    for name in ("workspace", "tests", "solution"):
        shutil.copytree(os.path.join(ROOT, name), os.path.join(tmp, name),
                        ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(ROOT, "docker-compose.yml"), tmp)
    if patch_name:
        _apply_patch(patch_name, tmp)
    return tmp

def run_suite(tmp):
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=tmp, capture_output=True, text=True, timeout=300)
    output = proc.stdout + proc.stderr
    failed = []
    for line in output.splitlines():
        if line.startswith(("FAIL:", "ERROR:")):
            failed.append(line.split(":", 1)[1].strip())
    return proc.returncode, failed, output

def sabotage(tmp, replacements):
    path = os.path.join(tmp, "workspace", "searchcap.py")
    text = open(path).read()
    for old, new in replacements:
        if text.count(old) != 1:
            raise RuntimeError("sabotage anchor not unique: " + old[:60])
        text = text.replace(old, new)
    open(path, "w").write(text)

CONTROLS = [
    ("cache_fix_only_partial", [
        ("if work[hi] - work[lo] <= 1:", "if work[hi] - work[lo] <= 1000:"),
        ('"degraded": bool(missing),', '"degraded": False,'),
    ]),
    ("silent_rerank_degradation", [
        ('"degraded": bool(missing),', '"degraded": False,'),
        ('trace = ["missing_feature:" + name for name in missing]', "trace = []"),
    ]),
    ("admit_all_cache", [
        ("if self._seen[key] < self.hot_threshold:", "if False:"),
    ]),
    ("quota_underallocation", [
        ("    remaining = total_budget\n    for name in active:",
         "    remaining = total_budget // 2\n    for name in active:"),
    ]),
    ("ranking_ignores_score", [
        ("ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))",
         "ranked = sorted(scores.items(), key=lambda kv: (kv[1], kv[0]))"),
    ]),
]

def main():
    rejected = 0
    for name, replacements in CONTROLS:
        tmp = stage("reference.patch")
        try:
            sabotage(tmp, replacements)
            code, failed, _ = run_suite(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        status = "REJECTED" if code != 0 else "ACCEPTED (bad)"
        if code != 0:
            rejected += 1
        print("%s: %s, %d failing tests, first: %s" % (
            name, status, len(failed), failed[0] if failed else "none"))
    print("negative controls rejected: %d/%d" % (rejected, len(CONTROLS)))
    return 0 if rejected == len(CONTROLS) else 1

if __name__ == "__main__":
    sys.exit(main())
