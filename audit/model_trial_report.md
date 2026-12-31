# Isolated Blind Model Trial Report

## Protocol

This trial ran an independent external AI model (`gpt-6.3-astra` via OpenAI Codex CLI `--json`) inside a physically isolated clean-room workspace containing only the starter source tree and task environment. Hidden tests, solutions, checkpoints, and audit files were absent during every model turn and were never shown or applied to the trial workspace.

## Measured Results

| Step | Stage | Model | Input / Output Tokens (API Metered) | Wall Time | Outcome |
| ---: | :--- | :--- | :--- | ---: | :--- |
| 1 | blind_model_attempt_M1 | gpt-6.3-astra | 20718 / 1004 | 26.218 s | edited 1 file(s) |
| 2 | blind_model_attempt_M2 | gpt-6.3-astra | 20599 / 2600 | 56.782 s | edited 3 file(s) |
| 3 | blind_model_attempt_M3 | gpt-6.3-astra | 20483 / 71 | 7.728 s | edited 0 file(s) |
| 4 | blind_model_attempt_M4 | gpt-6.3-astra | 20889 / 96 | 6.246 s | edited 0 file(s) |
| 5 | blind_model_live_grading | gpt-6.3-astra (cumulative clean-room diff) | 0 / 0 | 45.688 s | exit 1; Ran 67 tests in 2.403s / FAILED (failures=20, errors=1, skipped=2) |

## Calibration Summary

- Total API-metered tokens consumed: `82689` input tokens, `3771` output tokens.
- Distinct files modified autonomously by the blind model: `4` (`workspace/sc_corpus.py, workspace/sc_index.py, workspace/sc_segments.py, workspace/sc_sharding.py`).
- Complete unified diff preserved in `audit/model_trial_diff.patch` (`14052` bytes), verified clean with `git apply --check`.
- Final blind model live grading outcome: `exit 1` (`exit 1; Ran 67 tests in 2.403s | FAILED (failures=20, errors=1, skipped=2)`).
