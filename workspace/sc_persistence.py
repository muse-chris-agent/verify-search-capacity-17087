# SPDX-License-Identifier: MIT
"""Search run service over the contract implementation.

The service receives the contract functions as an injected business
object, normally the searchcap facade module. A search run generates
a seeded corpus, builds the index, replays the query stream through
the admission cache, and gathers quota, rerank, segment, and
rebalance probes beside the capacity report. When persistence is
enabled the record lands in Postgres through pg8000 and in Redis
with a TTL, and later reads come back from cache or database.
"""

import hashlib
import json

from sc_config import ServiceConfig
from sc_constants import (
    DEFAULT_CACHE_CAPACITY, DEFAULT_N_DOCS, DEFAULT_N_QUERIES,
    DEFAULT_NUM_SHARDS, DEFAULT_SEED,
)
from sc_db import PersistenceError, SearchDb
from sc_diagnostics import diagnose_report
from sc_hotcache import RunCache
from sc_rerank import sample_candidates
from sc_text import most_common_terms
from sc_validation import validate_run_params

PROBE_DEMANDS = {"text": 90, "vector": 60, "graph": 30}
PROBE_BUDGET = 100
PROBE_WEIGHTS = {"freshness": 2.0, "quality": 3.0, "personal": 1.0}


def record_digest(record):
    """Return the sha256 digest of the stable record fields."""
    stable = {
        "seed": record["seed"],
        "n_docs": record["n_docs"],
        "n_queries": record["n_queries"],
        "num_shards": record["num_shards"],
        "report": record["report"],
        "quotas": record["quotas"],
        "rerank": record["rerank"],
        "top_results": record["top_results"],
        "replay_rows": record["replay_rows"],
    }
    text = json.dumps(stable, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class SearchRunService:
    """Run search capacity scenarios and persist their records."""

    def __init__(self, business, config=None, db=None, cache=None,
                 persistence_enabled=True):
        self.business = business
        self.config = config or ServiceConfig()
        self.db = db or SearchDb(self.config)
        self.cache = cache or RunCache(self.config)
        self.persistence_enabled = bool(persistence_enabled)
        self.readiness = {}

    def _infra_status(self):
        database = "not_configured"
        cache = "not_configured"
        healthy = True
        if self.db.configured:
            try:
                database = "ok" if self.db.ping() else "error"
            except Exception:
                database = "error"
            healthy = healthy and database == "ok"
        elif self.config.require_live_infra:
            database = "error"
            healthy = False
        if self.cache.configured:
            try:
                cache = "ok" if self.cache.ping() else "error"
            except Exception:
                cache = "error"
            healthy = healthy and cache == "ok"
        elif self.config.require_live_infra:
            cache = "error"
            healthy = False
        return healthy, database, cache

    def health(self):
        """Return health status with live database and cache probes."""
        healthy, database, cache = self._infra_status()
        body = {
            "status": "ok" if healthy else "error",
            "database": database,
            "cache": cache,
            "config": self.config.describe(),
            "db": self.db.describe(),
            "cache_backend": self.cache.describe(),
        }
        return (200 if healthy else 503), body

    def run_search(self, payload=None):
        """Execute one seeded search run and persist its record."""
        payload = dict(payload or {})
        params = validate_run_params(
            payload.get("seed", DEFAULT_SEED),
            payload.get("n_docs", DEFAULT_N_DOCS),
            payload.get("n_queries", DEFAULT_N_QUERIES),
            payload.get("num_shards", DEFAULT_NUM_SHARDS),
        )
        business = self.business
        corpus = business.generate_corpus(
            params["seed"], params["n_docs"], params["n_queries"])
        index = business.build_index(
            corpus["docs"], num_shards=params["num_shards"])
        admission = business.AdmissionCache(
            capacity=DEFAULT_CACHE_CAPACITY)
        replay_rows = business.replay_queries(
            index, corpus["queries"], admission)
        report = business.capacity_report(index, replay_rows, admission)
        quotas = business.recall_quotas(
            dict(PROBE_DEMANDS), PROBE_BUDGET, min_guarantee=3)
        rerank_rows = business.rerank(
            sample_candidates(), dict(PROBE_WEIGHTS))
        loads = list(report["shard_loads"])
        moves = business.plan_rebalance(loads)
        after_loads = business.apply_rebalance(loads, moves)
        common = most_common_terms(corpus["docs"], limit=1)
        probe_term = common[0]["term"] if common else "alpha"
        top_results = business.search(index, probe_term, top_k=5)
        segments = [
            dict(shard["postings"]) for shard in index["shards"]
            if shard["postings"]
        ]
        merged = business.merge_segments(segments)
        snapshot = business.freeze_segments(segments)
        record = {
            "seed": params["seed"],
            "n_docs": params["n_docs"],
            "n_queries": params["n_queries"],
            "num_shards": params["num_shards"],
            "report": report,
            "shard_loads": loads,
            "load_spread": report["load_spread"],
            "load_variance": report["load_variance"],
            "cost_p50": report["cost_p50"],
            "cost_p95": report["cost_p95"],
            "cost_max": report["cost_max"],
            "hit_rate": report["cache"]["hit_rate"],
            "cache_stats": report["cache"],
            "total_docs": report["total_docs"],
            "queries": report["queries"],
            "quotas": quotas,
            "quota_total": sum(quotas.values()),
            "rerank": rerank_rows,
            "rebalance_moves": moves,
            "loads_after_rebalance": after_loads,
            "spread_after_rebalance": (
                max(after_loads) - min(after_loads)
                if after_loads else 0),
            "probe_term": probe_term,
            "top_results": top_results,
            "merged_terms": len(merged),
            "snapshot_probe": business.query_snapshot(
                snapshot, probe_term)[:5],
            "tokenize_probe": business.tokenize("Alpha, BETA-9 cedar!"),
            "shard_probe": business.shard_for(
                "doc-00042", params["num_shards"]),
            "cost_probe": business.estimate_cost(
                {"cache_miss": 1, "doc_fetch": 2}),
            "percentile_probe": business.percentile(
                list(range(1, 101)), 95),
            "budget_probe": list(business.within_budget(report, {
                "cost_p95": 0,
                "load_spread": report["load_spread"] - 1,
                "min_hit_rate": 1.0,
            })[1]),
            "diagnostics": diagnose_report(report),
            "replay_rows": replay_rows,
        }
        record["digest"] = record_digest(record)
        record["persisted"] = {
            "database": False,
            "cache": False,
            "run_id": None,
            "cache_key": self.cache.key_for(params["seed"]),
        }
        if self.persistence_enabled:
            if self.db.configured:
                run_id = self.db.persist_run(record)
                record["persisted"]["database"] = True
                record["persisted"]["run_id"] = run_id
            changed = self.cache.put_run(record)
            record["persisted"]["cache"] = bool(self.cache.configured)
            record["persisted"]["cache_changed"] = changed
            record["persisted"]["cache_indexed"] = (
                self.cache.is_indexed(params["seed"]))
        return record

    def get_run(self, seed):
        """Return a stored run record from cache or database."""
        seed = int(seed)
        if self.persistence_enabled:
            cached = self.cache.get_run(seed)
            if isinstance(cached, dict) and cached.get("seed") == seed:
                return cached
            stored = self.db.load_run(seed)
            if isinstance(stored, dict):
                return stored
        return None

    def stack_check(self, persist=False, readiness=None):
        """Run health plus one default search run and summarize."""
        previous = self.persistence_enabled
        self.persistence_enabled = bool(persist)
        try:
            health_status, health = self.health()
            record = self.run_search({"seed": DEFAULT_SEED})
            fetched = None
            if persist:
                fetched = self.get_run(DEFAULT_SEED)
        finally:
            self.persistence_enabled = previous
        return {
            "status": health["status"],
            "health_status": health_status,
            "health": health,
            "persist": bool(persist),
            "seed": record["seed"],
            "digest": record["digest"],
            "persisted": record["persisted"],
            "report": record["report"],
            "load_spread": record["load_spread"],
            "hit_rate": record["hit_rate"],
            "cost_p95": record["cost_p95"],
            "fetched_digest": (
                fetched.get("digest") if isinstance(fetched, dict)
                else None),
            "readiness": readiness or self.readiness,
            "diagnostics": record["diagnostics"],
        }

    def close(self):
        """Close adapter state held by the service."""
        try:
            self.db.close()
        finally:
            self.cache.close()


def persistence_summary(service):
    """Describe one service and its backing adapters."""
    return {
        "persistence_enabled": service.persistence_enabled,
        "config": service.config.describe(),
        "db": service.db.describe(),
        "cache": service.cache.describe(),
        "probe_demands": dict(PROBE_DEMANDS),
        "probe_budget": PROBE_BUDGET,
    }


__all__ = [
    "PersistenceError", "SearchRunService", "persistence_summary",
    "record_digest",
]
