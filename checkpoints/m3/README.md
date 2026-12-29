# Checkpoint M3: Cache admission, recall quotas, rerank degradation

Hot keys survive one hit bursts, quotas respect budget, caps, and guarantees, and missing rerank features degrade explicitly with trace entries.

Replay this checkpoint with python3 qa_artifacts/run_milestones.py from the repository root. The runner applies the reference patch in an isolated copy, recomputes the scenario values, and compares them with expected.json in this directory. Exit code 0 means the checkpoint replays exactly.
