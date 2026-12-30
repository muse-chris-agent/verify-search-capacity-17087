#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Checkpoint M4: Rebalance and capacity budget verdicts.

Recomputes the checkpoint scenario against the workspace module
and compares it with expected.json beside this script. Prints one
JSON line and exits 0 only when every figure matches.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "workspace"))

import searchcap as sc


def compute(sc):
    loads = [120, 20, 25, 15]
    moves = sc.plan_rebalance(loads)
    after = sc.apply_rebalance(loads, moves)
    shard_docs = [
        ["d%02d" % i for i in range(20)],
        ["e01", "e02"],
        ["f01"],
        ["g01", "g02", "g03"],
    ]
    doc_moves = sc.plan_rebalance([len(ids) for ids in shard_docs])
    moved = sc.rebalance_documents(shard_docs, doc_moves)
    corpus = sc.generate_corpus(9, 300, 120)
    index = sc.build_index(corpus["docs"], num_shards=4)
    cache = sc.AdmissionCache(capacity=16)
    rows = sc.replay_queries(index, corpus["queries"], cache)
    report = sc.capacity_report(index, rows, cache)
    ok, violations = sc.within_budget(report, {
        "cost_p95": 0,
        "load_spread": report["load_spread"] - 1,
        "min_hit_rate": 1.0,
    })
    return {
        "loads": loads,
        "move_count": len(moves),
        "units_moved": sum(move["units"] for move in moves),
        "loads_after": after,
        "spread_after": max(after) - min(after),
        "variance_before": round(sc.load_variance(loads), 6),
        "variance_after": round(sc.load_variance(after), 6),
        "doc_loads_after": [len(ids) for ids in moved],
        "doc_multiset_preserved": (
            sorted(sum(moved, [])) == sorted(sum(shard_docs, []))),
        "report_total_docs": report["total_docs"],
        "report_load_spread": report["load_spread"],
        "budget_ok": ok,
        "budget_violations": violations,
    }


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "expected.json")) as handle:
        expected = json.load(handle)["expected"]
    actual = compute(sc)
    match = actual == expected
    print(json.dumps({
        "milestone": "M4", "match": match,
        "actual": actual,
    }, sort_keys=True))
    return 0 if match else 1


if __name__ == "__main__":
    sys.exit(main())
