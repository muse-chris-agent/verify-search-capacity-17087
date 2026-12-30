# Search capacity governance task

Version v3.0.0. Category B4. Primary language Python.

## Acceptance behavior first

You are given a starter package under workspace/. The entry point is
workspace/searchcap.py and the contract areas live in sc modules
beside it. The package imports and runs, and the operator stack
around it is complete. Your job is to replace the strategy internals
so the public contract below holds. Public function signatures must
stay exactly as they are. The verifier is a behavior suite plus live
infrastructure checks. Any strategy that satisfies the observable
contract passes, including strategies that differ from the reference
approach.

Everything is deterministic. There is no real user data and no wall
clock timing anywhere in the verdict. Latency is represented by a
fixed cost model so the same seeded replay gives the same numbers on
any machine.

## Index and search contract

1. tokenize(text) returns lowercase alphanumeric tokens in order.
   Empty or punctuation only input returns an empty list.
2. shard_for(doc_id, num_shards) is stable across calls and across
   processes, always in range, spreads documents across shards, and
   raises ValueError for a non positive shard count.
3. build_index(docs, num_shards) indexes every document exactly once.
   A repeated doc_id keeps the last version only. Documents carry
   doc_id, title, body, category, and tenant fields.
4. search(index, query, top_k, category, tenant) scores a document by
   the summed term frequency of the distinct query terms. Ordering is
   score descending, then doc_id ascending. Category and tenant
   filters apply before ranking and never leak across values. An
   empty query, an unknown term, or top_k below one returns an empty
   list.
5. delete_doc removes a document from every later search.
   upsert_doc replaces a document so its old terms no longer match
   and its new terms match with the new frequencies.

## Segment merge contract

6. merge_segments(segments, tombstones) merges posting dicts into
   sorted unique doc id lists, drops tombstoned ids, and drops terms
   left empty.
7. freeze_segments(segments) returns a snapshot that later mutation
   of the source segments cannot change. A query issued while a merge
   is in flight therefore reads a complete state, never a half merged
   one. query_snapshot(snapshot, term) returns sorted unique doc ids.

## Cache admission contract

8. AdmissionCache(capacity, hot_threshold) never holds more than
   capacity entries and raises ValueError for a non positive capacity.
9. Hot keys survive a burst of one hit wonders. After a set of keys
   has been requested repeatedly and admitted, hundreds of distinct
   keys requested once each must not evict the hot set. How you
   achieve this is your choice: frequency based admission, a capped
   probation segment, or another policy with the same observable
   behavior.
10. A repeatedly requested key eventually becomes resident and then
    hits. stats() reports hits, misses, hit_rate, admissions,
    evictions, rejected, size, and capacity, with size matching the
    resident count.

## Recall quota contract

11. recall_quotas(demands, total_budget, min_guarantee) returns an
    allocation for every channel. The sum equals the budget unless
    total demand is smaller, in which case the sum equals total
    demand. No channel receives more than its demand. A channel with
    zero demand receives zero.
12. When the budget allows it, every channel with positive demand
    receives at least min_guarantee, capped by its demand. A channel
    with larger demand never receives less than a channel with
    smaller demand in an uncapped allocation.

## Rerank degradation contract

13. rerank(candidates, feature_weights) scores each candidate as the
    weighted average of its present features, scaled down when some
    features are missing so a partial candidate cannot tie a complete
    one on the same values. Ordering is score descending, then
    doc_id ascending.
14. Missing features are explicit: degraded is True and the trace
    contains one entry per missing feature in the form
    missing_feature:NAME. Silent degradation is a contract violation.
15. When every feature is missing, the candidate falls back to its
    base_score and is still marked degraded with a full trace.

## Rebalance contract

16. load_variance(loads) is population variance, and zero for an
    empty or uniform load list.
17. plan_rebalance(loads) returns moves with source, target, and
    units keys. Applying them with apply_rebalance preserves total
    load and brings the spread between heaviest and lightest shard to
    at most one. Already balanced loads need no moves.
18. rebalance_documents(shard_docs, moves) moves documents between
    shards while preserving the exact multiset of documents, so
    search results are stable across a rebalance.

## Cost model and replay contract

19. estimate_cost(counts) prices operation counts with these fixed
    weights: posting_read 3, doc_fetch 11, score_doc 5,
    rerank_feature 7, cache_hit 1, cache_miss 13, segment_scan 17.
    Unknown components and negative counts raise ValueError.
20. percentile(values, pct) is the nearest rank percentile. Empty
    input or a pct outside 0 to 100 raises ValueError.
21. generate_corpus(seed, n_docs, n_queries) is fully deterministic
    per seed. The same seed yields identical output and a different
    seed yields a different corpus. Documents expose exactly the five
    fields named above. The query stream repeats hot terms so cache
    behavior is exercised.
