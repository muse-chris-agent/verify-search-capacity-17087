# Milestones

Version v3.0.0. The task breaks into four milestones with a
dependency graph in milestones/DAG.json. Each milestone has a
checkpoint directory with a README, an expected.json figure set, a
check script that recomputes the scenario, and a verify.sh replay
script that accepts --out-dir.

1. M1, corpus, replay stream, and cost model. Seeded corpus
   generation, deterministic cost weights, and nearest rank
   percentiles support identical capacity verdicts on any machine.
2. M2, sharded index and segment merge snapshots. Placement spreads
   documents across shards, ranked search follows term frequency,
   and merged segments and frozen snapshots read consistently.
   Depends on M1.
3. M3, cache admission, recall quotas, and rerank degradation. Hot
   keys survive one hit bursts, quotas meet budget and guarantee
   rules, and missing rerank features degrade explicitly. Depends
   on M2.
4. M4, rebalance and capacity budget verdicts. Move plans bring
   shard spread to at most one while preserving totals and document
   multisets, and budget checks name every violation. Depends on
   M2 and M3.

Replay all four checkpoints against the reference implementation
with python3 qa_artifacts/run_milestones.py. The runner also probes
the alternative implementation on quota and rebalance figures.
