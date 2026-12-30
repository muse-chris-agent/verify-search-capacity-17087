# SPDX-License-Identifier: MIT
"""Shared vocabulary and fixed figures for the search capacity package.

Every other module reads its category names, tenant names, token
vocabulary, hot query terms, and cost weights from here so the whole
package prices and labels work in one consistent way. The figures are
plain data. Nothing in this module reads the environment or keeps
mutable state between calls.
"""

CATEGORIES = ("books", "games", "home", "music", "sports", "tools")

TENANTS = ("tenant-a", "tenant-b", "tenant-c")

VOCAB = (
    "alpha", "bravo", "cedar", "delta", "ember", "flint", "grove",
    "harbor", "iris", "juniper", "kepler", "lumen", "maple", "north",
    "onyx", "pine", "quartz", "ridge", "solar", "tundra", "umbra",
    "velvet", "willow", "xenon", "yonder", "zephyr", "atlas", "birch",
    "cobalt", "drift", "echo", "fjord", "garnet", "haven", "indigo",
    "jasper", "karma", "lagoon", "mosaic", "nectar",
)

HOT_TERMS = (
    "alpha", "cedar", "ember", "harbor",
    "kepler", "lumen", "quartz", "solar",
)

COST_WEIGHTS = {
    "posting_read": 3,
    "doc_fetch": 11,
    "score_doc": 5,
    "rerank_feature": 7,
    "cache_hit": 1,
    "cache_miss": 13,
    "segment_scan": 17,
}

DOC_FIELDS = ("doc_id", "title", "body", "category", "tenant")

QUERY_FIELDS = ("query_id", "text", "tick", "category")

DEFAULT_NUM_SHARDS = 4
DEFAULT_TOP_K = 10
DEFAULT_CACHE_CAPACITY = 16
DEFAULT_HOT_THRESHOLD = 2
DEFAULT_SEED = 17087
DEFAULT_N_DOCS = 300
DEFAULT_N_QUERIES = 120
CACHE_TTL_SECONDS = 3600
MAX_DOCS_PER_RUN = 5000
MAX_QUERIES_PER_RUN = 2000
MAX_SHARDS_PER_RUN = 32

BUDGET_KEYS = ("cost_p95", "load_spread", "min_hit_rate")

RERANK_FEATURES = ("freshness", "quality", "personal")

RECALL_CHANNELS = ("text", "vector", "graph")


def category_at(position):
    """Return the category label for a rotating document position."""
    return CATEGORIES[int(position) % len(CATEGORIES)]


def tenant_at(position):
    """Return the tenant label for a rotating document position."""
    return TENANTS[int(position) % len(TENANTS)]


def vocab_word(position):
    """Return one vocabulary word by position, wrapping around."""
    return VOCAB[int(position) % len(VOCAB)]


def hot_term_at(position):
    """Return one hot query term by position, wrapping around."""
    return HOT_TERMS[int(position) % len(HOT_TERMS)]


def cost_weight(name):
    """Return the fixed price of one named operation component."""
    return COST_WEIGHTS[name]


def known_cost_components():
    """Return the sorted names the cost model knows how to price."""
    return sorted(COST_WEIGHTS)


def constants_summary():
    """Describe the shared constants for operator facing reports."""
    return {
        "categories": list(CATEGORIES),
        "tenants": list(TENANTS),
        "vocab_size": len(VOCAB),
        "hot_terms": list(HOT_TERMS),
        "cost_weights": dict(COST_WEIGHTS),
        "doc_fields": list(DOC_FIELDS),
        "default_num_shards": DEFAULT_NUM_SHARDS,
        "default_cache_capacity": DEFAULT_CACHE_CAPACITY,
        "budget_keys": list(BUDGET_KEYS),
    }
