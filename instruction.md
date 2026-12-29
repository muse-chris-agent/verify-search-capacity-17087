# Search capacity governance task

## Acceptance behavior first

You are given a starter module at workspace/searchcap.py. It imports and
runs, but its strategies are naive: every document lands on one shard,
the cache admits everything, recall quotas split evenly, rerank hides
missing features, and rebalance does nothing. Your job is to replace
the strategy internals so the module meets the contract below. Public
function signatures must stay exactly as they are. The verifier is a
behavior only test suite. It never inspects your source, so any
strategy that satisfies the observable contract passes, including
strategies that differ from the reference approach.

Everything is offline and deterministic. There is no network, no real
user data, and no wall clock timing anywhere in the verdict. Latency
is represented by a fixed cost model so the same seeded replay gives
the same numbers on any machine. Only the Python standard library may
be used.

## Index and search contract

1. tokenize(text) returns lowercase alphanumeric tokens in order.
   Empty or punctuation only input returns an empty list.
2. shard_for(doc_id, num_shards) is stable across calls, always in
   range, spreads documents across shards, and raises ValueError for
   a non positive shard count.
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
9. Hot keys survive a flood of one hit wonders. After a set of keys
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

## How the verifier proves it offline

The test suite builds small hand checked fixtures for exact ranking,
filtering, merge, quota, rerank, and cost behavior, then replays
seeded synthetic corpora across several seeds so a solution fitted to
one fixture cannot pass. The unmodified starter fails the suite. A
reference implementation passes it, and so does a second
implementation that uses a segmented cache, a largest remainder quota
allocator, and a different shard hash. Partial submissions that fix
only one subsystem are rejected by the remaining contract areas.

Run the full local verification from the repository root:

    bash qa_artifacts/verify_all.sh
    sha256sum -c qa_artifacts/checksums.sha256

## Constraints

1. Standard library only. No third party packages.
2. No network access, no subprocess calls, no reading files outside
   the workspace module.
3. No hardcoding fixture doc ids, query strings, or expected results.
   The seeded replay cases use data your code has never seen.
4. Deterministic behavior only. Do not use wall clock time, process
   dependent hashing, or unseeded randomness in any verdict path.
