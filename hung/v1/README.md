# v1

Status, adopted.

## What it tried

Believe infeasible only at a looser tolerance (1e-4) and feasible only with a point checked at the checker tolerance, everything in between is unknown and kept. A witness-guided additive phase for large models (start empty, add rows the current point breaks). A final SCIP check with backtracking over the removal history.

## Outcome

45 of 50 passed at 600 s, score 0.789 (v0 0.757). Fewer wrong verdicts at a small size cost.

## Files

`iis/bench.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
