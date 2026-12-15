# v30

## What changed since v28

- **Parity certificate start** (`parity.py`). For equality rows with integer data, a combination of
  rows with signs +1 or -1 whose column sums are all even and whose right side sum is odd proves
  infeasibility (an even number cannot equal an odd one). The row sets are the odd codewords of
  the left null space of the matrix over GF(2), the signs come from a 2-colouring of rows that
  share a column, then local search. The answer keeps those rows and the integrality of the
  columns whose signed sum is not zero. It finds enlight11 96 (proved optimal, Gurobi 152),
  neos-807454 41 (Gurobi 65) and enlight4 18 in about 0.1 s, and nothing on models without that
  structure. A candidate is used only if the oracle and the vote both say infeasible.
- An unchanged parity start keeps its infeasible vote, so a later rerun cannot replace it with a
  larger answer.

## Results

Two full runs on the 50 public instances, 600 s, 8 threads. Gurobi comparisons count all 50 by size, including the 5 where our local checker cannot confirm Gurobi's reference (see the [main page](../README.md)). On those 5 this version is larger only on no-ip-65059 (4779 against 4604).

| | run 1, run 2 |
|---|---|
| score | 0.941, 0.938 |
| passed | 50, 50 |
| smaller than Gurobi | 35, 35 |
| equal | 10, 8 |
| larger | 5, 7 |

Remaining larger than Gurobi, hole10 (642 to 653 against 642), osun (20 against 19), stargod (184
against 173), stein45inf (221 to 228 against 213), and flugplinf and hexgrid by one in one run.

## Files

`iis/bench.py`, `iis/cpcore.py`, `iis/lowerbound.py`, `iis/parity.py`, `iis/race.py`, `iis/score.py`, `iis/solver.py`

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
