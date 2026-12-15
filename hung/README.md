# Hung's IIS solver

A Python solver for the competition built on HiGHS, SCIP (through `pyscipopt`) and OR-Tools
CP-SAT. Each subfolder holds one version with its code and what is specific to it. This page
explains what all versions share.

## Versions

Two full runs each on the 50 public instances, 600 s, 8 threads, checked with the official checker
(SCIP, with HiGHS when SCIP cannot decide). Score is our estimate of the competition formula. The
last three columns compare our size with the size of Gurobi's reference answer on all 50.

| version | score run 1, run 2 | passed | smaller than Gurobi | equal | larger |
|---|---|---|---|---|---|
| [v25](v25/) | 0.890, 0.897 | 50, 50 | 31, 31 | 7, 7 | 12, 12 |
| [v28](v28/) | 0.936, 0.941 | 50, 50 | 35, 34 | 6, 6 | 9, 10 |
| [v30](v30/) | 0.941, 0.938 | 50, 50 | 35, 35 | 10, 8 | 5, 7 |
| [v32](v32/), **best** | 0.942, 0.942 | 50, 50 | 36, 35 | 11, 10 | 3, 5 |

On 5 of the 50 our local checker cannot confirm Gurobi's own reference answer in its time limit
(SCIP returns unknown). The official judge is Gurobi itself, so those references are counted by
size like the rest. On these 5 every posted version gives the same picture.

| instance | ours (v32, two runs) | Gurobi | |
|---|---|---|---|
| neos-4558049-warta | 1068, 1068 | 1571 | smaller |
| neos859080 | 262, 238 | 412 | smaller |
| neos-3135947-otra | 21, 15 | 23 | smaller |
| neos-5115982-kedron | 12, 12 | 12 | equal |
| no-ip-65059 | 4779, 4779 | 4604 | **larger**, v26 once reached 4561 |

Where v32 is larger it is by a few elements (stein45inf, hole10, hole9, osun, hexgrid, each in one
run or both) and on no-ip-65059 by 175. On 7 instances Gurobi's answer is proved to be the smallest
possible, so a tie is the best anyone can do there (hole9, hole10, the grid vertex cover, p0201inf,
enlight4, flugplinf, stein15inf).

Every other version, including the ones that failed, is in its own folder too, with what it tried
and how it went. See [HISTORY.md](HISTORY.md) for the full list.

## How every version works

### Main objects

- `Model` reads the MPS file into a sparse matrix, row sides, bounds and integrality flags.
- `State` is a subsystem, four boolean masks over the model (`row`, `lb`, `ub`, `int`).
- `Oracle` answers "is this subsystem infeasible" with `INF`, `FEAS` or `UNK`.
  - LP relaxation first with HiGHS, then the MIP if needed.
  - `INF` is believed only at a looser tolerance (1e-4) than the checker's (1e-5), `FEAS` only
    with a point that satisfies the subsystem at the checker tolerance. Anything else is `UNK`,
    and an `UNK` element is kept, so the answer stays sound.
  - Every feasible point seen is cached with the set of elements it breaks. A cached point that
    satisfies a candidate answers `FEAS` without solving, and one that breaks exactly one kept
    element is a free certificate for it.

### One extraction

`extract()` turns the whole model, or a given start, into an irreducible infeasible subsystem.

1. Relax integrality in one test when the LP relaxation is already infeasible.
2. Jump to HiGHS's LP IIS on the first extraction when the LP relaxation is infeasible.
3. CP-SAT core filter (`cpcore.py`, run in a subprocess) for pure integer models with integral data.
4. Additive phase on models with over 1000 rows, building a small row set up from cached points.
5. Deletion filter over phases (rows, then integrality and bounds, the order depends on the
   version).
   - Candidates are tested in groups. A group that can go goes at once, a group that cannot is
     split and its halves retried. With 8 threads groups are tested in parallel worker processes
     (`par_filter`).
   - If a group failed and its left half could be removed, the right half must fail, so it is
     marked without a test.
   - A variable in no kept row is separable, its integrality and bounds go without a test.
   - A phase ends when it stalls (fewer than 15 removals in the last 60 s), and phases that were
     cut get a second pass with the time left.
6. Final vote by the checker's own backends (SCIP, then HiGHS). If they find the answer feasible,
   removals are undone by binary search over the removal history until they agree.
7. Integrality swap. A variable that keeps both bounds but not integrality keeps its integrality
   instead (one element less), only if the vote still says infeasible.

### Reruns, certificates, safety

- After the first answer is written and certified, the rest of the time goes to reruns with
  shuffled orders, and the smallest answer the vote proves infeasible wins. Reruns go on to the
  deadline when the best answer is fully certified, since then more reruns can only help.
- `certify()` finds a point for each kept element, first in the cache, then by solving the
  subsystem without that element.
- Every write of the answer is atomic, and the first answer is streamed to disk while it shrinks.
- A supervisor process runs the solver as a child and kills its process group shortly before the
  limit, since a long C-level solve can block Python's own timer.

## Running

Python 3.12 with `highspy`, `pyscipopt`, `ortools`, `numpy` and `scipy`. The official checker
(`mipcc_iis_checker` from the competition repo) goes in `external/mipcc27` next to `iis/`, or at
the path in `IIS_CHECKER`.

One instance, from a version's `iis/` folder

```bash
MIPCC_TIME_LIMIT=3600 MIPCC_THREADS=8 python -m solver path/to/model.mps.gz answer.json
```

A folder of instances, then the score

```bash
python -m bench --models ../../smallset/models --refs ../../smallset/certificates \
    --out run.jsonl --work run --limit 600 --threads 8
python score.py run.jsonl
```

`--shard i/k` splits the folder for array jobs, `--only a,b` picks instances, finished instances are
skipped on restart. `race.py A.jsonl B.jsonl` compares two runs with a paired sign test and a
bootstrap interval, `lowerbound.py` computes hitting-set lower bounds from dumped witness points.
Settings are environment variables, each version's page lists its own.

## What is next

- Choose between answers by the score formula (size and certified share), not size alone.
- Use certificate tests to remove elements, since a certificate test is a deletion test.
- End phases by the observed removal rate instead of a fixed 60 s window, which was set on two
  public instances.
- Deletion orders guided by the cached points, to get the small answers in every run.
- An exact mode by implicit hitting sets for small models, which already proves its answer
  minimum on p0201inf and stein15inf.
- Every change is judged on the 50 public instances plus held-out unseen models (infeasible MIPLIB
  instances and unused SATLIB instances), two runs each, so it does not fit the public set.
