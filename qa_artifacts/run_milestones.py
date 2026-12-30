#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Milestone and checkpoint replay.

Validates that milestones/DAG.json is acyclic over M1 to M4 and
that each checkpoint scenario recomputed against the reference
implementation in an isolated copy matches
checkpoints/mN/expected.json exactly. The alternative
implementation is also replayed on the quota and rebalance probes
to record that a second strategy set meets the same contract.
Writes milestones_report.json next to this script, or to
--out-dir when given.
"""

import argparse
import importlib.util
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _apply_patch(patch_name, tmp):
    spec = importlib.util.spec_from_file_location(
        "apply_patch", os.path.join(ROOT, "solution", "apply_patch.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.apply_patch(os.path.join(tmp, "solution", patch_name), root=tmp)


def load_solver(patch_name, label):
    tmp = tempfile.mkdtemp(prefix="searchcap-milestones-")
    for name in ("workspace", "solution"):
        shutil.copytree(os.path.join(ROOT, name), os.path.join(tmp, name),
                        ignore=shutil.ignore_patterns("__pycache__"))
    _apply_patch(patch_name, tmp)
    workspace = os.path.join(tmp, "workspace")
    if workspace not in sys.path:
        sys.path.insert(0, workspace)
    path = os.path.join(workspace, "searchcap.py")
    spec = importlib.util.spec_from_file_location(label, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, tmp


def load_checkpoint(mid):
    path = os.path.join(ROOT, "checkpoints", mid, "check_%s.py" % mid)
    text = open(path, encoding="utf-8").read()
    start = text.index("def compute(sc):")
    end = text.index("\n\ndef main():")
    namespace = {}
    exec(compile(text[start:end], path, "exec"), namespace)
    return namespace["compute"]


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
        checkpoint = os.path.join(
            ROOT, nodes[node_id]["checkpoint"], "expected.json")
        if not os.path.exists(checkpoint):
            problems.append("missing checkpoint for " + node_id)
    return dag, problems


def alt_probes(alt):
    quotas = alt.recall_quotas(
        {"text": 90, "vector": 60, "graph": 30}, 100, min_guarantee=3)
    loads = [120, 20, 25, 15]
    after = alt.apply_rebalance(loads, alt.plan_rebalance(loads))
    corpus = alt.generate_corpus(11, 400, 0)
    index = alt.build_index(corpus["docs"], num_shards=4)
    shard_loads = [len(shard["docs"]) for shard in index["shards"]]
    return {
        "quota_total": sum(quotas.values()),
        "rebalance_spread_after": max(after) - min(after),
        "alt_total_docs": sum(shard_loads),
        "alt_load_spread": max(shard_loads) - min(shard_loads),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()
    dag, dag_problems = check_dag()
    ref, tmp_ref = load_solver("reference.patch", "searchcap_ref")
    alt, tmp_alt = load_solver("alt_impl.patch", "searchcap_alt")
    try:
        actual = {
            mid: load_checkpoint(mid)(ref)
            for mid in ("m1", "m2", "m3", "m4")
        }
        probes = alt_probes(alt)
    finally:
        shutil.rmtree(tmp_ref, ignore_errors=True)
        shutil.rmtree(tmp_alt, ignore_errors=True)
    checkpoint_results = {}
    problems = list(dag_problems)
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
        print("checkpoint %s replay: %s" % (
            mid, "match" if match else "MISMATCH"))
    if probes["quota_total"] != 100:
        problems.append("alt quota total is not 100")
    if probes["rebalance_spread_after"] > 1:
        problems.append("alt rebalance spread above one")
    report = {
        "dag_acyclic": not dag_problems,
        "milestones": [row["id"] for row in dag["milestones"]],
        "checkpoints": checkpoint_results,
        "alt_probes": probes,
        "problems": problems,
        "verdict": "pass" if not problems else "fail",
    }
    out_dir = args.out_dir or os.path.dirname(os.path.abspath(__file__))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "milestones_report.json")
    with open(out, "w") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print("milestones verdict: %s" % report["verdict"])
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
