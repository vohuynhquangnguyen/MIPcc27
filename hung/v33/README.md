# v33

Status, partly adopted.

## What it tried

Retighten reruns (give the best answer every integrality back and delete again, rows first) and a row-back pass (add one deleted row, then free whole variables), both from a theory round on instances that tie Gurobi.

## Outcome

Retighten took stein45inf from 220 to 210 at 3600 s (Gurobi 213). Row-back did not help mod008inf (324).

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/farkas.py`, `iis/lowerbound.py`, `iis/parity.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
