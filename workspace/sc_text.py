# SPDX-License-Identifier: MIT
"""Text handling for documents and queries.

Documents arrive with a title and a body. Indexing reads the two
fields together, and queries go through the same token pipeline so a
term written by a document author and a term typed by a searcher land
in the same vocabulary space. Term frequencies are counted per
document because ranking sums the frequency of each distinct query
term.
"""

from collections import Counter

_EDGE_PUNCTUATION = ".,;:!?()[]{}\"'`"


def tokenize(text):
    """Split text into lowercase tokens in reading order.

    The current pipeline lowercases the input, splits on whitespace,
    and trims punctuation from the edges of each piece. Empty and
    punctuation only input produces an empty list.
    """
    if not text:
        return []
    tokens = []
    for piece in str(text).lower().split():
        cleaned = piece.strip(_EDGE_PUNCTUATION)
        if cleaned:
            tokens.append(cleaned)
    return tokens


def document_text(doc):
    """Join the searchable fields of one document into one string."""
    title = str(doc.get("title", "") or "")
    body = str(doc.get("body", "") or "")
    if title and body:
        return title + " " + body
    return title or body


def term_counter(doc):
    """Count how often each term occurs in one document."""
    return Counter(tokenize(document_text(doc)))


def term_frequencies(doc):
    """Return term frequencies for one document as a plain dict."""
    return dict(term_counter(doc))


def distinct_query_terms(query):
    """Return the distinct query terms in first seen order."""
    seen = []
    for term in tokenize(query):
        if term not in seen:
            seen.append(term)
    return seen


def normalize_query(query):
    """Return the canonical cache key form of a query string."""
    return " ".join(distinct_query_terms(query))


def document_length(doc):
    """Return the token count of one document."""
    return sum(term_counter(doc).values())


def vocabulary_of(docs):
    """Return the sorted vocabulary across a document collection."""
    words = set()
    for doc in docs:
        words.update(term_counter(doc))
    return sorted(words)


def most_common_terms(docs, limit=8):
    """Return the most frequent terms across a collection."""
    totals = Counter()
    for doc in docs:
        totals.update(term_counter(doc))
    ranked = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
    return [
        {"term": term, "count": count}
        for term, count in ranked[: int(limit)]
    ]


def text_summary(docs):
    """Summarize token statistics for a document collection."""
    lengths = [document_length(doc) for doc in docs]
    return {
        "documents": len(docs),
        "vocabulary_size": len(vocabulary_of(docs)),
        "total_tokens": sum(lengths),
        "average_length": (
            round(sum(lengths) / len(lengths), 4) if lengths else 0.0),
        "most_common": most_common_terms(docs, limit=5),
        "sample_tokens": tokenize("Alpha, cedar harbor"),
    }