22. replay_queries(index, queries, cache, top_k) replays the stream
    through the cache and index and reports per query doc ids, a
    deterministic cost, and whether the cache hit. A hit costs less
    than any miss. Replaying twice from fresh state gives identical
    rows.
23. capacity_report(index, replay_rows, cache) reports query count,
    cost p50, cost p95, cost max, shard loads, load variance, load
    spread, cache stats, and total docs.
24. within_budget(report, budgets) checks the cost_p95, load_spread,
    and min_hit_rate budgets and returns a boolean plus the sorted
    names of every violated budget.

## Operator stack contract

The package ships a real operator stack beside the contract modules.
Keep it working while you change strategy internals.

The image installs the locked drivers from requirements.lock:
pg8000 1.31.2 for Postgres and redis 5.2.1 for Redis, with their
transitive dependencies. Driver imports are optional at import time
so offline checks run in a plain Python environment. When PGHOST is
configured the database adapter connects through pg8000.dbapi and
executes real SQL and transactions. When REDIS_HOST is configured
the cache adapter uses a real redis.Redis client over TCP with
ping, setex, get, delete, and sadd. Connections close in finally
blocks.

docker-compose.yml defines five services on an internal bridge
network. The db service runs postgres:16.4-alpine and initializes
the public schema from the single file db/init/001_schema.sql,
which creates search_runs, shard_loads, query_results, and
capacity_snapshots. The cache service runs redis:7.2-alpine. The
api service builds the task image and serves the HTTP API with
python3 -B searchcap.py serve --host 0.0.0.0 --port 8080 through a
ThreadingHTTPServer. The solve service uses the version pinned
base image with no build context, mounts only workspace/, runs with
no network, a read only root filesystem, dropped capabilities,
and no-new-privileges, as a non root user. The verify service waits for db, cache, and
api to become healthy, runs stack-check with persistence, and then
runs the full test suite with REQUIRE_LIVE_INFRA=1.

HTTP endpoints:

1. GET /health probes Postgres with SELECT 1 and Redis with PING
   when configured, and reports database and cache as ok,
   not_configured, or error. Offline health still returns 200 with
   not_configured markers. Live health returns ok for both sides.
2. POST /search-run accepts seed, n_docs, n_queries, and
   num_shards. It generates the corpus, builds the index, replays
   queries, and returns the capacity report fields, shard loads,
   load spread, hit rate, cost percentiles, quotas, rerank rows,
   rebalance outcome, top search results, contract probes, a sha256
   digest, and persisted flags. With live infrastructure the record
   lands in Postgres as one run row, one shard load row per shard,
   one query result row per query, and one snapshot row, and in
   Redis under a searchcap run key with a TTL plus an index set
   member.
3. GET /runs/{seed} returns the stored record from cache or
   database, and 404 when no run exists for that seed.
4. GET /catalog lists routes, constants, and the module inventory.

The command line entry points are serve with --host and --port, and
stack-check with an optional --persist flag and --seed value.
stack-check exercises every package module, probes health over real
HTTP on an ephemeral port, and with --persist writes the default
seed run to Postgres and Redis when they are configured.

## How the verifier proves it

Offline, the test suite builds small hand checked fixtures for exact
ranking, filtering, merge, quota, rerank, and cost behavior, then
replays seeded synthetic corpora across several seeds so a solution
fitted to one fixture cannot pass. Service module checks exercise
configuration, adapters, routes, and the HTTP server. Integrity
checks keep the import graph inside the standard library plus the
locked drivers and first party modules, require the real driver and
server surface, and verify the compose layout. The unmodified
starter fails the suite. A reference implementation passes it, and
so does a second implementation that uses a segmented cache, a
largest remainder quota allocator, and a different shard hash.
Partial submissions that fix only one subsystem are rejected by the
remaining contract areas.

Live, docker compose run --rm verify runs the same suite with
REQUIRE_LIVE_INFRA=1. The live integration checks connect directly
with pg8000, redis-py, and urllib, independent of the service
adapters, and prove that a seeded search run lands in the real
database tables with the expected row counts, in the real cache
with a TTL and index membership, and through the real HTTP API with
balanced loads and exact probe figures.

Run the full local verification from the repository root:

    bash qa_artifacts/verify_all.sh
    sha256sum -c qa_artifacts/checksums.sha256

## Constraints

1. Use the Python standard library plus the locked pg8000 and redis
   drivers. No other third party packages.
2. The solve container has no network. Contract code must not spawn
   processes or read files outside the workspace package.
3. No memorizing fixture doc ids, query strings, or expected
   results. The seeded replay cases use data your code has never
   seen.
4. Deterministic behavior only. Do not use wall clock time, process
   dependent hashing, or unseeded randomness in any verdict path.
5. Keep the operator stack intact: real drivers, the single schema
   file, the compose services, and the HTTP endpoints above.
