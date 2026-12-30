# SPDX-License-Identifier: MIT
"""Operator stack checks over the service modules.

These checks exercise configuration, the database and cache
adapters in their unconfigured state, the search run service, and
the real HTTP server on an ephemeral port. Business figures in the
search run record must meet the same contract the behavior suite
proves, so a partial strategy set fails here as well.
"""

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
for _candidate in (os.path.join(_HERE, "..", "workspace"),
                   os.path.join(_HERE, ".."),
                   os.environ.get("APP_DIR", "")):
    if _candidate and os.path.exists(
            os.path.join(_candidate, "searchcap.py")):
        sys.path.insert(0, _candidate)
        break

import sc_api
import sc_config
import sc_db
import sc_hotcache
import searchcap as sc


class TestServiceModules(unittest.TestCase):
    def test_config_defaults_and_describe(self):
        config = sc_config.ServiceConfig(environ={})
        self.assertIsNone(config.postgres_parts())
        self.assertIsNone(config.redis_parts())
        described = config.describe()
        self.assertFalse(described["postgres_configured"])
        self.assertFalse(described["redis_configured"])
        live = sc_config.ServiceConfig(environ={
            "PGHOST": "db", "REDIS_HOST": "cache",
            "REQUIRE_LIVE_INFRA": "1",
        })
        self.assertEqual(live.postgres_parts()["host"], "db")
        self.assertEqual(live.redis_parts()["host"], "cache")
        self.assertTrue(live.require_live_infra)

    def test_unconfigured_adapters_report_plainly(self):
        config = sc_config.ServiceConfig(environ={})
        db = sc_db.SearchDb(config)
        self.assertFalse(db.configured)
        self.assertFalse(db.ping())
        self.assertEqual(db.table_names(), [])
        self.assertEqual(db.run_count(), 0)
        self.assertIsNone(db.persist_run({"seed": 1}))
        self.assertIsNone(db.load_run(1))
        cache = sc_hotcache.RunCache(config)
        self.assertFalse(cache.configured)
        self.assertTrue(cache.ping())
        cache.put_run({"seed": 5, "digest": "x" * 64})
        self.assertEqual(cache.get_run(5)["seed"], 5)
        self.assertTrue(cache.is_indexed(5))
        self.assertGreater(cache.ttl(5), 0)
        self.assertEqual(cache.delete_run(5), 1)
        self.assertIsNone(cache.get_run(5))

    def test_health_and_catalog_routes(self):
        api = sc.build_service()
        status, health = api.handle("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertIn(health["database"], ("ok", "not_configured"))
        self.assertIn(health["cache"], ("ok", "not_configured"))
        status, catalog = api.handle("GET", "/catalog")
        self.assertEqual(status, 200)
        self.assertIn("POST /search-run", catalog["routes"])
        self.assertGreaterEqual(
            catalog["inventory"]["module_count"], 14)
        status, _body = api.handle("GET", "/nope")
        self.assertEqual(status, 404)

    def test_search_run_record_meets_contract(self):
        api = sc.build_service()
        status, record = api.handle("POST", "/search-run", {
            "seed": 555001, "n_docs": 300,
            "n_queries": 120, "num_shards": 4,
        })
        self.assertEqual(status, 200)
        self.assertEqual(record["total_docs"], 300)
        self.assertLessEqual(record["load_spread"], 60)
        self.assertGreater(record["hit_rate"], 0.3)
        self.assertEqual(record["quota_total"], 100)
        self.assertEqual(record["tokenize_probe"],
                         ["alpha", "beta", "9", "cedar"])
        self.assertEqual(record["cost_probe"], 35)
        self.assertEqual(record["percentile_probe"], 95)
        self.assertEqual(len(record["digest"]), 64)
        status, fetched = api.handle("GET", "/runs/555001")
        self.assertEqual(status, 200)
        self.assertEqual(fetched["digest"], record["digest"])
        status, _missing = api.handle("GET", "/runs/555999")
        self.assertEqual(status, 404)

    def test_search_run_rejects_bad_shape(self):
        api = sc.build_service()
        status, body = api.handle("POST", "/search-run", {
            "seed": 1, "n_docs": 99999,
        })
        self.assertEqual(status, 422)
        self.assertEqual(body["error"], "invalid_request")

    def test_http_server_round_trip(self):
        config = sc_config.ServiceConfig(environ={})
        api = sc.build_service(config=config)
        server = sc_api.make_server(
            "127.0.0.1", 0, sc, config=config, api=api)
        thread = threading.Thread(
            target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            base = "http://127.0.0.1:%d" % port
            with urllib.request.urlopen(
                    base + "/health", timeout=3) as response:
                health = json.loads(response.read().decode("utf-8"))
            self.assertEqual(health["status"], "ok")
            self.assertEqual(health["database"], "not_configured")
            self.assertEqual(health["cache"], "not_configured")
            payload = json.dumps({"seed": 555002}).encode("utf-8")
            request = urllib.request.Request(
                base + "/search-run", data=payload, method="POST",
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=5) as response:
                record = json.loads(response.read().decode("utf-8"))
            self.assertEqual(record["seed"], 555002)
            self.assertLessEqual(record["load_spread"], 60)
            with urllib.request.urlopen(
                    base + "/runs/555002", timeout=3) as response:
                fetched = json.loads(response.read().decode("utf-8"))
            self.assertEqual(fetched["digest"], record["digest"])
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(base + "/runs/555003", timeout=3)
            self.assertEqual(caught.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def test_stack_check_exercises_every_module(self):
        result = sc.run_service_stack(persist=False)
        self.assertEqual(result["health_status"], 200)
        self.assertEqual(result["status"], "ok")
        readiness = result["readiness"]
        self.assertGreaterEqual(len(readiness["modules"]), 14)
        for key in ("constants", "validation", "text", "sharding",
                    "index", "segments", "admission", "quota",
                    "rerank", "rebalance", "cost", "corpus",
                    "replay", "report", "config", "database",
                    "cache_backend", "persistence", "api",
                    "diagnostics"):
            self.assertIn(key, readiness)
        self.assertEqual(result["http_probe"]["status_code"], 200)


if __name__ == "__main__":
    unittest.main()
