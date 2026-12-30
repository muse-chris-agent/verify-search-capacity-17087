#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Negative controls: partial variants must be rejected.

Each control starts from the reference implementation and breaks one
contract area the way a shortcut submission would. The verifier
suite must fail every control. Exit code 0 means all rejected.
"""

import argparse, importlib.util, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def _apply_patch(patch_name, tmp):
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
    for extra in ("docker-compose.yml", "Dockerfile",
                  "requirements.lock", "instruction.md"):
        shutil.copy(os.path.join(ROOT, extra), tmp)
    for extra_dir in ("fixtures", "db", "checkpoints"):
        shutil.copytree(os.path.join(ROOT, extra_dir),
                        os.path.join(tmp, extra_dir),
                        ignore=shutil.ignore_patterns("__pycache__"))
    if patch_name:
        _apply_patch(patch_name, tmp)
    return tmp

def run_suite(tmp):
    env = dict(os.environ)
    for name in ("PGHOST", "REDIS_HOST", "REQUIRE_LIVE_INFRA",
                  "API_BASE_URL", "APP_DIR"):
        env.pop(name, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover",
         "-s", "tests"],
        cwd=tmp, capture_output=True, text=True, timeout=300, env=env)
    output = proc.stdout + proc.stderr
    failed = []
    for line in output.splitlines():
        if line.startswith(("FAIL:", "ERROR:")):
            failed.append(line.split(":", 1)[1].strip())
    return proc.returncode, failed, output

def sabotage(tmp, replacements):
    workspace = os.path.join(tmp, "workspace")
    paths = [os.path.join(workspace, name)
             for name in sorted(os.listdir(workspace))
             if name.endswith(".py")]
    texts = {path: open(path).read() for path in paths}
    for old, new in replacements:
        hits = [path for path in paths if old in texts[path]]
        total = sum(texts[path].count(old) for path in paths)
        if total != 1:
            raise RuntimeError("sabotage anchor not unique: " + old[:60])
        path = hits[0]
        texts[path] = texts[path].replace(old, new)
    for path in paths:
        open(path, "w").write(texts[path])

CONTROLS = [('single_shard_only', [('_record_document(shards[shard_for(doc_id, count)], doc)', '_record_document(shards[0], doc)')]), ('plain_lru_cache', [('if self._counts.get(key, 0) < self.hot_threshold + 1:', 'if False:'), ('victim = min(\n            self._entries,\n            key=lambda resident: self._counts.get(resident, 0))', 'victim = next(iter(self._entries))'), ('if self._counts.get(victim, 0) > self._counts.get(key, 0):', 'if False:')]), ('equal_quotas_only', [('name: target * cleaned[name] / total_demand', 'name: target / len(quotas)')]), ('silent_rerank', [('"degraded": bool(missing),', '"degraded": False,'), ('"trace": ["missing_feature:" + name for name in missing],', '"trace": [],')]), ('no_rebalance_moves', [('    targets = balanced_targets(values)', '    return []')]), ('flat_cost_model', [('"doc_fetch": 11,', '"doc_fetch": 1,'), ('"cache_miss": 13,', '"cache_miss": 1,')])]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()
    rejected = 0
    lines = []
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
        line = "%s: %s, %d failing tests, first: %s" % (
            name, status, len(failed), failed[0] if failed else "none")
        lines.append(line)
        print(line)
    print("negative controls rejected: %d/%d" % (rejected, len(CONTROLS)))
    if args.out_dir:
        os.makedirs(args.out_dir, exist_ok=True)
        with open(os.path.join(args.out_dir, "negative_rejects.log"),
                  "w") as handle:
            handle.write("\n".join(lines) + "\n")
    return 0 if rejected == len(CONTROLS) else 1

if __name__ == "__main__":
    sys.exit(main())
