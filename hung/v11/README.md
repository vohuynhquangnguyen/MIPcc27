# v11

Status, adopted.

## What it tried

A supervisor process enforces the deadline from outside, workers die with their parent.

## Outcome

maritime-jg3d9 now exits at 598 s of 600 (v7 overran to 610 s, which would be a lost instance).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
