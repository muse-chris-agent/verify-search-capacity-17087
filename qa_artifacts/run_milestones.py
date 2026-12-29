#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Milestone and checkpoint replay.

Validates that milestones/DAG.json is acyclic over M1 to M4, that
milestones/trace.jsonl carries timestamp, wait_ms, input_tokens,
output_tokens, and milestone_id on every line, and that each
checkpoint scenario recomputed against the reference implementation
in an isolated copy matches checkpoints/mN/expected.json exactly.
Writes qa_artifacts/milestones_report.json.
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def _apply_patch(patch_name, tmp):
    # Pure Python unified diff applier: python:3.12-slim has no
    # external patch or git binary.
    spec = importlib.util.spec_from_file_location(
        "apply_patch", os.path.join(ROOT, "solution", "apply_patch.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.apply_patch(os.path.join(tmp, "solution", patch_name), root=tmp)


def load_reference():
    tmp = tempfile.mkdtemp(prefix="searchcap-milestones-")
    for name in ("workspace", "solution"):
        shutil.copytree(os.path.join(ROOT, name), os.path.join(tmp, name),
                        ignore=shutil.ignore_patterns("__pycache__"))
    _apply_patch("reference.patch", tmp)
    path = os.path.join(tmp, "workspace", "searchcap.py")
    spec = importlib.util.spec_from_file_location("searchcap_ref", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, tmp


def check_dag():
    with open(os.path.join(ROOT, "milestones", "DAG.json")) as handle:
        dag = json.load(handle)
    nodes = {row["id"]: row for row in dag["milestones"]}
    problems = []
    if sorted(nodes) != ["M1", "M2", "M3", "M4"]:
        problems.append("milestone ids are not M1 to M4")
    state = {}

    def visit(node_id, trail):
        if state.get(node_id) == "done":
            return
        if state.get(node_id) == "open":
            problems.append("cycle through " + node_id)
            return
        state[node_id] = "open"
        for dep in nodes[node_id]["depends_on"]:
            if dep not in nodes:
                problems.append("unknown dependency " + dep)
            else:
                visit(dep, trail + [node_id])
        state[node_id] = "done"

    for node_id in sorted(nodes):
        visit(node_id, [])
        checkpoint = os.path.join(ROOT, nodes[node_id]["checkpoint"],
                                  "expected.json")
        if not os.path.exists(checkpoint):
            problems.append("missing checkpoint for " + node_id)
    return dag, problems


def check_trace():
    path = os.path.join(ROOT, "milestones", "trace.jsonl")
    rows = []
    problems = []
    required = ["timestamp", "wait_ms", "input_tokens",
                "output_tokens", "milestone_id"]
    with open(path) as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            rows.append(row)
            for field in required:
                if field not in row:
                    problems.append("trace line %d lacks %s" % (number, field))
    seen = sorted(row["milestone_id"] for row in rows)
    if seen != ["M1", "M2", "M3", "M4"]:
        problems.append("trace does not cover M1 to M4 exactly")
    return rows, problems


def scenarios(sc):
    corpus = sc.generate_corpus(7, 120, 40)
    index = sc.build_index(corpus["docs"], num_shards=4)
    cache = sc.AdmissionCache(capacity=16)
    rows = sc.replay_queries(index, corpus["queries"], cache)
    report = sc.capacity_report(index, rows, cache)
    merged = sc.merge_segments(
        [{"alpha": ["d02", "d01"]}, {"alpha": ["d03"], "bravo": ["d04"]}],
        tombstones=["d02"])
    hot = sc.AdmissionCache(capacity=8)
    for i in range(6):
        for _ in range(3):
            hot.get("hot-%d" % i)
            hot.put("hot-%d" % i, i)
    for i in range(200):
        hot.get("tail-%d" % i)
        hot.put("tail-%d" % i, i)
    quotas = sc.recall_quotas({"text": 90, "vector": 60, "graph": 30}, 100)
    reranked = sc.rerank(
        [{"doc_id": "d1", "base_score": 0.5, "features": {"quality": 1.0}}],
        {"freshness": 2.0, "quality": 3.0, "personal": 1.0})
    loads = [120, 20, 25, 15]
    after = sc.apply_rebalance(loads, sc.plan_rebalance(loads))
    return {
        "m1": {
            "seed": 7, "docs": 120, "queries": 40,
            "total_docs": report["total_docs"],
            "cost_p50": report["cost_p50"],
            "cost_p95": report["cost_p95"],
            "percentile_95_of_1_to_100": sc.percentile(list(range(1, 101)), 95),
            "cost_doc_fetch_2": sc.estimate_cost({"doc_fetch": 2}),
        },
        "m2": {
            "merged_alpha": merged["alpha"],
            "merged_bravo": merged["bravo"],
            "snapshot_alpha": sc.query_snapshot(
                sc.freeze_segments(
                    [{"alpha": ["d03", "d01"]}, {"alpha": ["d02", "d01"]}]),
                "alpha"),
        },
        "m3": {
            "hot_resident": sum(1 for i in range(6)
                                if ("hot-%d" % i) in hot),
            "cache_size": len(hot),
            "quotas": quotas,
            "quota_sum": sum(quotas.values()),
            "rerank_degraded": reranked[0]["degraded"],
            "rerank_trace": reranked[0]["trace"],
            "rerank_score": reranked[0]["score"],
        },
        "m4": {
            "loads_before": loads,
            "loads_after": after,
            "spread_after": max(after) - min(after),
            "variance_before": round(sc.load_variance(loads), 4),
            "variance_after": round(sc.load_variance(after), 4),
        },
    }


def main():
    dag, dag_problems = check_dag()
    trace, trace_problems = check_trace()
    sc, tmp = load_reference()
    try:
        actual = scenarios(sc)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    checkpoint_results = {}
    problems = dag_problems + trace_problems
    for mid in ("m1", "m2", "m3", "m4"):
        path = os.path.join(ROOT, "checkpoints", mid, "expected.json")
        with open(path) as handle:
            expected = json.load(handle)["expected"]
        match = expected == actual[mid]
        checkpoint_results[mid] = {
            "match": match,
            "expected": expected,
            "actual": actual[mid],
        }
        if not match:
            problems.append("checkpoint %s mismatch" % mid)
        print("checkpoint %s replay: %s" % (mid, "match" if match else "MISMATCH"))
    report = {
        "dag_acyclic": not dag_problems,
        "milestones": [row["id"] for row in dag["milestones"]],
        "trace_rows": len(trace),
        "checkpoints": checkpoint_results,
        "problems": problems,
        "verdict": "pass" if not problems else "fail",
    }
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "milestones_report.json")
    with open(out, "w") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print("milestones verdict: %s" % report["verdict"])
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
