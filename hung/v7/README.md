# v7

Status, adopted, with a known cost.

## What it tried

Reserve 8% of the limit (at most 240 s) for the final vote, back off on any undecided answer, parallel certificates.

## Outcome

50 of 50, score 0.864, about equal to v6b. dijle and dingo got worse because of the reserved time, and moruya grew to 28130 from the back-off rule.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
