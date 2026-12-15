# v32

The current best version.

## What changed since v30

- **Small LP IIS by Farkas** (`farkas.py`). The LP relaxation is infeasible exactly when there are
  nonnegative multipliers on rows and bounds that combine to 0 = positive. A reweighted l1
  minimisation (each round weights a multiplier by one over its last value) pushes toward
  multipliers with small support, and the support is an LP IIS. The first rerun starts from it
  with integrality given back to its variables, so the deletion can go below the LP IIS. stargod
  goes from 184 to 173 (Gurobi 173).
- **Rerun gate.** Reruns used to need three times the first extraction's time left. At 3600 s a
  1070 s first extraction blocked every rerun (stein45inf 242). The gate is now capped at 300 s,
  since each rerun has its own deadline anyway.

## Results

Two full runs on the 50 public instances, 600 s, 8 threads. Gurobi comparisons count all 50 by size, including the 5 where our local checker cannot confirm Gurobi's reference (see the [main page](../README.md)). On those 5 this version is larger only on no-ip-65059 (4779 against 4604).

| | run 1, run 2 |
|---|---|
| score | 0.942, 0.942 |
| passed | 50, 50 |
| smaller than Gurobi | 36, 35 |
| equal | 11, 10 |
| larger | 3, 5 |

Larger than Gurobi in one run or the other, stein45inf (225, 238 against 213), hole10 (653 in one
run), hole9 (480 in one run), osun (21 in one run), hexgrid (229 in one run), each by a few
elements. At 3600 s on 12 hard instances it reaches neos-1461051 2660 (Gurobi 3238), dingo 1777,
dijle 2308, enlight11 96, hole9 479 and stargod 173.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/farkas.py`, `iis/lowerbound.py`, `iis/parity.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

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
| `IIS_FARKAS` | 1 | reweighted l1 Farkas start for rerun 1 |
| `IIS_PARITY` | 1 | signed parity certificate start |
| `IIS_PHASES` | row,free,int,ub,lb | phase order of the deletion filter |
| `IIS_PHASES_ALT` | row,int,lb,ub | second phase order of the portfolio |
| `IIS_PORTFOLIO` | 1 | alternate the two phase orders over reruns |
| `IIS_GEN_RELAX` | 1 | relax or free all general integers in one test first |
| `IIS_RESTART_BEFORE` | 0 | restart a stalled row phase before this share of the limit, 0 is off |
| `IIS_STALL_WIN` | 60 | a phase ends with fewer than IIS_STALL_MIN removals in this many seconds |
| `IIS_STALL_MIN` | 15 | see IIS_STALL_WIN |
| `IIS_SINGLE_SWITCH` | 0 | time-gated switch to single tests, off by default |
| `IIS_IMPROVE_STALE` | 3 | stop after this many reruns without a gain |
