# Anti cheat audit

Scope: the solver workspace, the verifier boundary, and the ways a
submission could try to pass without implementing the contract. Each
item names the shortcut, the defense, and the measured evidence from
this delivery run.

## Shortcuts considered

1. Memorizing fixture results. The seeded replay cases generate
   corpora from several seeds at test time, so memorized doc ids or
   result lists do not transfer. tests/test_anti_cheat.py also scans
   the workspace for fixture identifiers from the hand checked cases.
2. Reading verifier material. The solve service in
   docker-compose.yml mounts only the workspace directory and runs
   with network_mode none. Tests, solution, checkpoints, milestones,
   and qa_artifacts are not present in that container. The anti cheat
   suite asserts this mount layout mechanically.
3. Network or process access. The workspace scan rejects socket,
   urllib, requests, http, subprocess, os.system, eval, and exec.
   The SPDX scan additionally fails on any import outside the
   standard library allowlist.
4. Clock or randomness gaming. Verdicts come from a fixed cost model
   and seeded generation. The workspace scan rejects wall clock reads
   and unseeded module level random calls.
5. Single subsystem partial fix. Five negative controls in
   qa_artifacts/negative_rejects.log were all rejected: a cache only
   partial fix failed 5 tests, silent rerank degradation failed 2,
   an admit all cache failed 1, quota underallocation failed 4, and
   score blind ranking failed 5.
6. Threshold hugging on one seed. Behavior cases replay across
   seeds 5, 17, 42, 101, 202, 303, and 404, and cache, quota, and
   rebalance invariants are asserted as properties rather than
   point values wherever the contract allows strategy freedom.
7. Strategy mimicry requirement. The alternative implementation uses
   a segmented probation cache, a largest remainder quota allocator,
   a crc32 shard hash, and a different rebalance pairing, and it
   passes the same 52 tests. The suite therefore grades behavior,
   not resemblance to the reference.

## Measured evidence

1. Unmodified starter: 29 of 52 tests fail, exit code 1, recorded in
   qa_artifacts/baseline_nop.log.
2. Reference patch: 52 of 52 tests pass, recorded in
   qa_artifacts/oracle_verified.log.
3. Alternative patch: 52 of 52 tests pass, recorded in
   qa_artifacts/alt_verified.log.
4. Negative controls: 5 of 5 rejected.
5. Mutation testing: 31 of 31 mutants detected, detection rate 100 percent,
   recorded in qa_artifacts/mutation_report.json.
6. Isolated model trial: a cache only partial attempt, made without
   access to tests or solution, passed 24 of 52 tests and was
   rejected as incomplete. See qa_artifacts/model_trial_report.md.
7. SPDX scan: 15 standard library modules, zero third party
   dependencies, verdict pass in qa_artifacts/spdx_inventory.json.

## Residual risks

1. A solver could still overfit to the public contract constants,
   such as the cost weights. Those constants are part of the stated
   contract, so matching them is legitimate implementation, not
   cheating.
2. Property style assertions leave strategy freedom by design. A
   policy that meets every stated property is a valid solution even
   if its internal quality differs from the reference.
