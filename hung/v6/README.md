# v6

Status, adopted. This folder holds v6b, the fixed version.

## What it tried

Parallel single-element tests in forked worker processes.

## Outcome

Forked workers made HiGHS return unknown at once on every test, so nearly everything was kept (neos-807454 1697 against 182 serial). v6b uses spawned workers that load the model themselves, and that version became the adopted one (score 0.867, 50 of 50, 2 x faster on several models).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
