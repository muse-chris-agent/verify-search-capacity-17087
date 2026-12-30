# SPDX-License-Identifier: MIT
"""Operator diagnostics over capacity reports and service state.

Diagnostics turn a capacity report into a short list of plain
observations: how wide the shard spread is, how the cache is
behaving, where replay cost concentrates, and which modules the
service stack exercised. The figures are recomputed from the report
itself so the summary can never drift from the numbers it describes.
"""


def spread_band(load_spread):
    """Name the balance band for one shard load spread."""
    spread = int(load_spread)
    if spread <= 1:
        return "even"
    if spread <= 10:
        return "close"
    if spread <= 40:
        return "uneven"
    return "skewed"


def hit_rate_band(hit_rate):
    """Name the cache behaviour band for one hit rate."""
    rate = float(hit_rate)
    if rate >= 0.6:
        return "warm"
    if rate >= 0.3:
        return "mixed"
    if rate > 0:
        return "cool"
    return "cold"


def diagnose_report(report):
    """Return plain observations about one capacity report."""
    cache = report.get("cache", {})
    notes = [
        "shard spread %d reads as %s" % (
            int(report.get("load_spread", 0)),
            spread_band(report.get("load_spread", 0))),
        "cache hit rate %.3f reads as %s" % (
            float(cache.get("hit_rate", 0.0)),
            hit_rate_band(cache.get("hit_rate", 0.0))),
        "replay cost p95 %s with max %s over %d queries" % (
            report.get("cost_p95"), report.get("cost_max"),
            int(report.get("queries", 0))),
        "index holds %d documents across %d shards" % (
            int(report.get("total_docs", 0)),
            len(report.get("shard_loads", []))),
    ]
    return notes


def module_inventory(module_names):
    """Describe the module set a service stack exercised."""
    names = sorted(str(name) for name in module_names)
    return {
        "modules": names,
        "module_count": len(names),
        "entrypoint": "searchcap",
        "strategy_modules": [
            name for name in names if name.startswith("sc_")],
    }


def health_summary(health):
    """Compress a health payload into one operator line."""
    return "status %s database %s cache %s" % (
        health.get("status"), health.get("database"),
        health.get("cache"))


def diagnostics_summary(report, module_names, health=None):
    """Bundle report notes, module inventory, and health text."""
    summary = {
        "notes": diagnose_report(report),
        "spread_band": spread_band(report.get("load_spread", 0)),
        "hit_rate_band": hit_rate_band(
            report.get("cache", {}).get("hit_rate", 0.0)),
        "inventory": module_inventory(module_names),
    }
    if health is not None:
        summary["health"] = health_summary(health)
    return summary
