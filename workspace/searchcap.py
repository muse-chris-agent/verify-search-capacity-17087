# SPDX-License-Identifier: MIT
"""Search and recommendation capacity governance package.

The public contract covers a multi shard inverted index with ranked
search, segment merge snapshots, a bounded result cache, recall
quotas across channels, reranking with explicit feature handling,
shard rebalance planning, a deterministic cost model, seeded corpus
generation, query replay, and capacity budget verdicts. Each area
lives in its own sc module and this facade re-exports the contract
surface so callers import one module.

Around the contract sits the operator stack. Postgres run
persistence goes through pg8000, run records are cached in Redis,
and a ThreadingHTTPServer API serves health, catalog, search run,
and stored run reads. The service receives this facade as its
business object, so HTTP behavior always follows the contract
functions exported here. Command line entry points serve the API
and run a stack check that exercises every package module.
"""

import argparse
import json
import os as _os
import sys as _sys
import threading
import urllib.error
import urllib.request

_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

import sc_admission
import sc_api
import sc_config
import sc_constants
import sc_corpus
import sc_cost
import sc_db
import sc_diagnostics
import sc_hotcache
import sc_index
import sc_persistence
import sc_quota
import sc_rebalance
import sc_replay
import sc_report
import sc_rerank
import sc_segments
import sc_sharding
import sc_text
import sc_validation
from sc_admission import AdmissionCache
from sc_constants import (
    CATEGORIES, COST_WEIGHTS, HOT_TERMS, TENANTS, VOCAB,
)
from sc_corpus import generate_corpus
from sc_cost import estimate_cost, percentile
from sc_index import build_index, delete_doc, search, upsert_doc
from sc_quota import recall_quotas
from sc_rebalance import (
    apply_rebalance, load_variance, plan_rebalance,
    rebalance_documents,
)
from sc_replay import replay_queries
from sc_report import capacity_report, within_budget
from sc_rerank import rerank
from sc_segments import freeze_segments, merge_segments, query_snapshot
from sc_sharding import shard_for
from sc_text import tokenize

SERVICE_MODULES = [
    "sc_admission", "sc_api", "sc_config", "sc_constants",
    "sc_corpus", "sc_cost", "sc_db", "sc_diagnostics",
    "sc_hotcache", "sc_index", "sc_persistence", "sc_quota",
    "sc_rebalance", "sc_replay", "sc_report", "sc_rerank",
    "sc_segments", "sc_sharding", "sc_text", "sc_validation",
]

__all__ = [
    "AdmissionCache", "CATEGORIES", "COST_WEIGHTS", "HOT_TERMS",
    "SERVICE_MODULES", "TENANTS", "VOCAB", "apply_rebalance",
    "build_index", "build_service", "capacity_report",
    "delete_doc", "estimate_cost", "freeze_segments",
    "generate_corpus", "load_variance", "main", "merge_segments",
    "percentile", "plan_rebalance", "query_snapshot",
    "rebalance_documents", "recall_quotas", "replay_queries",
    "rerank", "run_service_stack", "search", "serve", "shard_for",
    "tokenize", "upsert_doc", "within_budget",
]


def build_service(config=None, persistence_enabled=True):
    """Build the API service wired to this facade as business."""
    chosen = config or sc_config.ServiceConfig.from_environ()
    service = sc_persistence.SearchRunService(
        _sys.modules[__name__], config=chosen,
        db=sc_db.SearchDb(chosen),
        cache=sc_hotcache.RunCache(chosen),
        persistence_enabled=persistence_enabled,
    )
    return sc_api.SearchApi(
        _sys.modules[__name__], config=chosen, service=service)


def _readiness(api, corpus, index, report):
    """Exercise every package module once and collect summaries."""
    docs = corpus["docs"]
    doc_ids = [doc["doc_id"] for doc in docs[:24]]
    segments = [
        dict(shard["postings"]) for shard in index["shards"]
        if shard["postings"]
    ]
    demands = {"text": 90, "vector": 60, "graph": 30}
    quotas = recall_quotas(demands, 100, min_guarantee=3)
    weights = {"freshness": 2.0, "quality": 3.0, "personal": 1.0}
    candidates = sc_rerank.sample_candidates()
    rerank_rows = rerank(candidates, weights)
    loads = list(report["shard_loads"])
    moves = plan_rebalance(loads)
    probe_cache = AdmissionCache(capacity=4)
    sc_admission.warm_cache(
        probe_cache, [("alpha", ["doc-00001"])], rounds=2)
    return {
        "modules": list(SERVICE_MODULES),
        "constants": sc_constants.constants_summary(),
        "validation": sc_validation.validation_summary(),
        "text": sc_text.text_summary(docs[:40]),
        "sharding": sc_sharding.shard_summary(doc_ids, 4),
        "index": sc_index.index_summary(index),
        "segments": sc_segments.merge_summary(segments),
        "admission": sc_admission.cache_summary(probe_cache),
        "quota": sc_quota.quota_summary(demands, quotas),
        "rerank": sc_rerank.rerank_summary(
            candidates, weights, rerank_rows),
        "rebalance": sc_rebalance.rebalance_summary(loads, moves),
        "cost": sc_cost.cost_summary(
            {"cache_miss": 2, "doc_fetch": 3}, [10, 20, 30, 40]),
        "corpus": sc_corpus.corpus_summary(corpus),
        "replay": sc_replay.replay_summary([
            {"query_id": "probe", "doc_ids": [], "cost": 1,
             "cache": "hit"},
        ]),
        "report": sc_report.report_summary(report, {
            "cost_p95": report["cost_p95"],
            "load_spread": report["load_spread"],
            "min_hit_rate": 0.0,
        }),
        "config": sc_config.config_summary(api.config),
        "database": sc_db.db_summary(api.db),
        "cache_backend": sc_hotcache.cache_backend_summary(api.cache),
        "persistence": sc_persistence.persistence_summary(api.service),
        "api": sc_api.api_summary(api),
        "diagnostics": sc_diagnostics.diagnostics_summary(
            report, SERVICE_MODULES),
    }


