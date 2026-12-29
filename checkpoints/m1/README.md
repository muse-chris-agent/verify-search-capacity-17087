# Checkpoint M1: Corpus, replay stream, and cost model

Seeded corpus generation, deterministic cost weights, and nearest rank percentiles are in place so the verifier can replay identical capacity verdicts offline.

Replay this checkpoint with python3 qa_artifacts/run_milestones.py from the repository root. The runner applies the reference patch in an isolated copy, recomputes the scenario values, and compares them with expected.json in this directory. Exit code 0 means the checkpoint replays exactly.
