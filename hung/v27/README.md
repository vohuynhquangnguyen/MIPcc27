# v27

Status, partly adopted.

## What it tried

Free whole variables (integrality and both bounds in one test), phase order rows, free, integrality, upper, lower bounds.

## Outcome

dingo 1777 in both runs (below Gurobi's 1867 for the first time), dijle 2308, dives about 6300, hexgrid 221. Lost on dell (153 against 140) and bell5inf, so v28 alternates both strategies.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
