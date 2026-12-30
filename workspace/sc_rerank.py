# SPDX-License-Identifier: MIT
"""Second stage reranking with feature weights.

Candidates arrive with a base score from first stage retrieval and a
set of named features such as freshness, quality, and personal
affinity. Reranking combines the features with published weights and
returns rows carrying the document id, the combined score, a degraded
flag, and a trace list describing how the row was produced.
"""

from sc_validation import validate_weights


def rerank(candidates, feature_weights):
    """Score and order candidates by their weighted features.

    The current policy sums weight times value over the features a
    candidate carries and orders by that total. Rows report a clear
    degraded flag and an empty trace.
    """
    weights = validate_weights(feature_weights)
    output = []
    for candidate in candidates:
        features = dict(candidate.get("features", {}) or {})
        score = sum(
            weights.get(name, 0.0) * float(value)
            for name, value in features.items()
        )
        output.append({
            "doc_id": str(candidate["doc_id"]),
            "score": round(score, 6),
            "degraded": False,
            "trace": [],
        })
    output.sort(key=lambda row: -row["score"])
    return output


def feature_coverage(candidate, feature_weights):
    """Return the fraction of weighted features a candidate carries."""
    weights = validate_weights(feature_weights)
    if not weights:
        return 1.0
    features = dict(candidate.get("features", {}) or {})
    present = [name for name in weights if name in features]
    return round(len(present) / len(weights), 6)


def missing_features(candidate, feature_weights):
    """Return weighted feature names absent from one candidate."""
    weights = validate_weights(feature_weights)
    features = dict(candidate.get("features", {}) or {})
    return [name for name in weights if name not in features]


def rerank_summary(candidates, feature_weights, rows):
    """Describe a rerank outcome for operator reports."""
    return {
        "candidates": len(list(candidates)),
        "features": sorted(validate_weights(feature_weights)),
        "degraded_rows": sum(1 for row in rows if row["degraded"]),
        "top_doc_id": rows[0]["doc_id"] if rows else None,
        "top_score": rows[0]["score"] if rows else None,
        "trace_entries": sum(len(row["trace"]) for row in rows),
    }


def sample_candidates():
    """Return a small deterministic candidate set for probes."""
    return [
        {"doc_id": "probe-a", "base_score": 0.40,
         "features": {"freshness": 0.9, "quality": 0.8,
                      "personal": 0.5}},
        {"doc_id": "probe-b", "base_score": 0.35,
         "features": {"quality": 0.95}},
        {"doc_id": "probe-c", "base_score": 0.30, "features": {}},
    ]
