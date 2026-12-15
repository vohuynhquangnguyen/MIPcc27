"""Keep only infeasible models. CP-SAT on each 0-1 model, one JSON line per model, resumable.
Usage: python satfilter.py MODEL_DIR OUT.jsonl SHARD NSHARD [TIME]"""
import gzip
import json
import os
import sys
import time

from ortools.sat.python import cp_model  # no highspy, its HiGHS clashes with the one inside ortools


def read_mps(path):
    """Reads the 0-1 models written by cnf2mps.py (G rows, integer coefficients)."""
    rows, rhs, cols = [], {}, {}
    sec = None
    for line in gzip.open(path, "rt"):
        t = line.split()
        if not t:
            continue
        if line[0] != " ":
            sec = t[0]
            continue
        if sec == "ROWS" and t[0] == "G":
            rows.append(t[1])
        elif sec == "COLUMNS" and t[1] != "'MARKER'" and t[1] != "obj":
            cols.setdefault(t[0], []).append((t[1], int(t[2])))
        elif sec == "RHS":
            rhs[t[1]] = int(t[2])
    return rows, rhs, cols

mdir, out, shard, nshard = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
tlim = float(sys.argv[5]) if len(sys.argv) > 5 else 300.0
done = set()
if os.path.exists(out):
    done = {json.loads(l)["name"] for l in open(out) if l.strip()}
names = sorted(f for f in os.listdir(mdir) if f.endswith(".mps.gz"))[shard::nshard]
for f in names:
    name = f[:-7]
    if name in done:
        continue
    t = time.time()
    rows, rhs, cols = read_mps(os.path.join(mdir, f))
    m = cp_model.CpModel()
    x = {c: m.NewBoolVar(c) for c in cols}
    terms = {r: [] for r in rows}
    for c, lst in cols.items():
        for r, a in lst:
            terms[r].append(a * x[c])
    for r in rows:
        if terms[r]:
            m.Add(sum(terms[r]) >= rhs.get(r, 0))
        elif rhs.get(r, 0) > 0:
            m.AddBoolOr([])  # empty clause, infeasible
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = tlim
    s.parameters.num_workers = 2
    st = s.StatusName(s.Solve(m))
    with open(out, "a") as fo:
        fo.write(json.dumps({"name": name, "status": st, "seconds": round(time.time() - t, 1),
                             "m": len(rows), "n": len(cols)}) + "\n")
        fo.flush()
    print(name, st, flush=True)
