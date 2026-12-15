# v23

Status, adopted.

## What it tried

End a phase only when it stalls (fewer than 15 removals in 60 s) instead of a fixed share.

## Outcome

dingo 1913 in one run (best then), dives 8613 (best then), stein45inf 214. Still high run to run variance (dingo 4159 in the other run).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
