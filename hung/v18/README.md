# v18

Status, partly adopted.

## What it tried

Verify the integrality swap with the vote and keep the bounds if it fails, and gate the single-test switch on time.

## Outcome

The verified swap stayed (osun had failed the judge after an unverified swap). The time gate did not stop the switch firing early on dingo (4645), so the switch was turned off in v19.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
