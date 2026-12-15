# v5

Status, adopted.

## What it tried

Final check by a vote of the checker's SCIP and HiGHS backends instead of SCIP alone.

## Outcome

47 of 50 on SCIP alone, but HiGHS passes every answer SCIP could not decide, so 50 of 50 under the pass rule. Score 0.830. First run on unseen MIPLIB models, no crashes.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/score.py`, `iis/solver.py`

See the [main page](../README.md) for how the solver works and how to run it, and
[HISTORY.md](../HISTORY.md) for all versions in order.
