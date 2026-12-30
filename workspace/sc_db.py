# SPDX-License-Identifier: MIT
"""Postgres persistence for search capacity runs.

When PGHOST is configured this adapter opens real TCP connections
through pg8000.dbapi, writes the search run row, one shard load row
per shard, one query result row per replayed query, and a capacity
snapshot row inside one transaction, and reads stored runs back the
same way. Every cursor and connection is closed in a finally block.
When no database host is configured the adapter reports that state
plainly and the service layer keeps records in process memory.
"""

import json
from contextlib import contextmanager
from decimal import Decimal

try:
    import pg8000.dbapi
except ImportError:
    pg8000 = None

from sc_config import ServiceConfig

RUN_TABLE = "search_runs"
SHARD_TABLE = "shard_loads"
QUERY_TABLE = "query_results"
SNAPSHOT_TABLE = "capacity_snapshots"
ALL_TABLES = (RUN_TABLE, SHARD_TABLE, QUERY_TABLE, SNAPSHOT_TABLE)


class PersistenceError(RuntimeError):
    """Raised when a configured backing service cannot be used."""


def _as_float(value):
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


class SearchDb:
    """Store and reload search capacity runs in the public schema."""

    def __init__(self, config=None, connect_factory=None):
        self.config = config or ServiceConfig()
        self._connect_factory = connect_factory

    @property
    def configured(self):
        return self.config.postgres_parts() is not None

    def describe(self):
        parts = self.config.postgres_parts()
        if parts is None:
            return {"configured": False, "driver": "pg8000",
                    "tables": list(ALL_TABLES)}
        return {
            "configured": True,
            "driver": "pg8000",
            "host": parts["host"],
            "port": parts["port"],
            "database": parts["database"],
            "user": parts["user"],
            "tables": list(ALL_TABLES),
        }

    def _connect(self):
        parts = self.config.postgres_parts()
        if parts is None:
            raise PersistenceError("postgres is not configured")
        if self._connect_factory is not None:
            return self._connect_factory(parts)
        if pg8000 is None:
            raise PersistenceError(
                "pg8000 driver is not installed in this environment")
        return pg8000.dbapi.connect(
            host=parts["host"],
            port=parts["port"],
            database=parts["database"],
            user=parts["user"],
            password=parts["password"],
        )

    @contextmanager
    def connection(self):
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _cursor(self, conn):
        cursor = conn.cursor()
        try:
            yield cursor
        finally:
            cursor.close()

    def _call(self, operation, func):
        try:
            return func()
        except PersistenceError:
            raise
        except Exception as exc:
            raise PersistenceError(
                "postgres %s failed: %s" % (operation, exc))

    def _read(self, operation, statements):
        def run():
            results = []
            with self.connection() as conn:
                try:
                    with self._cursor(conn) as cursor:
                        for sql, params in statements:
                            cursor.execute(sql, params)
                            results.append(cursor.fetchall())
                finally:
                    conn.rollback()
            return results
        return self._call(operation, run)

    def ping(self):
        """True when a real SELECT 1 round trip succeeds."""
        if not self.configured:
            return False
        rows = self._read("ping", [("SELECT 1", ())])[0]
        return bool(rows and int(rows[0][0]) == 1)

    def table_names(self):
        """List public schema tables visible to this connection."""
        if not self.configured:
            return []
        rows = self._read("table list", [(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' ORDER BY table_name",
            (),
        )])[0]
        return [row[0] for row in rows]

    def run_count(self):
        """Count stored search runs."""
        if not self.configured:
            return 0
        rows = self._read("run count", [(
            "SELECT COUNT(*) FROM search_runs", ())])[0]
        return int(rows[0][0]) if rows else 0

    def persist_run(self, record):
        """Write one search run in a single transaction.

        Rewriting the same seed and shape replaces shard and query
        rows in place, so repeated calls keep row counts stable.
        Returns the search_runs primary key.
        """
        if not self.configured:
            return None
        report = record["report"]
        payload_text = json.dumps(record, sort_keys=True)

        def run():
            with self.connection() as conn:
                try:
                    with self._cursor(conn) as cursor:
                        cursor.execute(
                            "INSERT INTO search_runs "
                            "(seed, n_docs, n_queries, num_shards, "
                            "total_docs, load_spread, cost_p95, "
                            "hit_rate, digest) VALUES "
                            "(%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                            "ON CONFLICT (seed, n_docs, n_queries, "
                            "num_shards) DO UPDATE SET "
                            "total_docs = EXCLUDED.total_docs, "
                            "load_spread = EXCLUDED.load_spread, "
                            "cost_p95 = EXCLUDED.cost_p95, "
                            "hit_rate = EXCLUDED.hit_rate, "
                            "digest = EXCLUDED.digest "
                            "RETURNING run_id",
                            (
                                int(record["seed"]),
                                int(record["n_docs"]),
                                int(record["n_queries"]),
                                int(record["num_shards"]),
                                int(report["total_docs"]),
                                int(report["load_spread"]),
                                float(report["cost_p95"]),
                                float(report["cache"]["hit_rate"]),
                                str(record["digest"]),
                            ),
                        )
                        run_id = int(cursor.fetchone()[0])
                        cursor.execute(
                            "DELETE FROM shard_loads WHERE run_id = %s",
                            (run_id,))
                        for shard_id, doc_count in enumerate(
                                report["shard_loads"]):
                            cursor.execute(
                                "INSERT INTO shard_loads "
                                "(run_id, shard_id, doc_count) "
                                "VALUES (%s, %s, %s)",
                                (run_id, int(shard_id),
                                 int(doc_count)))
                        cursor.execute(
                            "DELETE FROM query_results "
                            "WHERE run_id = %s", (run_id,))
                        for row in record["replay_rows"]:
                            cursor.execute(
                                "INSERT INTO query_results "
                                "(run_id, query_id, cache_state, "
                                "cost, doc_count) "
                                "VALUES (%s, %s, %s, %s, %s)",
                                (run_id, str(row["query_id"]),
                                 str(row["cache"]), int(row["cost"]),
                                 len(row["doc_ids"])))
                        cursor.execute(
                            "INSERT INTO capacity_snapshots "
                            "(run_id, label, report_json, digest) "
                            "VALUES (%s, %s, %s, %s) "
                            "ON CONFLICT (run_id, label) DO UPDATE SET "
                            "report_json = EXCLUDED.report_json, "
                            "digest = EXCLUDED.digest",
                            (run_id, "search-run", payload_text,
                             str(record["digest"])))
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
            return run_id
        return self._call("persist run", run)

    def load_run(self, seed):
        """Reload the newest stored run for a seed, or None."""
        if not self.configured:
            return None
        head, shards, queries, snapshots = self._read("load run", [
            ("SELECT run_id, seed, n_docs, n_queries, num_shards, "
             "total_docs, load_spread, cost_p95, hit_rate, digest "
             "FROM search_runs WHERE seed = %s "
             "ORDER BY run_id DESC LIMIT 1", (int(seed),)),
            ("SELECT s.shard_id, s.doc_count FROM shard_loads s "
             "JOIN search_runs r ON r.run_id = s.run_id "
             "WHERE r.seed = %s ORDER BY s.shard_id",
             (int(seed),)),
            ("SELECT COUNT(*) FROM query_results q "
             "JOIN search_runs r ON r.run_id = q.run_id "
             "WHERE r.seed = %s", (int(seed),)),
            ("SELECT c.report_json, c.digest "
             "FROM capacity_snapshots c "
             "JOIN search_runs r ON r.run_id = c.run_id "
             "WHERE r.seed = %s AND c.label = 'search-run' "
             "ORDER BY c.snapshot_id DESC LIMIT 1", (int(seed),)),
        ])
        if not head:
            return None
        payload = None
        if snapshots:
            try:
                payload = json.loads(snapshots[0][0])
            except (TypeError, ValueError):
                payload = None
        if isinstance(payload, dict) and payload.get("seed") == int(seed):
            return payload
        row = head[0]
        return {
            "run_id": int(row[0]),
            "seed": int(row[1]),
            "n_docs": int(row[2]),
            "n_queries": int(row[3]),
            "num_shards": int(row[4]),
            "total_docs": int(row[5]),
            "load_spread": int(row[6]),
            "cost_p95": _as_float(row[7]),
            "hit_rate": _as_float(row[8]),
            "digest": row[9],
            "shard_loads": [int(item[1]) for item in shards],
            "query_rows": int(queries[0][0]) if queries else 0,
        }

    def close(self):
        """No connection is held between operations."""
        return None


def db_summary(db):
    """Describe one database adapter for operator reports."""
    info = db.describe()
    info["configured"] = db.configured
    return info
