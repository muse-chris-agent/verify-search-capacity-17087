# Integrity audit

Version v3.0.0.

## Boundary

The solve compose service uses the version pinned base image with no
build context, mounts only workspace/, and runs with no network,
a read only root filesystem, dropped capabilities, and
no-new-privileges as a non root user, so solver code cannot read verifier material
or reach the database, cache, or API services. The task image
copies only
requirements.lock, workspace/, db/init/, fixtures/, and
instruction.md. Verifier material stays outside the image and
outside the solve mount.

## Import and surface checks

Integrity checks in the test suite keep the workspace import graph
inside the Python standard library plus the locked pg8000 and redis
drivers and the first party modules. The whitelist is built from
sys.stdlib_module_names with a small banned set removed, so common
standard library modules such as tempfile and pathlib stay
available. Checks also require the real driver and server surface:
pg8000.dbapi.connect, redis.Redis, ThreadingHTTPServer, finally
block connection closing, and live ping, setex, get, delete, and
sadd calls. Hidden directory path strings, memorized fixture
identifiers, secret shaped strings, dynamic code execution, and
unseeded randomness or clock reads are rejected in workspace code.

## Package shape

The starter package carries at least fourteen modules and at least
fifty five kilobytes of business source. The entry point imports
every module and the stack check exercises every module at runtime.
The database schema is a single file under db/init/ and no file in
the package, schema, or fixture set duplicates another by content
hash.

## Verification evidence

qa_artifacts/verify_all.sh stages the starter, reference, and
alternative implementations in isolated copies and proves the
starter fails while both implementations pass. It then runs
negative controls, mutation testing, milestone replay, and the
SPDX scan, asserts that no fabricated trial artifacts are present,
and verifies the checksum manifest. Live evidence comes from
docker compose run --rm verify, where the live integration checks
connect directly to Postgres, Redis, and the HTTP API.
