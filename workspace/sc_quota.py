# SPDX-License-Identifier: MIT
"""Recall quota allocation across retrieval channels.

Each channel reports how many candidates it could usefully return.
The allocator divides a total budget across channels and returns an
integer allocation for every channel name it was given, including
channels that end up with a zero share.
"""

from sc_validation import validate_demands


def recall_quotas(demands, total_budget, min_guarantee=1):
    """Divide a recall budget across channels.

    The current policy splits the budget into equal shares, one per
    channel, and records the minimum guarantee for reporting. A zero
    or negative budget allocates zero to every channel.
    """
    cleaned = validate_demands(demands)
    quotas = {name: 0 for name in sorted(cleaned)}
    budget = int(total_budget)
    if budget <= 0 or not quotas:
        return quotas
    share = budget // len(quotas)
    for name in quotas:
        quotas[name] = share
    return quotas


def quota_total(quotas):
    """Return the summed allocation across channels."""
    return sum(int(value) for value in dict(quotas).values())


def quota_shares(quotas):
    """Return each channel share of the total allocation."""
    total = quota_total(quotas)
    if total <= 0:
        return {name: 0.0 for name in sorted(quotas)}
    return {
        name: round(int(quotas[name]) / total, 6)
        for name in sorted(quotas)
    }


def unmet_demand(demands, quotas):
    """Return demand left uncovered by an allocation, per channel."""
    cleaned = validate_demands(demands)
    return {
        name: max(0, cleaned[name] - int(quotas.get(name, 0)))
        for name in sorted(cleaned)
    }


def quota_summary(demands, quotas):
    """Describe an allocation against the demand that produced it."""
    cleaned = validate_demands(demands)
    return {
        "channels": sorted(cleaned),
        "demands": {name: cleaned[name] for name in sorted(cleaned)},
        "quotas": {name: int(quotas.get(name, 0))
                   for name in sorted(cleaned)},
        "total_demand": sum(cleaned.values()),
        "total_allocated": quota_total(quotas),
        "shares": quota_shares(quotas),
        "unmet": unmet_demand(cleaned, quotas),
    }
