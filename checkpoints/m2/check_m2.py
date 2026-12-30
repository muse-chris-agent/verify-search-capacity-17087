#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Checkpoint M2: Sharded index and segment merge snapshots.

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
    corpus = sc.generate_corpus(11, 400, 0)
    index = sc.build_index(corpus["docs"], num_shards=4)
    loads = [len(shard["docs"]) for shard in index["shards"]]
    top = sc.search(index, "alpha", top_k=5)
    segments = [
        {"alpha": ["d02", "d01"], "bravo": ["d03"]},
        {"alpha": ["d03", "d01"], "cedar": ["d04"]},
    ]
    merged = sc.merge_segments(segments, tombstones=["d02"])
    snapshot = sc.freeze_segments(segments)
    return {
        "seed": 11,
        "total_docs": sum(loads),
        "shard_loads": loads,
        "load_spread": max(loads) - min(loads),
        "top_doc_ids": [row["doc_id"] for row in top],
        "top_scores": [row["score"] for row in top],
        "merged_alpha": merged["alpha"],
        "merged_terms": sorted(merged),
        "snapshot_alpha": sc.query_snapshot(snapshot, "alpha"),
    }


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "expected.json")) as handle:
        expected = json.load(handle)["expected"]
    actual = compute(sc)
    match = actual == expected
    print(json.dumps({
        "milestone": "M2", "match": match,
        "actual": actual,
    }, sort_keys=True))
    return 0 if match else 1


if __name__ == "__main__":
    sys.exit(main())
