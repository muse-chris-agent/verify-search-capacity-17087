# SPDX-License-Identifier: MIT
"""Seeded synthetic corpus and query stream generation.

Capacity checks replay synthetic documents and queries instead of
real user data. Documents carry exactly the five published fields.
The query stream draws from the shared vocabulary, and the seed is
recorded on the returned mapping so a run can be identified later.
"""

import random

from sc_constants import CATEGORIES, HOT_TERMS, TENANTS, VOCAB
from sc_text import most_common_terms, vocabulary_of
from sc_validation import require_non_negative_int

_STREAM_SEED = 1234


def generate_corpus(seed, n_docs, n_queries):
    """Generate a synthetic corpus and query stream.

    The current stream draws from a fixed internal sequence and
    records the requested seed on the result. Query text is a single
    vocabulary word chosen evenly across the vocabulary.
    """
    doc_count = require_non_negative_int(n_docs, "n_docs")
    query_count = require_non_negative_int(n_queries, "n_queries")
    rng = random.Random(_STREAM_SEED)
    docs = []
    for position in range(doc_count):
        words = [rng.choice(VOCAB) for _ in range(rng.randint(4, 14))]
        docs.append({
            "doc_id": "doc-%05d" % position,
            "title": " ".join(words[:3]),
            "body": " ".join(words[3:]),
            "category": CATEGORIES[position % len(CATEGORIES)],
            "tenant": TENANTS[rng.randrange(len(TENANTS))],
        })
    queries = []
    for position in range(query_count):
        queries.append({
            "query_id": "q-%05d" % position,
            "text": rng.choice(VOCAB),
            "tick": position,
            "category": None,
        })
    return {"seed": int(seed), "docs": docs, "queries": queries}


def corpus_categories(docs):
    """Count documents per category label."""
    counts = {}
    for doc in docs:
        label = str(doc.get("category"))
        counts[label] = counts.get(label, 0) + 1
    return {name: counts[name] for name in sorted(counts)}


def corpus_tenants(docs):
    """Count documents per tenant label."""
    counts = {}
    for doc in docs:
        label = str(doc.get("tenant"))
        counts[label] = counts.get(label, 0) + 1
    return {name: counts[name] for name in sorted(counts)}


def query_term_counts(queries):
    """Count how often each query text appears in a stream."""
    counts = {}
    for query in queries:
        text = str(query.get("text", ""))
        counts[text] = counts.get(text, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [{"text": text, "count": count} for text, count in ranked]


def corpus_summary(corpus):
    """Describe a generated corpus for operator reports."""
    docs = list(corpus.get("docs", []))
    queries = list(corpus.get("queries", []))
    return {
        "seed": corpus.get("seed"),
        "documents": len(docs),
        "queries": len(queries),
        "categories": corpus_categories(docs),
        "tenants": corpus_tenants(docs),
        "vocabulary_size": len(vocabulary_of(docs)),
        "hot_terms": list(HOT_TERMS),
        "most_common_terms": most_common_terms(docs, limit=5),
        "top_query_texts": query_term_counts(queries)[:5],
        "first_doc_id": docs[0]["doc_id"] if docs else None,
        "first_query_id": queries[0]["query_id"] if queries else None,
    }
