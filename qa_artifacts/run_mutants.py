#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Mutation testing of the verifier suite.

Each mutant is one semantic change to the reference implementation,
applied in an isolated copy. A mutant is detected when the behavior
suite fails against it. The report lands in mutation_report.json
next to this script. Exit code 0 requires a detection rate of at least
85 percent.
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

import json, time

MUTANTS = [('tokenize_keeps_case', 'return TOKEN_RE.findall(text.lower())', 'return TOKEN_RE.findall(text)'), ('shard_all_zero', 'return int(digest[:8], 16) % num_shards', 'return 0'), ('duplicate_keeps_first', 'latest[doc["doc_id"]] = doc', 'latest.setdefault(doc["doc_id"], doc)'), ('upsert_keeps_stale_terms', '    delete_doc(index, doc_id)', '    pass'), ('delete_is_noop', '        if doc_id in shard["docs"]:', '        if False:'), ('search_ascending_score', 'ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))', 'ranked = sorted(scores.items(), key=lambda kv: (kv[1], kv[0]))'), ('search_flat_score', 'scores[doc_id] += _doc_terms(doc)[term]', 'scores[doc_id] += 1'), ('search_ignores_category', 'if category is not None and doc.get("category") != category:', 'if False:'), ('search_ignores_tenant', 'if tenant is not None and doc.get("tenant") != tenant:', 'if False:'), ('search_ignores_top_k', 'for doc_id, score in ranked[:top_k]:', 'for doc_id, score in ranked:'), ('merge_keeps_tombstones', '                if doc_id not in dead:', '                if True:'), ('merge_unsorted_duplicates', 'return {term: sorted(ids) for term, ids in sorted(merged.items()) if ids}', 'return {term: list(ids) + list(ids) for term, ids in merged.items() if ids}'), ('snapshot_shares_lists', 'frozen[term] = tuple(sorted(set(ids)))', 'frozen[term] = ids'), ('cache_admits_all', 'if self._seen[key] < self.hot_threshold:', 'if False:'), ('cache_over_capacity', 'while len(self._entries) >= self.capacity:', 'while len(self._entries) > self.capacity + 10:'), ('cache_hits_not_counted', '            self.hits += 1', '            pass'), ('quota_half_budget', '    remaining = total_budget\n    for name in active:', '    remaining = total_budget // 2\n    for name in active:'), ('quota_no_guarantee', 'grant = min(min_guarantee, demands[name], remaining)', 'grant = 0'), ('quota_ignores_demand_cap', 'grant = min(share, demands[name] - quotas[name], remaining)', 'grant = min(share, remaining)'), ('rerank_hides_degraded', '"degraded": bool(missing),', '"degraded": False,'), ('rerank_empty_trace', 'trace = ["missing_feature:" + name for name in missing]', 'trace = []'), ('rerank_no_missing_penalty', 'score = score * (present_weight / total_weight) ** 0.5', 'score = score'), ('rerank_ignores_base_score', 'score = float(cand.get("base_score", 0.0))', 'score = 0.0'), ('rebalance_never_moves', 'if work[hi] - work[lo] <= 1:', 'if work[hi] - work[lo] <= 1000:'), ('rebalance_zero_units', 'units = max(1, (work[hi] - work[lo]) // 2)', 'units = 0'), ('variance_cubed', 'return sum((value - mean) ** 2 for value in loads) / len(loads)', 'return sum((value - mean) ** 3 for value in loads) / len(loads)'), ('cost_ignores_weights', 'total += COST_WEIGHTS[name] * count', 'total += count'), ('percentile_is_mean', 'return ordered[min(len(ordered), max(1, rank)) - 1]', 'return sum(ordered) / len(ordered)'), ('corpus_ignores_seed', 'rng = random.Random(seed)', 'rng = random.Random(0)'), ('replay_hit_overpriced', 'estimate_cost({"cache_hit": 1})', 'estimate_cost({"doc_fetch": 99})'), ('budget_ignores_p95', 'violations.append("cost_p95")', 'pass')]

def main():
    started = time.time()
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
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "mutation_report.json")
    with open(out, "w") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print("mutation detection rate: %d/%d = %.1f%%" % (
        detected_count, len(results), 100.0 * detected_count / len(results)))
    return 0 if report["detection_rate"] >= 0.85 else 1

if __name__ == "__main__":
    sys.exit(main())
