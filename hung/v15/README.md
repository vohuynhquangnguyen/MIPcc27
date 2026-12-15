# v15

Status, failed (bug).

## What it tried

An online stopping rule for group tests from an estimate of the share of necessary elements, a switch to single tests when that share is high, dumps of feasible points for lower bounds.

## Outcome

Score 0.880. A log(0) on underflow crashed kedron and otra (whole model returned) and the estimate's grid stopped at 0.995, so large shares were wrong. Fixed in v17.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
