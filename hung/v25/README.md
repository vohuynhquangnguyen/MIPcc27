# v25

The first version confirmed against repeated runs (two runs each, rank test against the earlier
best, p = 0.0002).

## What this version does

The shared pipeline of the [main page](../README.md), with

- phase order rows, integrality, lower bounds, upper bounds;
- phases that end on a stall (fewer than 15 removals in 60 s), with a second pass over cut phases;
- half deduction in the parallel filter;
- reruns until the deadline once the best answer is fully certified;
- the integrality swap, kept only when the vote confirms it;
- restart of a stalled row phase available but off by default.

## Results

Two full runs on the 50 public instances, 600 s, 8 threads. Gurobi comparisons count all 50 by size, including the 5 where our local checker cannot confirm Gurobi's reference (see the [main page](../README.md)). On those 5 this version is larger only on no-ip-65059 (4779 against 4604).

| | run 1, run 2 |
|---|---|
| score | 0.890, 0.897 |
| passed | 50, 50 |
| smaller than Gurobi | 31, 31 |
| equal | 7, 7 |
| larger | 12, 12 |

Larger than Gurobi on 12 instances in both runs (11 plus no-ip-65059). Clearly on the neos-3426xxx family (dingo about
3750 against 1867, dijle 3488 against 2402, dives about 8760 against 7754), where tests turn into
hard MIPs late in the row phase, and on enlight11 (202 against 152) and neos-807454 (163 against
65). By a few elements on hole9, hole10, osun, hexgrid, stargod and stein45inf.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

## Settings

Environment variables read by this version, besides `MIPCC_TIME_LIMIT` and `MIPCC_THREADS`.

| variable | default | what it does |
|---|---|---|
| `IIS_INF_TOL` | 1e-4 | infeasible verdicts only believed at this looser tolerance |
| `IIS_VERIFY` | 1 | SCIP check of the final answer |
| `IIS_DEBUG_VERIFY` | 0 | SCIP check of every INF verdict |
| `IIS_TRACE` | 0 | log every filter decision |
| `IIS_LP_IIS` | 1 | HiGHS LP IIS first cut |
| `IIS_ADD_MIN_ROWS` | 1000 | additive phase above this many rows |
| `IIS_CPSAT` | 1 | CP-SAT core filter for pure-integer models |
| `IIS_CP_SHARE` | 0.25 | share of remaining time for the CP-SAT filter |
| `IIS_IMPROVE` | 1 | reruns with shuffled orders after the first answer |
| `IIS_PAR` | 0 | parallel test workers, 0 means MIPCC_THREADS |
| `IIS_PHASE_SHARE` | 1,1,1 | time shares of the first phases, 1,1,1 means none (phases end on a stall) |
| `IIS_RESTART_BEFORE` | 0 | restart a stalled row phase before this share of the limit, 0 is off |
| `IIS_STALL_WIN` | 60 | a phase ends with fewer than IIS_STALL_MIN removals in this many seconds |
| `IIS_STALL_MIN` | 15 | see IIS_STALL_WIN |
| `IIS_SINGLE_SWITCH` | 0 | time-gated switch to single tests, off by default |
| `IIS_IMPROVE_STALE` | 3 | stop after this many reruns without a gain |
