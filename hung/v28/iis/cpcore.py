"""Core-guided row filter with OR-Tools CP-SAT, for pure-integer models with integral data.

Each row gets an assumption literal. An infeasible solve returns an unsat core, a subset of
the assumed rows that is already infeasible, so the candidate set shrinks to the core at once
(clause-set refinement). A feasible solve returns an exact integer point that breaks the tested
row, which is the row's certificate.

Exactness. CP-SAT works in exact integer arithmetic. Rows with fractional right-hand sides are
rounded the safe way for integer points (ceil for >=, floor for <=), which keeps the integer
solution set unchanged. Rows with fractional coefficients disqualify the model.
"""

from __future__ import annotations

import math
import time

import numpy as np


import json
import os
import subprocess
import sys
import tempfile


CAP = 10**8  # stand-in domain for an infinite bound, the row-implied bounds below are what bind


def applicable(M, S) -> bool:
    """All variables integer, finite bounds at most 1e9, and all kept rows integral, under S."""
    if not np.all(S.int):
        return False
    fin = np.concatenate([M.lb[np.isfinite(M.lb)], M.ub[np.isfinite(M.ub)]])
    if np.any(np.abs(fin) > 1e9):
        return False
    A = M.A
    rows = np.flatnonzero(S.row)
    data = A[rows].data
    if len(data) and (np.any(np.abs(data - np.round(data)) > 0) or np.any(np.abs(data) > 1e9)):
        return False
    return True


class CoreFilter:
    def __init__(self, M, threads: int, log, seed: int = 0):
        self.seed = seed
        from ortools.sat.python import cp_model
        self.cp_model = cp_model
        self.M = M
        self.threads = threads
        self.log = log
        self.calls = 0

    def _build(self, rows):
        cp_model = self.cp_model
        M = self.M
        m = cp_model.CpModel()
        flb, fub = np.isfinite(M.lb), np.isfinite(M.ub)
        lb = np.where(flb, np.ceil(np.where(flb, M.lb, 0) - 1e-9), -CAP).astype(np.int64)
        ub = np.where(fub, np.floor(np.where(fub, M.ub, 0) + 1e-9), CAP).astype(np.int64)
        x = [m.NewIntVar(int(lb[j]), int(ub[j]), f"x{j}") for j in range(M.n)]
        lits = {}
        A = M.A
        for i in rows:
            s, e = A.indptr[i], A.indptr[i + 1]
            idx, val = A.indices[s:e], A.data[s:e]
            expr = sum(int(round(v)) * x[j] for j, v in zip(idx, val))
            b = m.NewBoolVar(f"r{i}")
            lo, up = M.row_lo[i], M.row_up[i]
            if np.isfinite(lo) and np.isfinite(up) and lo == up:
                if abs(lo - round(lo)) > 0:
                    m.AddBoolOr([b.Not()])  # fractional equality has no integer point
                else:
                    m.Add(expr == int(round(lo))).OnlyEnforceIf(b)
            else:
                if np.isfinite(lo):
                    m.Add(expr >= int(math.ceil(lo - 1e-9))).OnlyEnforceIf(b)
                if np.isfinite(up):
                    m.Add(expr <= int(math.floor(up + 1e-9))).OnlyEnforceIf(b)
            lits[i] = b
            # a variable with an infinite bound gets the bound this row implies, active only
            # with the row, so CP-SAT never relies on the stand-in CAP while the row is assumed
            if not (np.all(flb[idx]) and np.all(fub[idx])):
                self._implied(m, x, b, idx, val, lo, up, flb, fub)
        return m, x, lits

    def _implied(self, m, x, b, idx, val, lo, up, flb, fub):
        M = self.M
        for t, (j, a) in enumerate(zip(idx, val)):
            if flb[j] and fub[j]:
                continue
            rest = [(k, v) for k, v in zip(idx, val) if k != j]
            if not all(flb[k] and fub[k] for k, _ in rest):
                continue  # only rows where every other variable is boxed
            rmin = sum(v * (M.lb[k] if v > 0 else M.ub[k]) for k, v in rest)
            rmax = sum(v * (M.ub[k] if v > 0 else M.lb[k]) for k, v in rest)
            # lo <= a x_j + rest <= up
            hi_x, lo_x = None, None
            if np.isfinite(up):
                (hi_x, lo_x) = ((up - rmin) / a, lo_x) if a > 0 else (hi_x, (up - rmin) / a)
            if np.isfinite(lo):
                (lo_x, hi_x) = ((lo - rmax) / a, hi_x) if a > 0 else (lo_x, (lo - rmax) / a)
            if hi_x is not None and not fub[j] and abs(hi_x) < CAP:
                m.Add(x[j] <= int(math.floor(hi_x + 1e-9))).OnlyEnforceIf(b)
            if lo_x is not None and not flb[j] and abs(lo_x) < CAP:
                m.Add(x[j] >= int(math.ceil(lo_x - 1e-9))).OnlyEnforceIf(b)

    def solve(self, rows, tlimit: float):
        """'INF' with core rows, 'FEAS' with point, or 'UNK'."""
        cp_model = self.cp_model
        self.calls += 1
        m, x, lits = self._build(rows)
        m.AddAssumptions([lits[i] for i in rows])
        idx_of = {lits[i].Index(): i for i in rows}
        for workers in (self.threads, 1):
            s = cp_model.CpSolver()
            s.parameters.max_time_in_seconds = max(0.1, tlimit)
            s.parameters.num_workers = workers
            s.parameters.random_seed = self.seed
            st = s.Solve(m)
            if st == cp_model.INFEASIBLE:
                core = [idx_of[k] for k in s.SufficientAssumptionsForInfeasibility()]
                if core or workers == 1:
                    return "INF", sorted(core) if core else list(rows)
                continue  # retry single worker for a core
            if st in (cp_model.FEASIBLE, cp_model.OPTIMAL):
                return "FEAS", np.array([float(s.Value(v)) for v in x])
            return "UNK", None
        return "UNK", None

    def run(self, rows, deadline: float, on_point, on_shrink):
        """Core-guided deletion over rows. Returns (kept rows, set of rows proved necessary)."""
        t = deadline - time.time()
        st, res = self.solve(list(rows), min(t, max(10.0, 0.3 * t)))
        if st != "INF":
            self.log(f"cpsat full model {st}, skipping core filter")
            return None, set()
        C = list(res)
        on_shrink(C)
        self.log(f"cpsat first core {len(C)} of {len(rows)} rows")
        if len(C) > 0.9 * len(rows) and len(rows) > 500:  # small models still gain fast row tests
            self.log("cpsat core too large to help, leaving the rest to the deletion filter")
            return C, set()
        needed = set()
        i = 0
        while i < len(C):
            if time.time() > deadline:
                break
            r = C[i]
            if r in needed:
                i += 1
                continue
            rest = [q for q in C if q != r]
            t = deadline - time.time()
            st, res = self.solve(rest, min(t, max(5.0, 0.1 * t)))
            if st == "INF":
                C = list(res)
                on_shrink(C)
                i = 0
            else:
                if st == "FEAS":
                    on_point(res)
                    needed.add(r)
                i += 1
            if all(q in needed for q in C):
                break
        self.log(f"cpsat core filter kept {len(C)} rows, {len(needed)} proved needed, {self.calls} solves")
        return C, needed


