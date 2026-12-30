# SPDX-License-Identifier: MIT
"""Behavior only tests for the search capacity contract.

Every assertion names an observable behavior from instruction.md.
No test inspects source text, private names, or a specific strategy,
so a different implementation that meets the contract also passes.
Seeded cases run across several seeds in the style of a hidden seed
recheck: the logic is fixed, the generated data changes.
"""

import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
for _candidate in (os.path.join(_HERE, "..", "workspace"),
                   os.path.join(_HERE, ".."),
                   os.environ.get("APP_DIR", "")):
    if _candidate and os.path.exists(
            os.path.join(_candidate, "searchcap.py")):
        sys.path.insert(0, _candidate)
        break

import searchcap as sc


def doc(doc_id, title, body="", category="books", tenant="tenant-a"):
    return {
        "doc_id": doc_id,
        "title": title,
        "body": body,
        "category": category,
        "tenant": tenant,
    }


FIXTURE_DOCS = [
    doc("d01", "alpha alpha alpha", "cedar"),
    doc("d02", "alpha alpha", "cedar cedar cedar"),
    doc("d03", "alpha", "cedar", category="games"),
    doc("d04", "bravo bravo", "delta", tenant="tenant-b"),
    doc("d05", "bravo", "delta delta delta", category="games", tenant="tenant-b"),
    doc("d06", "ember flint", "grove"),
    doc("d07", "ember", "flint flint", category="home"),
    doc("d08", "harbor iris", "juniper", tenant="tenant-c"),
]


class TestTokenizeAndSharding(unittest.TestCase):
    def test_tokenize_lowercase_alphanumeric(self):
        self.assertEqual(sc.tokenize("Alpha, BETA-9 cedar!"), ["alpha", "beta", "9", "cedar"])
        self.assertEqual(sc.tokenize(""), [])
        self.assertEqual(sc.tokenize("  !!  "), [])

    def test_shard_assignment_stable_and_in_range(self):
        for seed_doc in ["d01", "doc-00042", "x", "longer identifier 7"]:
            first = sc.shard_for(seed_doc, 4)
            self.assertEqual(first, sc.shard_for(seed_doc, 4))
            self.assertTrue(0 <= first < 4)

    def test_shard_assignment_rejects_bad_count(self):
        with self.assertRaises(ValueError):
            sc.shard_for("d01", 0)


