# SPDX-License-Identifier: MIT
"""HTTP API over the search capacity service.

SearchApi holds the route logic so checks can call it directly.
make_server binds that logic to a ThreadingHTTPServer listening on
a real TCP port. Contract behavior comes from the injected business
object inside the service, normally the searchcap facade module, so
the HTTP layer always runs the current public implementation.
Health performs a real Postgres SELECT 1 through pg8000 and a real
Redis PING whenever those hosts are configured, and reports each
side separately.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from sc_config import ServiceConfig
from sc_constants import constants_summary
from sc_db import PersistenceError
from sc_diagnostics import module_inventory
from sc_persistence import SearchRunService


class SearchApi:
    """Route logic for health, catalog, search runs, and reads."""

    def __init__(self, business, config=None, service=None,
                 persistence_enabled=True):
        self.config = config or ServiceConfig()
        self.service = service or SearchRunService(
            business, config=self.config,
            persistence_enabled=persistence_enabled)
        self.business = business

    @property
    def db(self):
        return self.service.db

    @property
    def cache(self):
        return self.service.cache

    def handle(self, method, path, payload=None):
        """Dispatch one request and return status plus JSON body."""
        payload = payload or {}
        if not isinstance(payload, dict):
            return 400, {"error": "invalid_json_object"}
        try:
            if method == "GET" and path == "/health":
                return self.service.health()
            if method == "GET" and path == "/catalog":
                return 200, self._catalog()
            if method == "POST" and path == "/search-run":
                return 200, self.service.run_search(payload)
            if method == "GET" and path.startswith("/runs/"):
                return self._get_run(path[len("/runs/"):])
            return 404, {"error": "not_found", "path": path}
        except PersistenceError as exc:
            return 503, {"error": "persistence_failed",
                         "detail": str(exc)}
        except (ValueError, TypeError) as exc:
            return 422, {"error": "invalid_request",
                         "detail": str(exc)}

    def _catalog(self):
        names = list(getattr(self.business, "SERVICE_MODULES", []))
        return {
            "constants": constants_summary(),
            "inventory": module_inventory(names),
            "routes": [
                "GET /health", "GET /catalog",
                "POST /search-run", "GET /runs/{seed}",
            ],
            "config": self.config.describe(),
        }

    def _get_run(self, tail):
        piece = unquote(tail).strip("/")
        try:
            seed = int(piece)
        except ValueError:
            return 404, {"error": "run_not_found", "path": tail}
        record = self.service.get_run(seed)
        if record is None:
            return 404, {"error": "run_not_found", "seed": seed}
        return 200, record


def make_handler(api):
    """Build a request handler class bound to one SearchApi."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            return None

        def _reply(self, status, body):
            data = json.dumps(body, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _payload(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))

        def do_GET(self):
            path = urlparse(self.path).path
            status, body = api.handle("GET", path)
            self._reply(status, body)

        def do_POST(self):
            path = urlparse(self.path).path
            try:
                payload = self._payload()
            except (ValueError, UnicodeDecodeError) as exc:
                self._reply(400, {"error": "invalid_json",
                                  "detail": str(exc)})
                return
            status, body = api.handle("POST", path, payload)
            self._reply(status, body)

    return Handler


def make_server(host, port, business, config=None, api=None,
                persistence_enabled=True):
    """Create a ThreadingHTTPServer serving the search API."""
    chosen = api or SearchApi(
        business, config=config,
        persistence_enabled=persistence_enabled)
    server = ThreadingHTTPServer((str(host), int(port)),
                                 make_handler(chosen))
    server.daemon_threads = True
    server.search_api = chosen
    return server


def serve(host, port, business, config=None):
    """Serve the search API until the process is stopped."""
    server = make_server(host, port, business, config=config)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


def api_summary(api):
    """Describe one API object for operator reports."""
    return {
        "config": api.config.describe(),
        "db": api.db.describe(),
        "cache": api.cache.describe(),
        "routes": [
            "GET /health", "GET /catalog",
            "POST /search-run", "GET /runs/{seed}",
        ],
    }
