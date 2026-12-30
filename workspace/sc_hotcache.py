# SPDX-License-Identifier: MIT
"""Redis cache for search capacity run records.

When REDIS_HOST is configured every operation goes through a real
redis.Redis TCP client: ping for health, setex with a TTL for run
payloads, get for reads, delete for eviction, and sadd plus
sismember for the run index set. Each live client is closed in a
finally block. Without a configured host the same interface is
backed by process memory with monotonic expiry, so offline checks
exercise the identical service code path. A payload already cached
byte for byte is not written a second time.
"""

import json
import time
from contextlib import contextmanager

try:
    import redis
except ImportError:
    redis = None

from sc_config import ServiceConfig
from sc_db import PersistenceError


class RunCache:
    """Cache run JSON under searchcap keys with an index set."""

    key_prefix = "searchcap:run:"
    index_key = "searchcap:runs"

    def __init__(self, config=None, client_factory=None):
        self.config = config or ServiceConfig()
        self._client_factory = client_factory
        self._memory = {}
        self._memory_index = set()
        self.write_count = 0

    @property
    def configured(self):
        return self.config.redis_parts() is not None

    def describe(self):
        parts = self.config.redis_parts()
        if parts is None:
            return {"configured": False, "driver": "redis",
                    "backend": "memory", "index_key": self.index_key}
        return {
            "configured": True,
            "driver": "redis",
            "backend": "redis",
            "host": parts["host"],
            "port": parts["port"],
            "db": parts["db"],
            "ttl_seconds": self.config.cache_ttl_seconds,
            "index_key": self.index_key,
        }

    def key_for(self, seed):
        return "%s%d" % (self.key_prefix, int(seed))

    def member_for(self, seed):
        return "%d" % int(seed)

    def _client(self):
        parts = self.config.redis_parts()
        if parts is None:
            raise PersistenceError("redis is not configured")
        if self._client_factory is not None:
            return self._client_factory(parts)
        if redis is None:
            raise PersistenceError(
                "redis driver is not installed in this environment")
        return redis.Redis(
            host=parts["host"],
            port=parts["port"],
            db=parts["db"],
            password=parts["password"],
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
            health_check_interval=0,
        )

    @contextmanager
    def connection(self):
        client = self._client()
        try:
            yield client
        finally:
            client.close()

    def _live(self, operation, func):
        try:
            with self.connection() as client:
                return func(client)
        except PersistenceError:
            raise
        except Exception as exc:
            raise PersistenceError(
                "redis %s failed: %s" % (operation, exc))

    def ping(self):
        """True when the configured cache answers, or offline."""
        if not self.configured:
            return True
        return bool(self._live("ping", lambda client: client.ping()))

    def put_payload(self, key, member, payload, ttl_seconds=None):
        """Store one JSON payload; True when bytes actually changed."""
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        ttl = int(ttl_seconds or self.config.cache_ttl_seconds)
        if self.configured:
            def write(client):
                existing = client.get(key)
                changed = existing != text
                if changed:
                    client.setex(key, ttl, text)
                    self.write_count += 1
                if member is not None and not client.sismember(
                        self.index_key, member):
                    client.sadd(self.index_key, member)
                return changed
            return self._live("payload write", write)
        current = self._memory.get(key)
        changed = current is None or current[0] != text
        if changed:
            self._memory[key] = (text, time.monotonic() + ttl)
            self.write_count += 1
        if member is not None:
            self._memory_index.add(member)
        return changed

    def get_payload(self, key):
        """Return one cached JSON payload, or None on a miss."""
        if self.configured:
            text = self._live(
                "payload read", lambda client: client.get(key))
            return json.loads(text) if text else None
        current = self._memory.get(key)
        if current is None:
            return None
        text, expires_at = current
        if expires_at <= time.monotonic():
            self._memory.pop(key, None)
            return None
        return json.loads(text)

    def delete_payload(self, key, member=None):
        """Delete one payload and optionally its index member."""
        if self.configured:
            def remove(client):
                removed = client.delete(key)
                if member is not None:
                    client.srem(self.index_key, member)
                return int(removed)
            return self._live("payload delete", remove)
        removed = 1 if self._memory.pop(key, None) is not None else 0
        if member is not None:
            self._memory_index.discard(member)
        return removed

    def put_run(self, payload, ttl_seconds=None):
        """Cache one run record under its seed key."""
        seed = payload["seed"]
        return self.put_payload(
            self.key_for(seed), self.member_for(seed), payload,
            ttl_seconds=ttl_seconds)

    def get_run(self, seed):
        """Return the cached run record for a seed, or None."""
        return self.get_payload(self.key_for(seed))

    def delete_run(self, seed):
        """Evict the cached run record for a seed."""
        return self.delete_payload(
            self.key_for(seed), self.member_for(seed))

    def ttl(self, seed):
        """Return remaining seconds for a cached run key."""
        key = self.key_for(seed)
        if self.configured:
            return int(self._live(
                "ttl read", lambda client: client.ttl(key)))
        current = self._memory.get(key)
        if current is None:
            return -2
        remaining = int(current[1] - time.monotonic())
        return remaining if remaining > 0 else -2

    def index_members(self):
        """Return the sorted seed members in the run index set."""
        if self.configured:
            members = self._live(
                "index read",
                lambda client: client.smembers(self.index_key))
            return sorted(str(item) for item in members)
        return sorted(self._memory_index)

    def is_indexed(self, seed):
        """True when a seed is present in the run index set."""
        member = self.member_for(seed)
        if self.configured:
            return bool(self._live(
                "index check",
                lambda client: client.sismember(self.index_key, member)))
        return member in self._memory_index

    def close(self):
        """Live clients close per operation; memory state is kept."""
        return None


def cache_backend_summary(cache):
    """Describe one run cache for operator reports."""
    info = cache.describe()
    info["write_count"] = cache.write_count
    info["indexed_runs"] = cache.index_members()
    return info
