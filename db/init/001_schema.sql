-- SPDX-License-Identifier: MIT
-- Persistence schema for search capacity runs.
-- The solve container stays offline; these tables back the
-- operator side record of search runs, shard loads, replayed
-- query results, and capacity snapshots written by the api
-- service through pg8000.

CREATE TABLE IF NOT EXISTS search_runs (
    run_id      BIGSERIAL PRIMARY KEY,
    seed        INTEGER NOT NULL,
    n_docs      INTEGER NOT NULL CHECK (n_docs BETWEEN 1 AND 5000),
    n_queries   INTEGER NOT NULL CHECK (n_queries BETWEEN 0 AND 2000),
    num_shards  INTEGER NOT NULL CHECK (num_shards BETWEEN 1 AND 32),
    total_docs  INTEGER NOT NULL CHECK (total_docs >= 0),
    load_spread INTEGER NOT NULL CHECK (load_spread >= 0),
    cost_p95    NUMERIC(14, 3) NOT NULL,
    hit_rate    NUMERIC(9, 6) NOT NULL CHECK (hit_rate BETWEEN 0 AND 1),
    digest      CHAR(64) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (seed, n_docs, n_queries, num_shards)
);

CREATE TABLE IF NOT EXISTS shard_loads (
    run_id    BIGINT NOT NULL
              REFERENCES search_runs (run_id)
              ON DELETE CASCADE,
    shard_id  INTEGER NOT NULL CHECK (shard_id >= 0),
    doc_count INTEGER NOT NULL CHECK (doc_count >= 0),
    PRIMARY KEY (run_id, shard_id)
);

CREATE TABLE IF NOT EXISTS query_results (
    run_id      BIGINT NOT NULL
                REFERENCES search_runs (run_id)
                ON DELETE CASCADE,
    query_id    TEXT NOT NULL,
    cache_state TEXT NOT NULL CHECK (cache_state IN ('hit', 'miss')),
    cost        INTEGER NOT NULL CHECK (cost >= 0),
    doc_count   INTEGER NOT NULL CHECK (doc_count >= 0),
    PRIMARY KEY (run_id, query_id)
);

CREATE TABLE IF NOT EXISTS capacity_snapshots (
    snapshot_id BIGSERIAL PRIMARY KEY,
    run_id      BIGINT NOT NULL
                REFERENCES search_runs (run_id)
                ON DELETE CASCADE,
    label       TEXT NOT NULL,
    report_json TEXT NOT NULL,
    digest      CHAR(64) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, label)
);

CREATE INDEX IF NOT EXISTS search_runs_seed_idx
    ON search_runs (seed);

CREATE INDEX IF NOT EXISTS query_results_state_idx
    ON query_results (cache_state);
