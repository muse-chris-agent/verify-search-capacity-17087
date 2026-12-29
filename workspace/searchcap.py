# SPDX-License-Identifier: MIT
"""Starter skeleton for the search capacity task.

This baseline wires the public interface together with naive
strategies so the module imports and runs. It is not expected to
meet the capacity contract in instruction.md. Replace the strategy
internals while keeping every public signature.
"""

import random
import re
from collections import Counter, OrderedDict

TOKEN_RE = re.compile(r"[a-z0-9]+")

COST_WEIGHTS = {
    "posting_read": 3,
    "doc_fetch": 11,
    "score_doc": 5,
    "rerank_feature": 7,
    "cache_hit": 1,
    "cache_miss": 13,
    "segment_scan": 17,
}

CATEGORIES = ["books", "games", "home", "music", "sports", "tools"]
TENANTS = ["tenant-a", "tenant-b", "tenant-c"]
VOCAB = [
    "alpha", "bravo", "cedar", "delta", "ember", "flint", "grove",
    "harbor", "iris", "juniper", "kepler", "lumen", "maple", "north",
    "onyx", "pine", "quartz", "ridge", "solar", "tundra", "umbra",
    "velvet", "willow", "xenon", "yonder", "zephyr", "atlas", "birch",
    "cobalt", "drift", "echo", "fjord", "garnet", "haven", "indigo",
    "jasper", "karma", "lagoon", "mosaic", "nectar",
]


def tokenize(text):
    if not text:
        return []
    return TOKEN_RE.findall(text.lower())


def shard_for(doc_id, num_shards):
    if num_shards < 1:
        raise ValueError("num_shards must be positive")
    return hash(str(doc_id)) % num_shards


def _doc_terms(doc):
    return Counter(tokenize(doc.get("title", "") + " " + doc.get("body", "")))


def build_index(docs, num_shards=4):
    if num_shards < 1:
        raise ValueError("num_shards must be positive")
    shards = []
    for sid in range(num_shards):
        shards.append({
            "shard_id": sid,
            "docs": {},
            "postings": {},
            "segments": [],
            "tombstones": set(),
        })
    for doc in docs:
        shard = shards[0]
        shard["docs"][doc["doc_id"]] = dict(doc)
        for term in _doc_terms(doc):
            shard["postings"].setdefault(term, []).append(doc["doc_id"])
    for shard in shards:
        shard["segments"] = [dict(shard["postings"])] if shard["postings"] else []
    return {"num_shards": num_shards, "shards": shards}


def upsert_doc(index, doc):
    shard = index["shards"][0]
    shard["docs"][doc["doc_id"]] = dict(doc)
    for term in _doc_terms(doc):
        ids = shard["postings"].setdefault(term, [])
        if doc["doc_id"] not in ids:
            ids.append(doc["doc_id"])
    return index


def delete_doc(index, doc_id):
    for shard in index["shards"]:
        shard["docs"].pop(doc_id, None)
    return index


def search(index, query, top_k=10, category=None, tenant=None):
    terms = set(tokenize(query))
    results = []
    for shard in index["shards"]:
        for doc_id, doc in shard["docs"].items():
            if terms & set(_doc_terms(doc)):
                results.append({
                    "doc_id": doc_id,
                    "score": 1,
                    "shard": shard["shard_id"],
                    "category": doc.get("category"),
                    "tenant": doc.get("tenant"),
                    "degraded": False,
                    "trace": [],
                })
    return results[:top_k]


def freeze_segments(segments):
    return tuple(segments)


def merge_segments(segments, tombstones=()):
    merged = {}
    for segment in segments:
        for term, ids in segment.items():
            merged.setdefault(term, []).extend(ids)
    return merged


def query_snapshot(snapshot, term):
    found = []
    for segment in snapshot:
        found.extend(segment.get(term, ()))
    return found


