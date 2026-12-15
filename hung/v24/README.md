# v24

Status, failed.

## What it tried

Restart the first extraction with a new order when its row phase stalls early.

## Outcome

The restart fired on dives at 189 s where removals come in bursts, and the new order ended at 9473. Turned off in v25.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
