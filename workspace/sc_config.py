# SPDX-License-Identifier: MIT
"""Operator stack configuration from the environment.

The compose stack configures Postgres through the PGHOST family of
variables and Redis through the REDIS_HOST family. When those hosts
are absent the service layer runs its offline path and says so in
health output. REQUIRE_LIVE_INFRA marks environments where the live
services must be present for health to report ready.
"""

import os

from sc_constants import CACHE_TTL_SECONDS


def _int_from(env, name, fallback):
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return int(fallback)
    return int(raw)


class ServiceConfig:
    """Connection settings for the database, cache, and HTTP API."""

    def __init__(self, environ=None):
        env = dict(os.environ if environ is None else environ)
        self.pg_host = env.get("PGHOST") or None
        self.pg_port = _int_from(env, "PGPORT", 5432)
        self.pg_database = env.get("PGDATABASE") or "searchcap"
        self.pg_user = env.get("PGUSER") or "searchcap"
        self.pg_password = env.get("PGPASSWORD") or ""
        self.redis_host = env.get("REDIS_HOST") or None
        self.redis_port = _int_from(env, "REDIS_PORT", 6379)
        self.redis_db = _int_from(env, "REDIS_DB", 0)
        self.redis_password = env.get("REDIS_PASSWORD") or None
        self.api_host = env.get("API_HOST") or "0.0.0.0"
        self.api_port = _int_from(env, "API_PORT", 8080)
        self.require_live_infra = env.get("REQUIRE_LIVE_INFRA") == "1"
        self.cache_ttl_seconds = _int_from(
            env, "CACHE_TTL_SECONDS", CACHE_TTL_SECONDS)

    @classmethod
    def from_environ(cls, environ=None):
        """Build a config from the process environment or a mapping."""
        return cls(environ=environ)

    def postgres_parts(self):
        """Return pg8000 connection parts, or None when unconfigured."""
        if not self.pg_host:
            return None
        return {
            "host": self.pg_host,
            "port": self.pg_port,
            "database": self.pg_database,
            "user": self.pg_user,
            "password": self.pg_password,
        }

    def redis_parts(self):
        """Return redis-py connection parts, or None when absent."""
        if not self.redis_host:
            return None
        return {
            "host": self.redis_host,
            "port": self.redis_port,
            "db": self.redis_db,
            "password": self.redis_password,
        }

    def describe(self):
        """Describe configuration without exposing any secret value."""
        return {
            "postgres_configured": self.pg_host is not None,
            "postgres_host": self.pg_host,
            "postgres_port": self.pg_port,
            "postgres_database": self.pg_database,
            "postgres_user": self.pg_user,
            "redis_configured": self.redis_host is not None,
            "redis_host": self.redis_host,
            "redis_port": self.redis_port,
            "redis_db": self.redis_db,
            "api_host": self.api_host,
            "api_port": self.api_port,
            "require_live_infra": self.require_live_infra,
            "cache_ttl_seconds": self.cache_ttl_seconds,
        }


def config_summary(config=None):
    """Describe one config, defaulting to the process environment."""
    chosen = config or ServiceConfig.from_environ()
    return chosen.describe()