class TestIndexAndSearch(unittest.TestCase):
    def setUp(self):
        self.index = sc.build_index(FIXTURE_DOCS, num_shards=4)

    def test_all_documents_indexed_once(self):
        total = sum(len(s["docs"]) for s in self.index["shards"])
        self.assertEqual(total, len(FIXTURE_DOCS))

    def test_documents_spread_across_shards(self):
        corpus = sc.generate_corpus(11, 400, 0)
        index = sc.build_index(corpus["docs"], num_shards=4)
        loads = [len(s["docs"]) for s in index["shards"]]
        self.assertEqual(sum(loads), 400)
        self.assertLess(max(loads) - min(loads), 80)

    def test_search_ranks_by_term_frequency_then_id(self):
        rows = sc.search(self.index, "alpha")
        self.assertEqual([r["doc_id"] for r in rows], ["d01", "d02", "d03"])
        self.assertEqual([r["score"] for r in rows], [3, 2, 1])

    def test_search_multi_term_sums_distinct_terms(self):
        rows = sc.search(self.index, "alpha cedar alpha")
        self.assertEqual(rows[0]["doc_id"], "d02")
        self.assertEqual(rows[0]["score"], 5)

    def test_search_tie_breaks_by_doc_id(self):
        docs = [doc("b2", "solar"), doc("a1", "solar"), doc("c3", "solar")]
        index = sc.build_index(docs, num_shards=2)
        rows = sc.search(index, "solar")
        self.assertEqual([r["doc_id"] for r in rows], ["a1", "b2", "c3"])

    def test_search_category_filter(self):
        rows = sc.search(self.index, "alpha", category="games")
        self.assertEqual([r["doc_id"] for r in rows], ["d03"])

    def test_search_tenant_filter(self):
        rows = sc.search(self.index, "bravo", tenant="tenant-b")
        self.assertEqual([r["doc_id"] for r in rows], ["d04", "d05"])
        rows = sc.search(self.index, "bravo", tenant="tenant-a")
        self.assertEqual(rows, [])

    def test_search_top_k_and_empty_query(self):
        self.assertEqual(len(sc.search(self.index, "alpha", top_k=2)), 2)
        self.assertEqual(sc.search(self.index, ""), [])
        self.assertEqual(sc.search(self.index, "alpha", top_k=0), [])

    def test_search_unknown_term_returns_empty(self):
        self.assertEqual(sc.search(self.index, "nonexistentterm"), [])

    def test_delete_removes_from_search(self):
        sc.delete_doc(self.index, "d01")
        rows = sc.search(self.index, "alpha")
        self.assertEqual([r["doc_id"] for r in rows], ["d02", "d03"])

    def test_upsert_replaces_stale_terms(self):
        sc.upsert_doc(self.index, doc("d01", "quartz quartz"))
        self.assertEqual([r["doc_id"] for r in sc.search(self.index, "alpha")], ["d02", "d03"])
        rows = sc.search(self.index, "quartz")
        self.assertEqual([(r["doc_id"], r["score"]) for r in rows], [("d01", 2)])

    def test_duplicate_doc_id_keeps_last_version(self):
        docs = [doc("x1", "alpha"), doc("x1", "bravo bravo")]
        index = sc.build_index(docs, num_shards=2)
        self.assertEqual(sc.search(index, "alpha"), [])
        self.assertEqual(sc.search(index, "bravo")[0]["score"], 2)


class TestSegments(unittest.TestCase):
    def test_merge_dedupes_sorts_and_drops_tombstones(self):
        segments = [
            {"alpha": ["d02", "d01"], "bravo": ["d03"]},
            {"alpha": ["d03", "d01"], "cedar": ["d04"]},
        ]
        merged = sc.merge_segments(segments, tombstones=["d02"])
        self.assertEqual(merged["alpha"], ["d01", "d03"])
        self.assertEqual(merged["bravo"], ["d03"])
        self.assertEqual(merged["cedar"], ["d04"])

    def test_merge_drops_terms_left_empty(self):
        merged = sc.merge_segments([{"alpha": ["d01"]}], tombstones=["d01"])
        self.assertEqual(merged, {})

    def test_snapshot_isolated_from_source_mutation(self):
        segments = [{"alpha": ["d01", "d02"]}]
        snapshot = sc.freeze_segments(segments)
        segments[0]["alpha"].append("d99")
        segments[0]["bravo"] = ["d98"]
        self.assertEqual(sc.query_snapshot(snapshot, "alpha"), ["d01", "d02"])
        self.assertEqual(sc.query_snapshot(snapshot, "bravo"), [])

    def test_snapshot_query_sorted_unique_across_segments(self):
        snapshot = sc.freeze_segments([
            {"alpha": ["d03", "d01"]},
            {"alpha": ["d02", "d01"]},
        ])
        self.assertEqual(sc.query_snapshot(snapshot, "alpha"), ["d01", "d02", "d03"])


class TestAdmissionCache(unittest.TestCase):
    def _warm_hot(self, cache, keys):
        for key in keys:
            for _ in range(3):
                cache.get(key)
                cache.put(key, "value:" + key)

    def test_hot_keys_survive_one_hit_burst(self):
        cache = sc.AdmissionCache(capacity=8)
        hot = ["hot-%d" % i for i in range(6)]
        self._warm_hot(cache, hot)
        for i in range(200):
            key = "tail-%d" % i
            cache.get(key)
            cache.put(key, "value:" + key)
        for key in hot:
            self.assertIn(key, cache)
        self.assertLessEqual(len(cache), 8)

    def test_repeated_key_eventually_resident_and_hits(self):
        cache = sc.AdmissionCache(capacity=4)
        for _ in range(4):
            cache.get("alpha")
            cache.put("alpha", ["d01"])
        self.assertIn("alpha", cache)
        self.assertEqual(cache.get("alpha"), ["d01"])
        stats = cache.stats()
        self.assertGreaterEqual(stats["hits"], 1)
        self.assertEqual(stats["size"], len(cache))

    def test_capacity_never_exceeded_under_churn(self):
        cache = sc.AdmissionCache(capacity=5)
        for i in range(120):
            key = "k-%d" % (i % 17)
            cache.get(key)
            cache.put(key, i)
            self.assertLessEqual(len(cache), 5)

    def test_cache_rejects_bad_capacity(self):
        with self.assertRaises(ValueError):
            sc.AdmissionCache(capacity=0)