def _http_health_probe(api, config):
    server = sc_api.make_server(
        "127.0.0.1", 0, _sys.modules[__name__], config=config, api=api)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        url = "http://127.0.0.1:%d/health" % port
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                body = json.loads(response.read().decode("utf-8"))
                return {"status_code": response.status, "body": body}
        except urllib.error.HTTPError as exc:
            body = json.loads(exc.read().decode("utf-8"))
            return {"status_code": exc.code, "body": body}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def _cache_probe(api):
    probe = {"seed": 0, "probe": "stack-check"}
    changed = api.cache.put_payload(
        "searchcap:probe", None, probe, ttl_seconds=60)
    loaded = api.cache.get_payload("searchcap:probe")
    removed = api.cache.delete_payload("searchcap:probe")
    return {
        "configured": api.cache.configured,
        "ping": api.cache.ping(),
        "changed": changed,
        "loaded_probe": loaded.get("probe") if loaded else None,
        "removed": removed,
        "index_members": api.cache.index_members(),
    }


def _database_probe(api):
    if not api.db.configured:
        return {"configured": False, "ping": False, "run_count": 0}
    return {
        "configured": True,
        "ping": api.db.ping(),
        "tables": api.db.table_names(),
        "run_count": api.db.run_count(),
    }


def run_service_stack(seed=None, config=None, persist=False):
    """Run the full service stack once and return a sanitized report."""
    chosen = config or sc_config.ServiceConfig.from_environ()
    api = build_service(config=chosen, persistence_enabled=persist)
    run_seed = sc_constants.DEFAULT_SEED if seed is None else int(seed)
    corpus = generate_corpus(run_seed, 120, 40)
    index = build_index(corpus["docs"], num_shards=4)
    admission = AdmissionCache(capacity=16)
    rows = replay_queries(index, corpus["queries"], admission)
    report = capacity_report(index, rows, admission)
    readiness = _readiness(api, corpus, index, report)
    api.service.readiness = readiness
    health_status, health = api.handle("GET", "/health")
    catalog_status, catalog = api.handle("GET", "/catalog")
    stack = api.service.stack_check(persist=persist,
                                    readiness=readiness)
    return {
        "status": stack["status"],
        "health_status": health_status,
        "health": health,
        "catalog_status": catalog_status,
        "catalog_routes": catalog.get("routes", []),
        "persist": bool(persist),
        "seed": stack["seed"],
        "digest": stack["digest"],
        "persisted": stack["persisted"],
        "report": stack["report"],
        "load_spread": stack["load_spread"],
        "hit_rate": stack["hit_rate"],
        "cost_p95": stack["cost_p95"],
        "fetched_digest": stack["fetched_digest"],
        "readiness": readiness,
        "http_probe": _http_health_probe(api, chosen),
        "cache_probe": _cache_probe(api),
        "database_probe": _database_probe(api),
        "diagnostics": stack["diagnostics"],
    }


def serve(host="0.0.0.0", port=8080, config=None):
    """Serve the search API on a real TCP port until stopped."""
    chosen = config or sc_config.ServiceConfig.from_environ()
    api = build_service(config=chosen, persistence_enabled=True)
    server = sc_api.make_server(
        host, port, _sys.modules[__name__], config=chosen, api=api)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


def build_parser():
    """Build the command line parser for the operator stack."""
    parser = argparse.ArgumentParser(prog="searchcap")
    subparsers = parser.add_subparsers(dest="command")
    serve_parser = subparsers.add_parser("serve")
    serve_parser.add_argument("--host", default="0.0.0.0")
    serve_parser.add_argument("--port", type=int, default=8080)
    check_parser = subparsers.add_parser("stack-check")
    check_parser.add_argument("--persist", action="store_true")
    check_parser.add_argument("--seed", type=int, default=None)
    return parser


def main(argv=None, out=None):
    """Run the operator command line and return an exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    stream = out if out is not None else _sys.stdout
    if args.command == "serve":
        return serve(host=args.host, port=args.port)
    if args.command == "stack-check":
        result = run_service_stack(seed=args.seed, persist=args.persist)
        stream.write(json.dumps(result, sort_keys=True) + "\n")
        return 0 if result["health_status"] == 200 else 1
    parser.print_help(file=stream)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
