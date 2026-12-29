# verify-search-capacity

A Harbor task environment for search and recommendation performance
and capacity engineering. The solver governs a multi shard inverted
index and a recall rerank pipeline under a deterministic cost model:
cache admission against one hit wonders, segment merge snapshot
consistency, recall quotas, rerank feature missing degradation with
trace, and shard rebalance with result stability.

Start from the acceptance behavior in instruction.md. The verifier
proves that behavior offline in three directions: the unmodified
starter fails, the reference patch passes, and a second implementation
with different internal strategies also passes. Negative controls and
mutation testing show the suite rejects partial and cheating work.

## Layout

1. task.yaml and instruction.md define the task contract.
2. workspace/searchcap.py is the naive starter the solver edits.
3. tests/ holds the behavior only verifier suite.
4. solution/ holds solve.sh, the reference and alternative patches,
   and apply_patch.py, a pure Python unified diff applier, so
   verification needs no external patch or git binary (neither is
   present in the python:3.12-slim image).
5. qa_artifacts/ holds the verification entrypoint, real run logs,
   mutation and milestone reports, the model trial record, the anti
   cheat audit, and the checksum manifest.
6. milestones/ and checkpoints/ hold the M1 to M4 breakdown, the
   dependency graph, the trace log, and per milestone expectations.
7. docs/LICENSE_PROVENANCE.md records origin and licensing.

## Verify

    bash qa_artifacts/verify_all.sh
    sha256sum -c qa_artifacts/checksums.sha256

The solve service in docker-compose.yml mounts only the workspace
directory, so a solver inside that container cannot see tests,
solution, checkpoints, or verification artifacts. The verifier service
mounts the task read only apart from qa_artifacts outputs. The image
is python:3.12-slim with zero third party dependencies, so the build
needs no package downloads beyond the base image.

Licensed under MIT. See LICENSE and docs/LICENSE_PROVENANCE.md for the
provenance record and the explicit grant covering AI model training,
evaluation, and modification.
