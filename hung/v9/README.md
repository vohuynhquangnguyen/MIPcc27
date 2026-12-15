# v9

Status, adopted.

## What it tried

Judge mode for numerically hard models (extract again with the checker's own backends as the oracle), CP-SAT with row-implied bounds, drop variables that appear in no kept row, mixed-IIS reruns that keep integrality.

## Outcome

Fixed the numerics cases, osun 22 (v7 1738, Gurobi 19) and otra 21 (v7 5024, Gurobi 23). dingo 1913 (v7 4083).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
