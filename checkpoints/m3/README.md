# Checkpoint M3: Cache admission, recall quotas, rerank degradation

This checkpoint recomputes its scenario against the workspace module and compares every figure with expected.json in this directory.

Replay it with bash checkpoints/m3/verify.sh from the repository root, or through python3 qa_artifacts/run_milestones.py, which applies the reference patch in an isolated copy first. Exit code 0 means the checkpoint figures match exactly. The verify script accepts --out-dir to place its log in a caller chosen directory and never writes into the repository tree.
