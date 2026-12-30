# SPDX-License-Identifier: MIT
"""Shard placement for document identifiers.

Placement decides which shard owns a document. The same identifier
must always land on the same shard so updates, deletes, and searches
agree about ownership, and identifiers as a group should spread over
the available shards so no single shard carries the whole corpus
while its neighbours sit idle.
"""

from sc_validation import require_positive_int


def shard_for(doc_id, num_shards):
    """Return the shard that owns one document identifier.

    The current placement hashes the identifier text with the
    interpreter hash function and reduces it modulo the shard count.
    """
    count = require_positive_int(num_shards, "num_shards")
    return hash(str(doc_id)) % count


def assignment_table(doc_ids, num_shards):
    """Map each identifier to its owning shard."""
    count = require_positive_int(num_shards, "num_shards")
    return {str(doc_id): shard_for(doc_id, count) for doc_id in doc_ids}


def placement_counts(doc_ids, num_shards):
    """Count how many identifiers land on each shard."""
    count = require_positive_int(num_shards, "num_shards")
    loads = [0] * count
    for doc_id in doc_ids:
        loads[shard_for(doc_id, count)] += 1
    return loads


def placement_spread(doc_ids, num_shards):
    """Return the gap between the fullest and emptiest shard."""
    loads = placement_counts(doc_ids, num_shards)
    if not loads:
        return 0
    return max(loads) - min(loads)


def occupied_shards(doc_ids, num_shards):
    """Return the sorted shard ids that own at least one document."""
    loads = placement_counts(doc_ids, num_shards)
    return [sid for sid, load in enumerate(loads) if load > 0]


def shard_summary(doc_ids, num_shards):
    """Describe placement balance for a set of identifiers."""
    loads = placement_counts(doc_ids, num_shards)
    total = sum(loads)
    return {
        "num_shards": int(num_shards),
        "documents": total,
        "loads": loads,
        "spread": (max(loads) - min(loads)) if loads else 0,
        "occupied": occupied_shards(doc_ids, num_shards),
        "average_load": (
            round(total / len(loads), 4) if loads else 0.0),
        "sample_assignment": assignment_table(
            list(doc_ids)[:4], num_shards),
    }
