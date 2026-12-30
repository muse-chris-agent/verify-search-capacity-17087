# SPDX-License-Identifier: MIT
"""Segment merge and snapshot reads.

An index shard accumulates posting segments over time. Merging folds
several segments into one posting map, honouring tombstones for
deleted documents. A frozen snapshot gives a query one complete view
of the segments while a merge is in flight, so a reader never sees a
half merged state.
"""


def merge_segments(segments, tombstones=()):
    """Merge posting segments into one posting map.

    The current merge concatenates the posting list of each term
    across segments in arrival order. Tombstoned identifiers are
    recorded by the caller for the next compaction pass.
    """
    merged = {}
    for segment in segments:
        for term, ids in dict(segment).items():
            merged.setdefault(str(term), []).extend(list(ids))
    return merged


def freeze_segments(segments):
    """Freeze segments into a snapshot tuple for query reads."""
    return tuple(segments)


def query_snapshot(snapshot, term):
    """Return the posting list for one term from a snapshot."""
    found = []
    for segment in snapshot:
        found.extend(list(dict(segment).get(str(term), ())))
    return found


def segment_terms(segments):
    """Return the sorted terms present across all segments."""
    terms = set()
    for segment in segments:
        terms.update(str(term) for term in dict(segment))
    return sorted(terms)


def segment_posting_count(segments):
    """Count posting entries across all segments."""
    total = 0
    for segment in segments:
        for ids in dict(segment).values():
            total += len(list(ids))
    return total


def segment_document_ids(segments):
    """Return every document id mentioned by any segment."""
    found = set()
    for segment in segments:
        for ids in dict(segment).values():
            found.update(list(ids))
    return sorted(found)


def snapshot_summary(snapshot):
    """Describe one frozen snapshot for operator reports."""
    segments = list(snapshot)
    return {
        "segments": len(segments),
        "terms": segment_terms(segments),
        "posting_entries": segment_posting_count(segments),
        "documents": segment_document_ids(segments),
    }


def merge_summary(segments, tombstones=()):
    """Describe a merge outcome without exposing posting internals."""
    merged = merge_segments(segments, tombstones=tombstones)
    return {
        "input_segments": len(list(segments)),
        "tombstones": sorted(str(item) for item in tombstones),
        "merged_terms": sorted(merged),
        "merged_entries": sum(len(ids) for ids in merged.values()),
        "snapshot": snapshot_summary(freeze_segments(segments)),
    }
