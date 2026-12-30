# verify-search-capacity

Version v3.0.0. A Harbor task environment for search and
recommendation performance and capacity engineering. The solver
governs a multi shard inverted index and a recall rerank pipeline
under a deterministic cost model: cache admission against one hit
wonders, segment merge snapshot consistency, recall quotas, rerank
feature missing degradation with trace, and shard rebalance with
result stability.

Start from the acceptance behavior in instruction.md. The verifier
proves that behavior in three directions offline: the unmodified
starter fails, the reference patch passes, and a second
implementation with different internal strategies also passes.
Negative controls and mutation testing show the suite rejects
partial work. Live, the verify compose service runs the same suite
against real Postgres, Redis, and HTTP services.

## Layout

1. task.yaml and instruction.md define the task contract.
2. workspace/ holds the starter package. searchcap.py is the entry
   point and the sc modules carry the contract areas plus the
   operator stack adapters.
3. tests/ holds the behavior suite, service module checks,
   integrity checks, and live integration checks.
4. solution/ holds solve.sh, the reference and alternative patches,
   and apply_patch.py, a pure Python unified diff applier, so
   verification needs no external patch or git binary.
5. qa_artifacts/ holds the verification entrypoint, mutation and
   milestone reports, the SPDX inventory, the compliance scan, the
   anti cheat audit, and the checksum manifest.
6. milestones/ and checkpoints/ hold the M1 to M4 breakdown, the
   dependency graph, and per milestone expectations with replay
   scripts.
7. db/init/ holds the single Postgres schema file. fixtures/ holds
   the public seed description. audit/ holds the integrity audit.
8. LICENSE_AND_PROVENANCE.md records origin and licensing for the
   task code and every locked dependency.

## Operator stack

The image is python:3.12.7-slim-bookworm and installs the locked
drivers from requirements.lock: pg8000 1.31.2 and redis 5.2.1 with
their transitive dependencies. docker-compose.yml runs five
services on an internal bridge network. The db service is
postgres:16.4-alpine initialized from db/init/001_schema.sql. The
cache service is redis:7.2-alpine. The api service serves
ThreadingHTTPServer endpoints for health, catalog, search runs,
and stored run reads. The solve service uses the version pinned
base image with no build context, mounts only workspace/ with no
network, a read only root filesystem, dropped capabilities, and
no-new-privileges as a non root user, so a solver inside that container cannot see
verifier material. The verify service waits for healthy db, cache,
and api services, persists a stack check run, and then runs the
full suite with live infrastructure required.

## Verify

    bash qa_artifacts/verify_all.sh
    sha256sum -c qa_artifacts/checksums.sha256
    docker compose run --rm verify

Licensed under MIT. See LICENSE and LICENSE_AND_PROVENANCE.md for
the provenance record and the explicit grant covering AI model
training, evaluation, and modification.
