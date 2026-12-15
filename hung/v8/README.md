# v8

Status, adopted.

## What it tried

The whole deletion filter in parallel, failed groups split, stale removals retried together.

## Outcome

On 8 test instances stein45inf 211 (Gurobi 213, v6b 262), misc05inf 109 (v6b 130), dijle 4275 (v6b 4645).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
