# v3

Status, adopted.

## What it tried

CP-SAT in a separate worker process, an exit watchdog, an indexed cache of feasible points.

## Outcome

49 of 50 passed, score 0.844. Big wins on SAT-like models (normalized-3_4_13 234 against Gurobi 551, jnh10 84 against 250).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
