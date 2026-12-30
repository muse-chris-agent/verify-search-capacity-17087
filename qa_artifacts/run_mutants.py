#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Mutation testing of the verifier suite.

Each mutant is one semantic change to the reference implementation,
applied in an isolated copy. A mutant is detected when the behavior
suite fails against it. The report lands in mutation_report.json
next to this script, or in --out-dir when given. Exit code 0
requires a detection rate of at least 95 percent.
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

import json, time

MUTANTS = [('tokenize_drops_digits', 'TOKEN_RE = re.compile(r"[a-z0-9]+")', 'TOKEN_RE = re.compile(r"[a-z]+")'), ('single_shard_placement', 'return zlib.crc32(str(doc_id).encode("utf-8")) % count', 'return 0'), ('merge_keeps_tombstones', 'if str(doc_id) not in banned:', 'if True:'), ('merge_unsorted', 'term: sorted(ids)', 'term: list(reversed(sorted(ids)))'), ('snapshot_unsorted', 'found.update(dict(segment).get(str(term), ()))\n    return sorted(found)', 'found.update(dict(segment).get(str(term), ()))\n    return list(reversed(sorted(found)))'), ('search_constant_score', 'score = sum(frequencies.get(term, 0) for term in terms)', 'score = 1'), ('search_tie_reversed', 'results.sort(key=lambda row: (-row["score"], row["doc_id"]))', 'results.sort(key=lambda row: (-row["score"], [-ord(c) for c in row["doc_id"]]))'), ('search_ignores_category', 'if category is not None and doc.get("category") != category:', 'if False:'), ('search_ignores_tenant', 'if tenant is not None and doc.get("tenant") != tenant:', 'if False:'), ('build_keeps_first_duplicate', 'latest[str(doc["doc_id"])] = doc', 'latest.setdefault(str(doc["doc_id"]), doc)'), ('build_gathers_first_shard', '_record_document(shards[shard_for(doc_id, count)], doc)', '_record_document(shards[0], doc)'), ('delete_keeps_document', '    _remove_document(index, doc_id)\n    owner = shard_for', '    owner = shard_for'), ('upsert_not_recorded', '    _record_document(shard, doc)\n    for ids in shard["postings"].values():', '    for ids in shard["postings"].values():'), ('cache_plain_lru_eviction', '        if self._counts.get(key, 0) < self.hot_threshold + 1:\n            self.rejected += 1\n            return False\n        victim = min(\n            self._entries,\n            key=lambda resident: self._counts.get(resident, 0))\n        if self._counts.get(victim, 0) > self._counts.get(key, 0):\n            self.rejected += 1\n            return False', '        victim = next(iter(self._entries))'), ('cache_capacity_inflated', 'self.capacity = require_positive_int(capacity, "capacity")', 'self.capacity = require_positive_int(capacity, "capacity") + 10'), ('quota_equal_split', 'name: target * cleaned[name] / total_demand', 'name: target / len(quotas)'), ('quota_no_guarantee', 'if sum(guarantee.values()) <= target:', 'if False:'), ('quota_drops_remainder', 'remainder = target - sum(quotas.values())', 'remainder = 0'), ('rerank_no_coverage_scale', 'score = average * present_weight / total_weight', 'score = average'), ('rerank_hides_degraded', '"degraded": bool(missing),', '"degraded": False,'), ('rerank_empty_trace', '"trace": ["missing_feature:" + name for name in missing],', '"trace": [],'), ('rerank_no_base_fallback', 'score = float(candidate.get("base_score", 0.0))', 'score = 0.0'), ('variance_mean_absolute', 'return sum((value - mean) ** 2 for value in values) / len(values)', 'return sum(abs(value - mean) for value in values) / len(values)'), ('rebalance_single_units', 'units = min(surplus[source_pos][1], deficit[target_pos][1])', 'units = 1'), ('rebalance_documents_stay', 'moving = work[source][len(work[source]) - units:]', 'moving = []'), ('cost_doc_fetch_cheap', '"doc_fetch": 11,', '"doc_fetch": 1,'), ('cost_unknown_allowed', 'if name not in COST_WEIGHTS:', 'if False:'), ('percentile_midpoint', 'rank = int(-(-percent * len(numbers) // 100))', 'rank = len(numbers) // 2'), ('percentile_no_range_check', 'if percent < 0 or percent > 100:', 'if False:'), ('corpus_fixed_seed', 'rng = random.Random(int(seed))', 'rng = random.Random(1234)'), ('corpus_no_hot_queries', '_HOT_SHARE = 0.7', '_HOT_SHARE = 0.0'), ('replay_hit_priced_as_miss', 'return estimate_cost({"cache_hit": 1})', 'return estimate_cost({"cache_miss": 9})'), ('budget_ignores_cost', 'if float(report["cost_p95"]) > float(limits["cost_p95"]):', 'if False:'), ('budget_ignores_hit_rate', 'if float(report["cache"]["hit_rate"]) < float(', 'if False and float(report["cache"]["hit_rate"]) < float('), ('search_ignores_top_k', 'return results[: int(top_k)]', 'return results')]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()
    results = []
    for name, old, new in MUTANTS:
        tmp = stage("reference.patch")
        try:
            sabotage(tmp, [(old, new)])
            code, failed, _ = run_suite(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        detected = code != 0
        results.append({
            "mutant": name,
            "detected": detected,
            "failing_tests": len(failed),
            "first_failure": failed[0] if failed else None,
        })
        print("%s: %s (%d failing tests)" % (
            name, "detected" if detected else "SURVIVED", len(failed)))
    detected_count = sum(1 for row in results if row["detected"])
    report = {
        "mutants_total": len(results),
        "mutants_detected": detected_count,
        "detection_rate": round(detected_count / len(results), 4),
        "results": results,
    }
    out_dir = args.out_dir or os.path.dirname(os.path.abspath(__file__))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "mutation_report.json")
    with open(out, "w") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print("mutation detection rate: %d/%d = %.1f%%" % (
        detected_count, len(results),
        100.0 * detected_count / len(results)))
    return 0 if report["detection_rate"] >= 0.95 else 1

if __name__ == "__main__":
    sys.exit(main())
