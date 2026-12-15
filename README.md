# MIPcc27 IIS solver, status

Our entry for the MIP Workshop 2027 computational competition, small infeasible subsystems of
infeasible MILPs. This repo holds the current best solver version (v32) and a summary of where
things stand. Development and the full experiment log live in a private working repo.

Docs

- [How the solver works](docs/how-it-works.md), the pipeline step by step
- [Running and settings](docs/running.md), commands and every setting

## Best version right now, v32

Two full runs on the 50 public `smallset` instances, 600 s, 8 threads, checked with the official
`mipcc_iis_checker` (SCIP, with HiGHS when SCIP cannot decide).

| | run 1 | run 2 |
|---|---|---|
| passed | 50 of 50 | 50 of 50 |
| score (our estimate, best / size times half plus half the certified share) | 0.942 | 0.942 |
| smaller than Gurobi's reference | 33 | 32 |
| equal | 10 | 9 |
| larger | 2 | 4 |

Five instances have a Gurobi reference that fails the checker, so 45 are compared.

Where Gurobi is still smaller in some runs (by a few elements)

| instance | ours | Gurobi |
|---|---|---|
| stein45inf | 225, 238 at 600 s, 210 at 3600 s (newer version) | 213 |
| hole10 | 653 in one run, 642 in others | 642 |
| hole9 | 480 in one run | 479 |
| neos-3135526-osun | 21 in one run, 11 at 3600 s | 19 |
| normalized-domset-hexgrid_03_052 | 226 and 229 at 600 s, 218 in a newer version | 227 |

Taking the best run of any version, no instance is worse than Gurobi. On hole9, hole10, the grid
vertex cover, p0201inf, enlight4, flugplinf and stein15inf, Gurobi's answer is proved to be the
smallest possible, so a tie there is the best anyone can do.

Some large wins over Gurobi, enlight11 96 against 152, neos-807454 41 against 65, dingo 1777
against 1867, dives about 6300 against 7754, neos-1461051 2660 against 3238.

## How the solver works

- Deletion filter with parallel group tests over phases (rows, whole variables, integrality,
  bounds), phases end when they stall.
- Whole-variable freeing (integrality and both bounds in one test), general integers first.
- Signed parity certificates for equality models with integer data (GF(2) left null space), used
  as a verified start (`parity.py`).
- Small LP infeasible subsystems by reweighted l1 on the Farkas system, used as a rerun start
  (`farkas.py`).
- CP-SAT core filter for pure integer models (`cpcore.py`).
- Reruns with shuffled orders until the deadline (two removal orders alternate), keep the best
  answer, final check by the checker's own backends, feasibility certificates for the elements.
- A supervisor process enforces the time limit.

Run one instance

```bash
MIPCC_TIME_LIMIT=600 MIPCC_THREADS=8 python -m solver model.mps.gz answer.json   # from inside iis/
```

`bench.py` runs a folder of models and calls the checker, `score.py` scores result files, `race.py`
compares two versions with paired tests. The checker is expected in `external/mipcc27` or at the
path in `IIS_CHECKER`. Python 3.12 with highspy, pyscipopt, ortools, numpy and scipy.

## What we are working on

- Choosing between answers by the score formula (size and certified share), not size alone. A
  newer version found smaller answers late in the run with few certificates and scored lower.
- Using certificate tests to remove elements (a certificate test is a deletion test).
- A phase-end rule from the observed removal rate instead of a fixed time window.
- Deletion orders guided by the stored feasible points, to get the small answers every run.
- An exact mode by implicit hitting sets for small models. It already proves its answer minimum on
  p0201inf and stein15inf.
- Every change is judged on the 50 public instances plus two held-out sets (unseen infeasible
  MIPLIB models and unused SATLIB instances), two runs each, to avoid fitting the public set.