class TestRecallQuotas(unittest.TestCase):
    def test_quota_sum_matches_budget(self):
        quotas = sc.recall_quotas({"text": 90, "vector": 60, "graph": 30}, 100)
        self.assertEqual(sum(quotas.values()), 100)

    def test_quota_respects_demand_caps(self):
        quotas = sc.recall_quotas({"text": 10, "vector": 10}, 100)
        self.assertEqual(quotas, {"text": 10, "vector": 10})

    def test_quota_min_guarantee_for_small_channel(self):
        quotas = sc.recall_quotas({"text": 1000, "graph": 5}, 50, min_guarantee=3)
        self.assertGreaterEqual(quotas["graph"], 3)
        self.assertEqual(sum(quotas.values()), 50)

    def test_quota_larger_demand_gets_at_least_as_much(self):
        quotas = sc.recall_quotas({"a": 80, "b": 40, "c": 10}, 65)
        self.assertGreaterEqual(quotas["a"], quotas["b"])
        self.assertGreaterEqual(quotas["b"], quotas["c"])

    def test_quota_zero_budget_and_zero_demand(self):
        self.assertEqual(sc.recall_quotas({"a": 5}, 0), {"a": 0})
        quotas = sc.recall_quotas({"a": 0, "b": 10}, 10)
        self.assertEqual(quotas["a"], 0)
        self.assertEqual(quotas["b"], 10)


class TestRerank(unittest.TestCase):
    WEIGHTS = {"freshness": 2.0, "quality": 3.0, "personal": 1.0}

    def test_rerank_full_features_weighted_average(self):
        rows = sc.rerank([
            {"doc_id": "d1", "base_score": 0.0,
             "features": {"freshness": 1.0, "quality": 1.0, "personal": 1.0}},
            {"doc_id": "d2", "base_score": 0.0,
             "features": {"freshness": 0.0, "quality": 0.0, "personal": 0.0}},
        ], self.WEIGHTS)
        self.assertEqual([r["doc_id"] for r in rows], ["d1", "d2"])
        self.assertEqual(rows[0]["score"], 1.0)
        self.assertFalse(rows[0]["degraded"])
        self.assertEqual(rows[0]["trace"], [])

    def test_rerank_missing_feature_degrades_with_trace(self):
        rows = sc.rerank([
            {"doc_id": "d1", "base_score": 0.5, "features": {"quality": 1.0}},
        ], self.WEIGHTS)
        self.assertTrue(rows[0]["degraded"])
        self.assertIn("missing_feature:freshness", rows[0]["trace"])
        self.assertIn("missing_feature:personal", rows[0]["trace"])
        self.assertLess(rows[0]["score"], 1.0)
        self.assertGreater(rows[0]["score"], 0.0)

    def test_rerank_all_features_missing_uses_base_score(self):
        rows = sc.rerank([
            {"doc_id": "d1", "base_score": 0.42, "features": {}},
            {"doc_id": "d2", "base_score": 0.10, "features": {}},
        ], self.WEIGHTS)
        self.assertEqual([r["doc_id"] for r in rows], ["d1", "d2"])
        self.assertEqual(rows[0]["score"], 0.42)
        self.assertTrue(all(r["degraded"] for r in rows))

    def test_rerank_tie_breaks_by_doc_id(self):
        feats = {"freshness": 0.5, "quality": 0.5, "personal": 0.5}
        rows = sc.rerank([
            {"doc_id": "b2", "base_score": 0.0, "features": dict(feats)},
            {"doc_id": "a1", "base_score": 0.0, "features": dict(feats)},
        ], self.WEIGHTS)
        self.assertEqual([r["doc_id"] for r in rows], ["a1", "b2"])


