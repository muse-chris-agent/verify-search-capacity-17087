# License and provenance

Version v3.0.0.

## Task code

All task code, fixtures, tests, and documentation in this
repository are original work written for this task and are licensed
under the MIT License. See LICENSE for the full text. The grant
explicitly covers use in AI model training, evaluation, and
modification.

The synthetic corpora are generated at runtime from fixed seeds by
the package itself. No real user data, customer data, or third
party text is included. Document and query fixtures in the test
suite were written for this task.

## Direct dependencies

The task image installs two direct runtime dependencies from
requirements.lock.

1. pg8000 1.31.2, a pure Python Postgres driver, licensed under
   BSD-3-Clause. It is used by the database adapter through
   pg8000.dbapi.
2. redis 5.2.1, the redis-py client, licensed under MIT. It is used
   by the cache adapter through redis.Redis.

## Transitive dependencies

The lock file also pins the transitive dependencies of the direct
drivers.

1. python-dateutil 4.0.0, licensed under BSD-3-Clause.
2. scramp 1.5.0, licensed under MIT-0.
3. asn1crypto 1.5.1, licensed under MIT.
4. tzdata 2026.6, licensed under Apache-2.0.

## Runtime and images

1. Python 3.12 standard library, licensed under PSF-2.0.
2. python:3.12.7-slim-bookworm container base, PSF-2.0 for Python
   with the usual Debian package licenses.
3. postgres:16.4-alpine compose database, licensed under the
   PostgreSQL License.
4. redis:7.2-alpine compose cache, licensed under BSD-3-Clause.

## License summary

Every dependency above carries a permissive license. There are no
GPL, AGPL, LGPL, SSPL, or MPL dependencies in the lock file, the
image, or the compose stack. The machine readable inventory is
qa_artifacts/spdx_inventory.json and the compliance scan output is
qa_artifacts/compliance_scan.txt, both produced by
qa_artifacts/spdx_scan.py.
