# v37

Status, untested.

## What it tried

v36 polishes (an element whose certificate test is infeasible is retested and dropped) and compares answers by the score formula (size and certified share) instead of size alone. v37 adds a phase-end rule from the observed removal rate. v36 is this code with IIS_STALL_RULE=fixed.

## Outcome

Written, not yet run, waiting for the cluster after maintenance.

## Files

`iis/bench.py`, `iis/cnf2mps.py`, `iis/cpcore.py`, `iis/farkas.py`, `iis/ihs.py`, `iis/lowerbound.py`, `iis/parity.py`, `iis/race.py`, `iis/satfilter.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
