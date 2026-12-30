# SPDX-License-Identifier: MIT
"""Query stream replay through the cache and index.

Replay walks a query stream in order. Each query consults the result
cache first, and a miss runs the search and offers the result list
back to the cache. Every row records the query id, the returned
document ids, the deterministic cost, and whether the cache served
the answer, so two replays from fresh state can be compared row by
row.
"""

from sc_cost import cost_for_replay
from sc_index import search as index_search
from sc_text import distinct_query_terms, normalize_query


def replay_queries(index, queries, cache, top_k=10):
    """Replay a query stream and return one row per query."""
    rows = []
    for query in queries:
        text = str(query.get("text", ""))
        key = normalize_query(text)
        cached = cache.get(key)
        if cached is not None:
            doc_ids = list(cached)
            rows.append({
                "query_id": str(query["query_id"]),
                "doc_ids": doc_ids,
                "cost": cost_for_replay(True, len(doc_ids)),
                "cache": "hit",
            })
            continue
        results = index_search(
            index, text, top_k=int(top_k),
            category=query.get("category"))
        doc_ids = [row["doc_id"] for row in results]
        cache.put(key, list(doc_ids))
        rows.append({
            "query_id": str(query["query_id"]),
            "doc_ids": doc_ids,
            "cost": cost_for_replay(
                False, len(doc_ids),
                term_count=len(distinct_query_terms(text))),
            "cache": "miss",
        })
    return rows


def replay_costs(rows):
    """Return the cost figure of every replay row in order."""
    return [int(row["cost"]) for row in rows]


def replay_hits(rows):
    """Count rows served from the cache."""
    return sum(1 for row in rows if row["cache"] == "hit")


def replay_misses(rows):
    """Count rows that ran a fresh search."""
    return sum(1 for row in rows if row["cache"] == "miss")


def replay_summary(rows):
    """Describe a replay outcome for operator reports."""
    costs = replay_costs(rows)
    hits = replay_hits(rows)
    return {
        "queries": len(rows),
        "hits": hits,
        "misses": replay_misses(rows),
        "hit_rate": round(hits / len(rows), 6) if rows else 0.0,
        "total_cost": sum(costs),
        "average_cost": (
            round(sum(costs) / len(costs), 4) if costs else 0.0),
        "max_cost": max(costs) if costs else 0,
        "empty_results": sum(1 for row in rows if not row["doc_ids"]),
        "first_query_id": rows[0]["query_id"] if rows else None,
    }
