# v35

Status, in progress.

## What it tried

Exact mode by implicit hitting sets (`ihs.py`), feasible points give sets every answer must meet, the smallest set meeting all of them is a lower bound and a candidate.

## Outcome

Proved its answer minimum on p0201inf (9) and stein15inf (42). On mod008inf the bound climbed to 198 of 324, on enlight4 its steps were too slow, on misc05inf it took rerun time (112 against 108).

## Files

`iis/bench.py`, `iis/cnf2mps.py`, `iis/cpcore.py`, `iis/farkas.py`, `iis/ihs.py`, `iis/lowerbound.py`, `iis/parity.py`, `iis/race.py`, `iis/satfilter.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
