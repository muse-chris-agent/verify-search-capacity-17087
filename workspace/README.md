# Solver workspace

Edit the package in this directory. searchcap.py is the entry point
and re-exports the public contract. The sc modules carry the
contract areas: text, sharding, index, segments, admission, quota,
rerank, rebalance, cost, corpus, replay, and report. The operator
stack modules carry configuration, Postgres persistence through
pg8000, Redis run caching, the search run service, diagnostics, and
the ThreadingHTTPServer API.

Keep every public function signature unchanged, keep behavior
deterministic with seeded data and the fixed cost model, and keep
the operator stack working. The full contract is in instruction.md
at the repository root. Run python3 -B searchcap.py stack-check
from this directory for a local operator stack report, and
python3 -B searchcap.py serve --host 127.0.0.1 --port 8080 to
serve the HTTP API locally.
