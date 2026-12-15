# v28

## What changed since v25

- **Whole variables.** A new phase `free` drops a variable's integrality and both bounds in one
  test. Before the row phase all general (non-binary) integers are freed in one test. Freed
  columns can be substituted out by presolve, so later tests stay easy. This fixed the
  neos-3426xxx family (dingo from about 3800 to 1777, below Gurobi's 1867).
- **Portfolio of two orders.** Neither phase order wins everywhere (dell is better with the old
  order, dingo with the new), so reruns alternate. Seeds with `seed % 4` in 2 or 3 use
  `row,int,lb,ub` with integrality relaxed only, the others `row,free,int,ub,lb`, and the best
  answer is kept.

## Results

Two full runs on the 50 public instances, 600 s, 8 threads. Gurobi comparisons count all 50 by size, including the 5 where our local checker cannot confirm Gurobi's reference (see the [main page](../README.md)). On those 5 this version is larger only on no-ip-65059 (4779 against 4604).

| | run 1, run 2 |
|---|---|
| score | 0.936, 0.941 |
| passed | 50, 50 |
| smaller than Gurobi | 35, 34 |
| equal | 6, 6 |
| larger | 9, 10 |

Remaining larger than Gurobi in the best of the two runs, enlight4, flugplinf, hole10, osun,
neos-807454, stargod, stein45inf, each by a few elements except neos-807454 (77 against 65).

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
| `IIS_PHASES` | row,free,int,ub,lb | phase order of the deletion filter |
| `IIS_PHASES_ALT` | row,int,lb,ub | second phase order of the portfolio |
| `IIS_PORTFOLIO` | 1 | alternate the two phase orders over reruns |
| `IIS_GEN_RELAX` | 1 | relax or free all general integers in one test first |
| `IIS_RESTART_BEFORE` | 0 | restart a stalled row phase before this share of the limit, 0 is off |
| `IIS_STALL_WIN` | 60 | a phase ends with fewer than IIS_STALL_MIN removals in this many seconds |
| `IIS_STALL_MIN` | 15 | see IIS_STALL_WIN |
| `IIS_SINGLE_SWITCH` | 0 | time-gated switch to single tests, off by default |
| `IIS_IMPROVE_STALE` | 3 | stop after this many reruns without a gain |
