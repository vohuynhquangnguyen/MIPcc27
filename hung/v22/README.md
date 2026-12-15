# v22

Status, failed.

## What it tried

Fixed time budgets per phase (row 45%, integrality 40%, lower bounds 50% of the time left), untested elements stay kept, then a second pass over cut phases.

## Outcome

hole10 642 for the first time (equal to Gurobi, fully certified), stein45inf 217. But dingo 3536 and 2967, and the fixed shares cut productive row phases on dives.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