class TestRebalance(unittest.TestCase):
    def test_rebalance_reduces_spread_and_preserves_total(self):
        loads = [120, 20, 25, 15]
        moves = sc.plan_rebalance(loads)
        self.assertTrue(moves)
        after = sc.apply_rebalance(loads, moves)
        self.assertEqual(sum(after), sum(loads))
        self.assertLessEqual(max(after) - min(after), 1)
        self.assertLess(sc.load_variance(after), sc.load_variance(loads))

    def test_rebalance_balanced_loads_need_no_moves(self):
        self.assertEqual(sc.plan_rebalance([10, 10, 11, 10]), [])
        self.assertEqual(sc.plan_rebalance([7]), [])

    def test_load_variance_population_definition(self):
        self.assertAlmostEqual(sc.load_variance([2, 4]), 1.0)
        self.assertAlmostEqual(sc.load_variance([5, 5, 5]), 0.0)
        self.assertAlmostEqual(sc.load_variance([0, 10]), 25.0)
        self.assertAlmostEqual(sc.load_variance([1, 2, 3]), 2.0 / 3.0)
        self.assertEqual(sc.load_variance([]), 0.0)

    def test_rebalance_documents_preserves_multiset(self):
        shard_docs = [
            ["d%02d" % i for i in range(20)],
            ["e01", "e02"],
            ["f01"],
            ["g01", "g02", "g03"],
        ]
        loads = [len(ids) for ids in shard_docs]
        moves = sc.plan_rebalance(loads)
        after = sc.rebalance_documents(shard_docs, moves)
        flat_before = sorted(sum(shard_docs, []))
        flat_after = sorted(sum(after, []))
        self.assertEqual(flat_before, flat_after)
        new_loads = [len(ids) for ids in after]
        self.assertLessEqual(max(new_loads) - min(new_loads), 1)

    def test_search_results_stable_after_document_rebalance(self):
        corpus = sc.generate_corpus(23, 240, 0)
        index = sc.build_index(corpus["docs"], num_shards=4)
        before = [r["doc_id"] for r in sc.search(index, "alpha", top_k=10)]
        shard_docs = [sorted(s["docs"]) for s in index["shards"]]
        moves = sc.plan_rebalance([len(ids) for ids in shard_docs])
        moved = sc.rebalance_documents(shard_docs, moves)
        self.assertEqual(sorted(sum(moved, [])), sorted(sum(shard_docs, [])))
        after = [r["doc_id"] for r in sc.search(index, "alpha", top_k=10)]
        self.assertEqual(before, after)


class TestCostModel(unittest.TestCase):
    def test_estimate_cost_uses_fixed_weights(self):
        self.assertEqual(sc.estimate_cost({"cache_hit": 1}), 1)
        self.assertEqual(sc.estimate_cost({"cache_miss": 1, "doc_fetch": 2}), 35)
        self.assertEqual(sc.estimate_cost({}), 0)

    def test_estimate_cost_rejects_unknown_and_negative(self):
        with self.assertRaises(ValueError):
            sc.estimate_cost({"mystery": 1})
        with self.assertRaises(ValueError):
            sc.estimate_cost({"doc_fetch": -1})

    def test_percentile_nearest_rank(self):
        values = list(range(1, 101))
        self.assertEqual(sc.percentile(values, 50), 50)
        self.assertEqual(sc.percentile(values, 95), 95)
        self.assertEqual(sc.percentile(values, 100), 100)
        self.assertEqual(sc.percentile(values, 0), 1)
        self.assertEqual(sc.percentile([7], 95), 7)

    def test_percentile_rejects_empty_and_bad_pct(self):
        with self.assertRaises(ValueError):
            sc.percentile([], 50)
        with self.assertRaises(ValueError):
            sc.percentile([1], 101)


