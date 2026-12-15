# v10

Status, adopted, later found lucky.

## What it tried

Longer mixed-IIS reruns (at least 120 s or 30% of the time left), CP-SAT row filter on small models even when its first core is every row.

## Outcome

50 of 50, score 0.920, the best for a long time. A rerun of the same code (v10b) scored clearly lower, so part of this was a lucky run. That changed how versions are compared, two runs each and a rank test.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
