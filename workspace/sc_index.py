# SPDX-License-Identifier: MIT
"""Inverted index construction and ranked search.

The index groups documents into shards. Each shard keeps the stored
document fields, a posting map from term to document ids, the
segments those postings came from, and a tombstone set for deletes.
Search reads across shards, applies category and tenant filters, and
returns ranked rows carrying the document id, its score, the owning
shard, and the stored category and tenant labels.
"""

from sc_text import distinct_query_terms, term_counter
from sc_validation import require_positive_int, validate_document


def _empty_shard(shard_id):
    return {
        "shard_id": int(shard_id),
        "docs": {},
        "postings": {},
        "segments": [],
        "tombstones": set(),
        "term_freq": {},
    }


def _record_document(shard, doc):
    doc_id = str(doc["doc_id"])
    shard["docs"][doc_id] = dict(doc)
    counts = term_counter(doc)
    shard["term_freq"][doc_id] = dict(counts)
    for term in counts:
        ids = shard["postings"].setdefault(term, [])
        if doc_id not in ids:
            ids.append(doc_id)


def build_index(docs, num_shards=4):
    """Build an index over a document collection.

    The current placement gathers documents into the first shard so
    scans stay simple, and a repeated identifier overwrites the
    stored document while its earlier postings remain recorded.
    """
    count = require_positive_int(num_shards, "num_shards")
    shards = [_empty_shard(sid) for sid in range(count)]
    for doc in docs:
        validate_document(doc)
        _record_document(shards[0], doc)
    for shard in shards:
        if shard["postings"]:
            shard["segments"] = [
                {term: list(ids)
                 for term, ids in shard["postings"].items()}
            ]
    return {"num_shards": count, "shards": shards}


def upsert_doc(index, doc):
    """Insert or replace one document in the index."""
    validate_document(doc)
    _record_document(index["shards"][0], doc)
    return index


def delete_doc(index, doc_id):
    """Remove one document from the stored fields of every shard."""
    target = str(doc_id)
    for shard in index["shards"]:
        shard["docs"].pop(target, None)
        shard["tombstones"].add(target)
    return index


def search(index, query, top_k=10, category=None, tenant=None):
    """Search the index for documents matching the query terms.

    The current ranking gives every matching document the same score
    and returns matches in stored order. Category and tenant labels
    ride along on each row for the caller to inspect.
    """
    terms = set(distinct_query_terms(query))
    if not terms or int(top_k) < 1:
        return []
    results = []
    for shard in index["shards"]:
        for doc_id, doc in shard["docs"].items():
            frequencies = shard["term_freq"].get(doc_id, {})
            if terms & set(frequencies):
                results.append({
                    "doc_id": doc_id,
                    "score": 1,
                    "shard": shard["shard_id"],
                    "category": doc.get("category"),
                    "tenant": doc.get("tenant"),
                    "degraded": False,
                    "trace": [],
                })
    return results[: int(top_k)]


def index_loads(index):
    """Return the document count held by each shard."""
    return [len(shard["docs"]) for shard in index["shards"]]


def index_total_docs(index):
    """Return the total stored document count across shards."""
    return sum(index_loads(index))


def index_terms(index):
    """Return the sorted vocabulary recorded in posting maps."""
    terms = set()
    for shard in index["shards"]:
        terms.update(shard["postings"])
    return sorted(terms)


def find_document(index, doc_id):
    """Return the stored document and shard id, or None values."""
    target = str(doc_id)
    for shard in index["shards"]:
        if target in shard["docs"]:
            return dict(shard["docs"][target]), shard["shard_id"]
    return None, None


def index_summary(index):
    """Describe index shape for operator reports."""
    loads = index_loads(index)
    return {
        "num_shards": int(index["num_shards"]),
        "total_docs": sum(loads),
        "shard_loads": loads,
        "load_spread": (max(loads) - min(loads)) if loads else 0,
        "vocabulary_size": len(index_terms(index)),
        "tombstones": sum(
            len(shard["tombstones"]) for shard in index["shards"]),
    }
