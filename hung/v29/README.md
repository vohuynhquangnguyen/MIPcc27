# v29

Status, bug, fixed in v30.

## What it tried

Signed parity certificate start (`parity.py`).

## Outcome

neos-807454 41 (Gurobi 65). enlight11 found 96 but then reported 193, because nothing was removed from the start so its final vote was skipped and a later rerun replaced it.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/parity.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
