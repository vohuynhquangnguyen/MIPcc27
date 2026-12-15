# Running and settings

## Requirements

Python 3.12 with `highspy`, `pyscipopt`, `ortools`, `numpy` and `scipy`, plus the official checker
(`mipcc_iis_checker` from the competition repo) in `external/mipcc27` next to `iis/`, or at the
path in `IIS_CHECKER`.

## One instance

```bash
cd iis
MIPCC_TIME_LIMIT=3600 MIPCC_THREADS=8 python -m solver path/to/model.mps.gz answer.json
```

The answer is in the competition solution format. A log goes to standard output.

## A folder of instances

```bash
cd iis
python -m bench --models ../smallset/models --refs ../smallset/certificates \
    --out ../results/run.jsonl --work ../results/run --limit 600 --threads 8
python score.py ../results/run.jsonl
```

`--shard i/k` splits the folder for array jobs, `--only a,b` picks instances. Finished instances
are skipped on restart.

## Settings

All are environment variables, defaults are the v32 behaviour.

| variable | default | what it does |
|---|---|---|
| `MIPCC_TIME_LIMIT` | 3600 | time limit in seconds |
| `MIPCC_THREADS` | 8 | threads, also the number of parallel test workers |
| `IIS_PHASES` | `row,free,int,ub,lb` | phase order of the deletion filter |
| `IIS_PHASES_ALT` | `row,int,lb,ub` | the second order of the portfolio |
| `IIS_PORTFOLIO` | 1 | alternate the two orders over reruns |
| `IIS_GEN_RELAX` | 1 | free all general integers in one test first |
| `IIS_STALL_WIN`, `IIS_STALL_MIN` | 60, 15 | a phase ends with fewer than 15 removals in 60 s |
| `IIS_PARITY` | 1 | parity certificate start |
| `IIS_FARKAS` | 1 | Farkas LP IIS start for the first rerun |
| `IIS_CPSAT` | 1 | CP-SAT core filter on pure integer models |
| `IIS_LP_IIS` | 1 | HiGHS LP IIS jump on the first extraction |
| `IIS_IMPROVE` | 1 | reruns after the first answer |
| `IIS_VERIFY` | 1 | final vote by the checker's backends |
| `IIS_INF_TOL` | 1e-4 | tolerance at which infeasible verdicts are believed |
| `IIS_TRACE` | 0 | log every filter decision |
| `IIS_SUPERVISE` | 1 | run under the supervisor process |

The defaults are what we tested. The stall window (60 s) was set on two public instances and a
longer one did better on some unseen models, so it is being replaced by a rule based on the
observed removal rate.
