"""Witness lower bounds on the minimum IIS size (notes/theory/guidance.md section 1).

Every cached point x breaks a set B(x) of elements, and every infeasible subsystem contains an
element of every B(x) (Lemma 1.1, Theorem 1.2). So any lower bound on the minimum hitting set of
{B(x)} is a lower bound on the minimum IIS size.

Usage  python iis/lowerbound.py OUT.jsonl WORKDIR [WORKDIR ...]
Reads WORKDIR/*.witness.npz, appends one JSON line per instance to OUT.jsonl, skips done ones.
"""
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from scipy.optimize import LinearConstraint, milp, linprog


def sets_matrix(z):
    m, n = int(z["m"]), int(z["n"])
    unpack = lambda a, c: np.unpackbits(a, axis=1, count=c).astype(bool) if a.size else np.zeros((0, c), bool)
    vr, vl, vu, vi = unpack(z["vr"], m), unpack(z["vl"], n), unpack(z["vu"], n), unpack(z["vi"], n)
    is_int = z["is_int"].astype(bool)
    # int_j is in B(x) when x_j is fractional or breaks a bound of j (keeping int_j applies both)
    bi = (vi | vl | vu) & is_int
    B = np.hstack([vr, vl, vu, bi])  # columns rows, lb, ub, int
    B = B[B.any(axis=1)]  # a point breaking nothing would be a feasible point of the whole model
    return B


def greedy_dual(B):
    d = B.sum(axis=0).astype(float)
    y = np.array([1.0 / d[row].max() for row in B])
    return float(y.sum())


def reduce(B):
    """Drop duplicate sets and supersets of other sets, the bound is unchanged."""
    B = np.unique(B, axis=0)
    order = np.argsort(B.sum(axis=1))
    B = B[order]
    keep = []
    for i, r in enumerate(B):
        if not any((B[j] <= r).all() for j in keep):
            keep.append(i)
        if len(keep) > 20000:
            break
    B = B[keep]
    cols = B.any(axis=0)
    return B[:, cols]


def main(out, dirs):
    out = Path(out)
    done = set()
    if out.exists():
        done = {json.loads(l)["name"] for l in out.read_text().splitlines() if l.strip()}
    for d in dirs:
        for f in sorted(Path(d).glob("*.witness.npz")):
            name = f.name.replace(".witness.npz", "")
            if name in done:
                continue
            t0 = time.time()
            z = np.load(f)
            B = sets_matrix(z)
            rec = {"name": name, "dir": str(d), "points": int(len(B))}
            if len(B):
                rec["greedy"] = math.ceil(greedy_dual(B) - 1e-9)
                R = reduce(B)
                rec["sets_reduced"], rec["cols"] = int(R.shape[0]), int(R.shape[1])
                A = sp.csr_matrix(R.astype(float))
                nc = R.shape[1]
                lp = linprog(np.ones(nc), A_ub=-A, b_ub=-np.ones(R.shape[0]), bounds=(0, 1), method="highs")
                if lp.status == 0:
                    rec["lp"] = math.ceil(lp.fun - 1e-6)
                res = milp(np.ones(nc), constraints=LinearConstraint(A, lb=np.ones(R.shape[0])),
                           integrality=np.ones(nc), bounds=(0, 1), options={"time_limit": 60})
                db = getattr(res, "mip_dual_bound", None)
                if db is not None and np.isfinite(db):
                    rec["mip60"] = math.ceil(db - 1e-6)
                if res.status == 0:
                    rec["mip60_opt"] = True
            rec["secs"] = round(time.time() - t0, 1)
            with out.open("a") as fh:
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            print(rec, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
