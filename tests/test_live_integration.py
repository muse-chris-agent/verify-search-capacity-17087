# SPDX-License-Identifier: MIT
"""Live Postgres, Redis, and HTTP integration checks.

These checks run when REQUIRE_LIVE_INFRA=1 or PGHOST is present, as
in docker compose run --rm verify. They connect directly with
pg8000, redis-py, and urllib, independent of the service adapters,
and prove that a seeded search run lands in the real database, the
real cache, and the real HTTP API with balanced shard loads, a warm
cache, ranked top results, and exact quota and probe figures.
Offline runs skip.
"""

import json
import os
import unittest
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from decimal import Decimal

LIVE = os.environ.get("REQUIRE_LIVE_INFRA") == "1" or bool(
    os.environ.get("PGHOST"))


@unittest.skipUnless(LIVE, "live infrastructure not configured")
class LiveIntegrationTests(unittest.TestCase):
    def setUp(self):
        import pg8000.dbapi
        import redis

        self.pg8000 = pg8000
        self.redis_module = redis
        self.api_base = os.environ.get(
            "API_BASE_URL", "http://api:8080").rstrip("/")
        self.pg_params = {
            "host": os.environ.get("PGHOST", "db"),
            "port": int(os.environ.get("PGPORT", "5432")),
            "database": os.environ.get("PGDATABASE", "searchcap"),
            "user": os.environ.get("PGUSER", "searchcap"),
            "password": os.environ.get("PGPASSWORD", ""),
        }
        self.redis_params = {
            "host": os.environ.get("REDIS_HOST", "cache"),
            "port": int(os.environ.get("REDIS_PORT", "6379")),
            "db": int(os.environ.get("REDIS_DB", "0")),
            "decode_responses": True,
            "socket_connect_timeout": 3,
            "socket_timeout": 3,
        }
        self.seed = 700000 + (uuid.uuid4().int % 200000)

    @contextmanager
    def pg_cursor(self):
        conn = self.pg8000.dbapi.connect(**self.pg_params)
        cursor = conn.cursor()
        try:
            yield cursor
            conn.rollback()
        finally:
            cursor.close()
            conn.close()

    @contextmanager
    def redis_client(self):
        client = self.redis_module.Redis(**self.redis_params)
        try:
            yield client
        finally:
            client.close()

    def http_json(self, method, path, payload=None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.api_base + path, data=data, method=method,
            headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(
                    response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_live_postgres_redis_http_end_to_end(self):
        status, health = self.http_json("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["database"], "ok")
        self.assertEqual(health["cache"], "ok")

        probe_key = "live-probe:%d" % self.seed
        with self.redis_client() as client:
            self.assertTrue(client.ping())
            before = int(client.info("stats")["total_commands_processed"])
            self.assertTrue(client.setex(probe_key, 60, "ready"))
            self.assertEqual(client.get(probe_key), "ready")
            self.assertGreater(client.ttl(probe_key), 0)
            self.assertEqual(client.sadd(probe_key + ":set", "member"), 1)
            self.assertEqual(client.delete(probe_key), 1)
            self.assertEqual(client.delete(probe_key + ":set"), 1)

        status, record = self.http_json("POST", "/search-run", {
            "seed": self.seed, "n_docs": 300,
            "n_queries": 120, "num_shards": 4,
        })
        self.assertEqual(status, 200)
        self.assertEqual(record["seed"], self.seed)
        self.assertEqual(record["total_docs"], 300)
        self.assertEqual(record["queries"], 120)
        self.assertEqual(sum(record["shard_loads"]), 300)
        self.assertLessEqual(record["load_spread"], 60)
        self.assertGreater(record["hit_rate"], 0.3)
        self.assertEqual(record["quota_total"], 100)
        self.assertEqual(record["tokenize_probe"],
                         ["alpha", "beta", "9", "cedar"])
        self.assertEqual(record["cost_probe"], 35)
        self.assertEqual(record["percentile_probe"], 95)
        self.assertEqual(
            record["budget_probe"],
            ["cost_p95", "load_spread", "min_hit_rate"])
        self.assertLessEqual(record["spread_after_rebalance"], 1)
        scores = [row["score"] for row in record["top_results"]]
        self.assertTrue(scores)
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertGreaterEqual(scores[0], 2)
        degraded = [row for row in record["rerank"] if row["degraded"]]
        self.assertTrue(degraded)
        self.assertTrue(any(
            entry.startswith("missing_feature:")
            for row in degraded for entry in row["trace"]))
        self.assertTrue(record["persisted"]["database"])
        self.assertTrue(record["persisted"]["cache"])
        digest = record["digest"]
        self.assertEqual(len(digest), 64)

        status, fetched = self.http_json("GET", "/runs/%d" % self.seed)
        self.assertEqual(status, 200)
        self.assertEqual(fetched["digest"], digest)
        status, _missing = self.http_json("GET", "/runs/1")
        self.assertEqual(status, 404)

        with self.pg_cursor() as cursor:
            cursor.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public'")
            tables = {row[0] for row in cursor.fetchall()}
            self.assertTrue({
                "search_runs", "shard_loads", "query_results",
                "capacity_snapshots",
            }.issubset(tables))
            cursor.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' "
                "AND table_name = 'search_runs'")
            columns = {row[0] for row in cursor.fetchall()}
            self.assertTrue({
                "run_id", "seed", "n_docs", "n_queries", "num_shards",
                "total_docs", "load_spread", "cost_p95", "hit_rate",
                "digest",
            }.issubset(columns))
            cursor.execute(
                "SELECT run_id, total_docs, load_spread, cost_p95, "
                "hit_rate, digest FROM search_runs "
                "WHERE seed = %s AND n_docs = 300 "
                "AND n_queries = 120 AND num_shards = 4",
                (self.seed,))
            run_row = cursor.fetchone()
            self.assertIsNotNone(run_row)
            run_id = run_row[0]
            self.assertEqual(int(run_row[1]), 300)
            self.assertLessEqual(int(run_row[2]), 60)
            self.assertEqual(
                float(Decimal(str(run_row[3]))),
                float(record["cost_p95"]))
            self.assertAlmostEqual(
                float(Decimal(str(run_row[4]))),
                record["hit_rate"], places=5)
            self.assertEqual(run_row[5], digest)
            cursor.execute(
                "SELECT COUNT(*), SUM(doc_count) FROM shard_loads "
                "WHERE run_id = %s", (run_id,))
            shard_row = cursor.fetchone()
            self.assertEqual(int(shard_row[0]), 4)
            self.assertEqual(int(shard_row[1]), 300)
            cursor.execute(
                "SELECT COUNT(*) FROM query_results "
                "WHERE run_id = %s", (run_id,))
            self.assertEqual(int(cursor.fetchone()[0]), 120)
            cursor.execute(
                "SELECT COUNT(*) FROM query_results "
                "WHERE run_id = %s AND cache_state = 'hit'", (run_id,))
            self.assertGreater(int(cursor.fetchone()[0]), 0)
            cursor.execute(
                "SELECT COUNT(*) FROM capacity_snapshots "
                "WHERE run_id = %s AND label = 'search-run'", (run_id,))
            self.assertGreaterEqual(int(cursor.fetchone()[0]), 1)

        with self.redis_client() as client:
            key = "searchcap:run:%d" % self.seed
            payload = client.get(key)
            self.assertIsNotNone(payload)
            cached = json.loads(payload)
            self.assertEqual(cached["digest"], digest)
            self.assertEqual(cached["seed"], self.seed)
            ttl = client.ttl(key)
            self.assertGreater(ttl, 0)
            self.assertLessEqual(ttl, 3600)
            self.assertTrue(client.sismember(
                "searchcap:runs", "%d" % self.seed))
            after = int(client.info("stats")["total_commands_processed"])
            self.assertGreater(after, before)


if __name__ == "__main__":
    unittest.main()
