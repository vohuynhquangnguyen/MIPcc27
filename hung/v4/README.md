# v4

Status, adopted.

## What it tried

Round near-integer values before judging any point, which matches how solvers treat big-M models.

## Outcome

48 of 50 passed, score 0.839, about the same as v3. Fixed kedron's deletion (reaches Gurobi's 12) but SCIP alone could not decide that answer.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
