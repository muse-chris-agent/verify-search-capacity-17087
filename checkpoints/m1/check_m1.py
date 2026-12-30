#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Checkpoint M1: Corpus, replay stream, and cost model.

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
    corpus = sc.generate_corpus(7, 120, 40)
    index = sc.build_index(corpus["docs"], num_shards=4)
    cache = sc.AdmissionCache(capacity=16)
    rows = sc.replay_queries(index, corpus["queries"], cache)
    report = sc.capacity_report(index, rows, cache)
    return {
        "seed": 7,
        "docs": len(corpus["docs"]),
        "queries": len(corpus["queries"]),
        "total_docs": report["total_docs"],
        "cost_p50": report["cost_p50"],
        "cost_p95": report["cost_p95"],
        "cost_max": report["cost_max"],
        "hit_rate": round(report["cache"]["hit_rate"], 6),
        "percentile_95_of_1_to_100": sc.percentile(
            list(range(1, 101)), 95),
        "cost_probe": sc.estimate_cost(
            {"cache_miss": 1, "doc_fetch": 2}),
        "tokenize_probe": sc.tokenize("Alpha, BETA-9 cedar!"),
    }


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "expected.json")) as handle:
        expected = json.load(handle)["expected"]
    actual = compute(sc)
    match = actual == expected
    print(json.dumps({
        "milestone": "M1", "match": match,
        "actual": actual,
    }, sort_keys=True))
    return 0 if match else 1


if __name__ == "__main__":
    sys.exit(main())
