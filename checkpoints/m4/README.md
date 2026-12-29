# Checkpoint M4: Rebalance and capacity budget verdicts

Rebalance pulls shard spread to at most one while preserving documents, and capacity reports check cost, spread, and hit rate budgets.

Replay this checkpoint with python3 qa_artifacts/run_milestones.py from the repository root. The runner applies the reference patch in an isolated copy, recomputes the scenario values, and compares them with expected.json in this directory. Exit code 0 means the checkpoint replays exactly.