class AdmissionCache:
    """Plain least recently used cache with no admission control."""

    def __init__(self, capacity, hot_threshold=2):
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self.hot_threshold = hot_threshold
        self._entries = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.admissions = 0
        self.evictions = 0
        self.rejected = 0

    def get(self, key):
        if key in self._entries:
            self.hits += 1
            self._entries.move_to_end(key)
            return self._entries[key]
        self.misses += 1
        return None

    def put(self, key, value):
        while len(self._entries) >= self.capacity and key not in self._entries:
            self._entries.popitem(last=False)
            self.evictions += 1
        self._entries[key] = value
        self.admissions += 1
        return True

    def __contains__(self, key):
        return key in self._entries

    def __len__(self):
        return len(self._entries)

    def keys(self):
        return list(self._entries.keys())

    def stats(self):
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": (self.hits / total) if total else 0.0,
            "admissions": self.admissions,
            "evictions": self.evictions,
            "rejected": self.rejected,
            "size": len(self._entries),
            "capacity": self.capacity,
        }


def recall_quotas(demands, total_budget, min_guarantee=1):
    quotas = {name: 0 for name in sorted(demands)}
    if total_budget <= 0 or not quotas:
        return quotas
    share = total_budget // len(quotas)
    for name in quotas:
        quotas[name] = share
    return quotas


def rerank(candidates, feature_weights):
    output = []
    for cand in candidates:
        features = cand.get("features", {})
        score = sum(feature_weights.get(n, 0) * v for n, v in features.items())
        output.append({
            "doc_id": cand["doc_id"],
            "score": round(score, 6),
            "degraded": False,
            "trace": [],
        })
    output.sort(key=lambda row: -row["score"])
    return output


def load_variance(loads):
    if not loads:
        return 0.0
    mean = sum(loads) / len(loads)
    return sum(abs(value - mean) for value in loads) / len(loads)


def plan_rebalance(loads, max_moves=64):
    return []


def apply_rebalance(loads, moves):
    work = list(loads)
    for move in moves:
        work[move["source"]] -= move["units"]
        work[move["target"]] += move["units"]
    return work


def rebalance_documents(shard_docs, moves):
    return [sorted(ids) for ids in shard_docs]


def estimate_cost(counts):
    return sum(counts.values())


def percentile(values, pct):
    if not values:
        raise ValueError("percentile needs at least one value")
    return sum(values) / len(values)


def generate_corpus(seed, n_docs, n_queries):
    rng = random.Random()
    docs = []
    for i in range(n_docs):
        words = [rng.choice(VOCAB) for _ in range(rng.randint(4, 14))]
        docs.append({
            "doc_id": "doc-%05d" % i,
            "title": " ".join(words[:3]),
            "body": " ".join(words[3:]),
            "category": CATEGORIES[i % len(CATEGORIES)],
            "tenant": TENANTS[rng.randrange(len(TENANTS))],
        })
    queries = []
    for i in range(n_queries):
        queries.append({
            "query_id": "q-%05d" % i,
            "text": rng.choice(VOCAB),
            "tick": i,
            "category": None,
        })
    return {"seed": seed, "docs": docs, "queries": queries}


def replay_queries(index, queries, cache, top_k=10):
    rows = []
    for query in queries:
        cached = cache.get(query["text"])
        if cached is not None:
            rows.append({
                "query_id": query["query_id"],
                "doc_ids": list(cached),
                "cost": 1,
                "cache": "hit",
            })
            continue
        results = search(index, query["text"], top_k=top_k)
        doc_ids = [row["doc_id"] for row in results]
        cache.put(query["text"], doc_ids)
        rows.append({
            "query_id": query["query_id"],
            "doc_ids": doc_ids,
            "cost": 100,
            "cache": "miss",
        })
    return rows


def capacity_report(index, replay_rows, cache):
    costs = [row["cost"] for row in replay_rows] or [0]
    loads = [len(shard["docs"]) for shard in index["shards"]]
    return {
        "queries": len(replay_rows),
        "cost_p50": percentile(costs, 50),
        "cost_p95": percentile(costs, 95),
        "cost_max": max(costs),
        "shard_loads": loads,
        "load_variance": round(load_variance(loads), 6),
        "load_spread": (max(loads) - min(loads)) if loads else 0,
        "cache": cache.stats(),
        "total_docs": sum(loads),
    }


def within_budget(report, budgets):
    return (True, [])
