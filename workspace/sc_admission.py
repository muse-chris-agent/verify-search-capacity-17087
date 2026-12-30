# SPDX-License-Identifier: MIT
"""Result cache with an admission policy.

Query results are cached by normalized query text. The cache holds a
bounded number of entries and reports hits, misses, admissions,
evictions, and rejections so capacity reports can show how the
working set behaves under a replayed query stream. A hot key is one
that searchers ask for again and again, while the long tail arrives
once and rarely returns.
"""

from collections import OrderedDict

from sc_validation import require_positive_int


class AdmissionCache:
    """Bounded result cache.

    The current policy admits every value it is offered and evicts
    the least recently used entry when the cache is full. The hot
    threshold is recorded for reporting.
    """

    def __init__(self, capacity, hot_threshold=2):
        self.capacity = require_positive_int(capacity, "capacity")
        self.hot_threshold = require_positive_int(
            hot_threshold, "hot_threshold")
        self._entries = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.admissions = 0
        self.evictions = 0
        self.rejected = 0

    def get(self, key):
        """Return a cached value, counting the hit or the miss."""
        if key in self._entries:
            self.hits += 1
            self._entries.move_to_end(key)
            return self._entries[key]
        self.misses += 1
        return None

    def put(self, key, value):
        """Store one value, evicting least recently used entries."""
        while (len(self._entries) >= self.capacity
               and key not in self._entries):
            self._entries.popitem(last=False)
            self.evictions += 1
        self._entries[key] = value
        self._entries.move_to_end(key)
        self.admissions += 1
        return True

    def __contains__(self, key):
        return key in self._entries

    def __len__(self):
        return len(self._entries)

    def keys(self):
        """Return resident keys from least to most recently used."""
        return list(self._entries.keys())

    def resident(self):
        """Return a shallow copy of the resident entries."""
        return dict(self._entries)

    def clear(self):
        """Drop every resident entry and reset the counters."""
        self._entries.clear()
        self.hits = 0
        self.misses = 0
        self.admissions = 0
        self.evictions = 0
        self.rejected = 0

    def stats(self):
        """Report counters and the current resident size."""
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": (self.hits / total) if total else 0.0,
            "admissions": self.admissions,
            "evictions": self.evictions,
            "rejected": self.rejected,
            "size": len(self._entries),
            "capacity": self.capacity,
        }


def cache_summary(cache):
    """Describe one cache for operator reports."""
    stats = cache.stats()
    return {
        "capacity": stats["capacity"],
        "size": stats["size"],
        "hit_rate": round(stats["hit_rate"], 6),
        "hot_threshold": cache.hot_threshold,
        "resident_keys": cache.keys(),
        "stats": stats,
    }


def warm_cache(cache, pairs, rounds=1):
    """Offer key value pairs to a cache for a number of rounds."""
    for _ in range(int(rounds)):
        for key, value in pairs:
            cache.get(key)
            cache.put(key, value)
    return cache
