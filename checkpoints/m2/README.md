# Checkpoint M2: Sharded index and segment merge snapshots

Documents spread across shards, search ranks by term frequency with stable tie breaks, and merge snapshots stay isolated from source mutation.

Replay this checkpoint with python3 qa_artifacts/run_milestones.py from the repository root. The runner applies the reference patch in an isolated copy, recomputes the scenario values, and compares them with expected.json in this directory. Exit code 0 means the checkpoint replays exactly.
