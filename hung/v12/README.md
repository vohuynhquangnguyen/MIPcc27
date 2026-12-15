# v12

Status, failed.

## What it tried

Adaptive time caps on group tests in the parallel filter, and a rerun from the LP IIS with integrality restored.

## Outcome

Score 0.907 against v10's 0.920. Caps helped where group tests fail (hole10 655, stargod 184) but hurt where long group tests end infeasible, dingo's integrality phase took 422 s (v10 25 s).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