class TestCorpusReplayCapacity(unittest.TestCase):
    def test_corpus_deterministic_per_seed(self):
        first = sc.generate_corpus(7, 60, 30)
        second = sc.generate_corpus(7, 60, 30)
        self.assertEqual(first, second)
        other = sc.generate_corpus(8, 60, 30)
        self.assertNotEqual(first["docs"], other["docs"])

    def test_corpus_shape_and_no_extra_fields(self):
        corpus = sc.generate_corpus(3, 25, 10)
        self.assertEqual(len(corpus["docs"]), 25)
        self.assertEqual(len(corpus["queries"]), 10)
        for entry in corpus["docs"]:
            self.assertEqual(
                sorted(entry.keys()),
                ["body", "category", "doc_id", "tenant", "title"],
            )

    def test_corpus_query_stream_repeats_hot_terms(self):
        corpus = sc.generate_corpus(7, 300, 120)
        counts = {}
        for query in corpus["queries"]:
            counts[query["text"]] = counts.get(query["text"], 0) + 1
        self.assertGreaterEqual(max(counts.values()), 10)

    def test_replay_costs_deterministic_and_hits_cheaper(self):
        for seed in (5, 17, 42):
            corpus = sc.generate_corpus(seed, 300, 120)
            index = sc.build_index(corpus["docs"], num_shards=4)
            cache = sc.AdmissionCache(capacity=16)
            rows = sc.replay_queries(index, corpus["queries"], cache)
            self.assertEqual(len(rows), 120)
            hits = [r for r in rows if r["cache"] == "hit"]
            misses = [r for r in rows if r["cache"] == "miss"]
            self.assertTrue(hits, "seed %d produced no cache hits" % seed)
            self.assertTrue(misses)
            self.assertLess(max(r["cost"] for r in hits), min(r["cost"] for r in misses))
            self.assertTrue(all(r["cost"] == 1 for r in hits))
            again_cache = sc.AdmissionCache(capacity=16)
            again = sc.replay_queries(index, corpus["queries"], again_cache)
            self.assertEqual(rows, again)

    def test_capacity_report_and_budget_verdicts(self):
        corpus = sc.generate_corpus(9, 300, 120)
        index = sc.build_index(corpus["docs"], num_shards=4)
        cache = sc.AdmissionCache(capacity=16)
        rows = sc.replay_queries(index, corpus["queries"], cache)
        report = sc.capacity_report(index, rows, cache)
        self.assertEqual(report["total_docs"], 300)
        self.assertEqual(report["queries"], 120)
        self.assertLessEqual(report["cost_p50"], report["cost_p95"])
        ok, violations = sc.within_budget(report, {
            "cost_p95": report["cost_p95"],
            "load_spread": report["load_spread"],
            "min_hit_rate": 0.0,
        })
        self.assertTrue(ok)
        self.assertEqual(violations, [])
        ok, violations = sc.within_budget(report, {
            "cost_p95": 0,
            "load_spread": report["load_spread"] - 1,
            "min_hit_rate": 1.0,
        })
        self.assertFalse(ok)
        self.assertEqual(violations, ["cost_p95", "load_spread", "min_hit_rate"])

    def test_seeded_end_to_end_invariants(self):
        for seed in (101, 202, 303, 404):
            corpus = sc.generate_corpus(seed, 200, 80)
            index = sc.build_index(corpus["docs"], num_shards=5)
            loads = [len(s["docs"]) for s in index["shards"]]
            self.assertEqual(sum(loads), 200)
            moves = sc.plan_rebalance(loads)
            after = sc.apply_rebalance(loads, moves)
            self.assertLessEqual(max(after) - min(after), 1)
            quotas = sc.recall_quotas({"text": 70, "vector": 50, "graph": 20}, 90)
            self.assertEqual(sum(quotas.values()), 90)


if __name__ == "__main__":
    unittest.main()
