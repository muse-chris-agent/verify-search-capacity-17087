# SPDX-License-Identifier: MIT
"""Input validation helpers shared across the package.

The public contract raises ValueError for a non positive shard count,
a non positive cache capacity, unknown or negative cost components,
and percentile requests outside the published range. Those checks
live here so each strategy module states its own rule in one line and
the error wording stays uniform for callers and operators.
"""

from sc_constants import DOC_FIELDS


def require_positive_int(value, name):
    """Return value as an int, raising ValueError when below one."""
    number = int(value)
    if number < 1:
        raise ValueError("%s must be positive" % name)
    return number


def require_non_negative_int(value, name):
    """Return value as an int, raising ValueError when below zero."""
    number = int(value)
    if number < 0:
        raise ValueError("%s must not be negative" % name)
    return number


def require_bounded_int(value, name, low, high):
    """Return value as an int inside the inclusive published range."""
    number = int(value)
    if number < low or number > high:
        raise ValueError(
            "%s must be between %d and %d" % (name, low, high))
    return number


def validate_document(doc):
    """Check one document carries the five published fields."""
    if not isinstance(doc, dict):
        raise ValueError("document must be a mapping")
    missing = [field for field in DOC_FIELDS if field not in doc]
    if missing:
        raise ValueError(
            "document is missing fields: %s" % ", ".join(missing))
    if not str(doc["doc_id"]):
        raise ValueError("doc_id must not be empty")
    return doc


def validate_documents(docs):
    """Validate a document sequence and return it as a list."""
    checked = []
    for doc in docs:
        checked.append(validate_document(doc))
    return checked


def validate_demands(demands):
    """Return recall demands as a plain dict of non negative ints."""
    cleaned = {}
    for name, amount in dict(demands).items():
        cleaned[str(name)] = require_non_negative_int(
            amount, "demand for %s" % name)
    return cleaned


def validate_weights(weights):
    """Return feature weights as a plain dict of floats."""
    cleaned = {}
    for name, amount in dict(weights).items():
        value = float(amount)
        if value < 0:
            raise ValueError("weight for %s must not be negative" % name)
        cleaned[str(name)] = value
    return cleaned


def validate_loads(loads):
    """Return shard loads as a list of non negative ints."""
    return [
        require_non_negative_int(value, "shard load") for value in loads
    ]


def validate_run_params(seed, n_docs, n_queries, num_shards):
    """Validate one operator search run request and normalize it."""
    return {
        "seed": int(seed),
        "n_docs": require_bounded_int(n_docs, "n_docs", 1, 5000),
        "n_queries": require_bounded_int(
            n_queries, "n_queries", 0, 2000),
        "num_shards": require_bounded_int(
            num_shards, "num_shards", 1, 32),
    }


def validation_summary():
    """Describe the validation surface for operator reports."""
    sample = validate_run_params(7, 10, 5, 4)
    return {
        "doc_fields": list(DOC_FIELDS),
        "sample_run_params": sample,
        "positive_check": require_positive_int(3, "sample"),
        "bounded_check": require_bounded_int(2, "sample", 1, 4),
    }
