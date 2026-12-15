# v2

Status, adopted.

## What it tried

CP-SAT core filter for pure integer models (`cpcore.py`), every infeasible test shrinks straight to its unsat core and every feasible test gives an exact integer certificate. Answers the second solver proves infeasible are preferred over smaller undecided ones. Improvement reruns. Certificates rechecked with the checker's arithmetic. Integrality swap (keep integrality instead of both bounds, one element less).

## Outcome

Crashed when OR-Tools and HiGHS were loaded in one process (their bundled HiGHS libraries clash), fixed in v3.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
