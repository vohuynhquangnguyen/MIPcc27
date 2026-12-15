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


def applicable(M, S) -> bool:
    """All variables integer with finite bounds and all kept rows integral, under S."""
    if not np.all(S.int):
        return False
    if not (np.all(np.isfinite(M.lb)) and np.all(np.isfinite(M.ub))):
        return False
    if np.any(np.abs(M.lb) > 1e9) or np.any(np.abs(M.ub) > 1e9):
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
        lb = np.ceil(M.lb - 1e-9).astype(np.int64)
        ub = np.floor(M.ub + 1e-9).astype(np.int64)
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
        return m, x, lits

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
