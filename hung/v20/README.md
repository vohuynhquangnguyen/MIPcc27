# v20

Status, adopted.

## What it tried

Half deduction in the parallel filter (if a failed group's left half can go, its right half must fail), an unbiased share estimate, reruns until the deadline once the best answer is fully certified.

## Outcome

karun 73 with reruns to 547 s, hole9 479 (best seen then).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