class _Data:
    """The fields of solver.Model the core filter needs, rebuilt from an npz file."""

    def __init__(self, z):
        import scipy.sparse as sp
        self.n = int(z["n"])
        self.A = sp.csr_matrix((z["data"], z["indices"], z["indptr"]), shape=(int(z["m"]), self.n))
        self.lb, self.ub = z["lb"], z["ub"]
        self.row_lo, self.row_up = z["row_lo"], z["row_up"]


def run_in_subprocess(M, rows, threads, seed, seconds, log):
    """Run the core filter in a separate process (OR-Tools and highspy cannot share one).

    Returns (kept rows, list of witness points) or (None, []) on any failure."""
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR", "/tmp")) as d:
        inp, out = os.path.join(d, "in.npz"), os.path.join(d, "out.npz")
        A = M.A.tocsr()
        np.savez(inp, data=A.data, indices=A.indices, indptr=A.indptr, m=A.shape[0], n=A.shape[1],
                 lb=M.lb, ub=M.ub, row_lo=M.row_lo, row_up=M.row_up, rows=np.asarray(rows, dtype=np.int64),
                 threads=threads, seed=seed, seconds=seconds)
        try:
            here = os.path.dirname(os.path.abspath(__file__))  # iis folder or code archive
            env = dict(os.environ, PYTHONPATH=os.pathsep.join([here] + [x for x in [os.environ.get("PYTHONPATH")] if x]))
            p = subprocess.run([sys.executable, "-m", "cpcore", inp, out], env=env,
                               capture_output=True, text=True, timeout=seconds + 30)
        except subprocess.TimeoutExpired:
            log("cpsat worker timed out")
            return None, []
        for line in p.stderr.splitlines()[-6:]:
            log("  cpsat| " + line)
        if p.returncode != 0 or not os.path.exists(out):
            log(f"cpsat worker failed rc={p.returncode}")
            return None, []
        z = np.load(out)
        if not bool(z["ok"]):
            return None, []
        return z["C"].tolist(), list(z["points"])


def _worker(inp, out):
    z = np.load(inp)
    D = _Data(z)
    t0 = time.time()

    def wlog(msg):
        print(f"[{time.time() - t0:7.2f}s] {msg}", file=sys.stderr, flush=True)

    pts = []
    cf = CoreFilter(D, int(z["threads"]), wlog, seed=int(z["seed"]))
    C, _ = cf.run(z["rows"].tolist(), t0 + float(z["seconds"]), pts.append, lambda C: None)
    if C is None:
        np.savez(out, ok=False, C=np.zeros(0, np.int64), points=np.zeros((0, D.n)))
    else:
        P = np.array(pts) if pts else np.zeros((0, D.n))
        np.savez(out, ok=True, C=np.asarray(C, np.int64), points=P)


if __name__ == "__main__":
    _worker(sys.argv[1], sys.argv[2])
