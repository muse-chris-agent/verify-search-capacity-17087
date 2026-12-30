#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Checkpoint M3: Cache admission, recall quotas, rerank degradation.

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
    cache = sc.AdmissionCache(capacity=8)
    hot = ["hot-%d" % i for i in range(6)]
    for key in hot:
        for _ in range(3):
            cache.get(key)
            cache.put(key, "value:" + key)
    for i in range(200):
        key = "tail-%d" % i
        cache.get(key)
        cache.put(key, "value:" + key)
    quotas = sc.recall_quotas(
        {"text": 90, "vector": 60, "graph": 30}, 100, min_guarantee=3)
    rows = sc.rerank([
        {"doc_id": "d1", "base_score": 0.0,
         "features": {"freshness": 1.0, "quality": 1.0,
                      "personal": 1.0}},
        {"doc_id": "d2", "base_score": 0.5,
         "features": {"quality": 1.0}},
        {"doc_id": "d3", "base_score": 0.42, "features": {}},
    ], {"freshness": 2.0, "quality": 3.0, "personal": 1.0})
    return {
        "hot_survivors": sum(1 for key in hot if key in cache),
        "cache_size": len(cache),
        "cache_capacity": cache.stats()["capacity"],
        "quotas": quotas,
        "quota_total": sum(quotas.values()),
        "rerank_order": [row["doc_id"] for row in rows],
        "rerank_scores": [row["score"] for row in rows],
        "rerank_degraded": [row["degraded"] for row in rows],
        "rerank_trace_sizes": [len(row["trace"]) for row in rows],
    }


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "expected.json")) as handle:
        expected = json.load(handle)["expected"]
    actual = compute(sc)
    match = actual == expected
    print(json.dumps({
        "milestone": "M3", "match": match,
        "actual": actual,
    }, sort_keys=True))
    return 0 if match else 1


if __name__ == "__main__":
    sys.exit(main())
