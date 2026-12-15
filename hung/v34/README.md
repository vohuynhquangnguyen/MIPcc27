# v34

Status, not adopted.

## What it tried

v32 plus retighten reruns, row-back off.

## Outcome

Mean 0.914 against v32's 0.923 over two runs on the 50. It found smaller answers late with few certificates (sumineq 227 with 71 certified against 245 fully), the size-only choice between answers hurt the score. Equal to v32 on unseen MIPLIB models. A longer stall window (120 s) scored best on unseen models but not on the 50.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/farkas.py`, `iis/lowerbound.py`, `iis/parity.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
