"""Exact minimum infeasible subsystem by implicit hitting sets (guidance.md 1.3, ties.md).

Universe U. Every row, integrality of every integer column (its bounds come with it and a kept
bound of an integer column can always be traded for its integrality at no cost, ties.md Gap-Lemma
0), and the finite bounds of continuous columns.

Every feasible point x seen gives the correction set C(x) of elements of U that x violates. Every
infeasible subsystem meets every C(x), so the minimum hitting set H of the stored sets is a lower
bound, and if H itself is infeasible it is a minimum infeasible subsystem. Otherwise the oracle
returns a point satisfying H, its C(x) misses H and is added. Each new C(x) is shrunk by growing
the satisfied set a few tests at a time, which makes the cuts stronger.
"""
from __future__ import annotations

import time

import highspy
import numpy as np


class Universe:
    def __init__(self, M):
        self.M = M
        ints = np.flatnonzero(M.is_int)
        cont = np.flatnonzero(~M.is_int)
        self.elems = ([("row", i) for i in range(M.m)] + [("int", int(j)) for j in ints]
                      + [("lb", int(j)) for j in cont if np.isfinite(M.lb[j])]
                      + [("ub", int(j)) for j in cont if np.isfinite(M.ub[j])])
        self.index = {e: k for k, e in enumerate(self.elems)}
        self.nrow = M.m
        self.int_cols = ints
        self.lb_cols = np.array([e[1] for e in self.elems if e[0] == "lb"], dtype=int)
        self.ub_cols = np.array([e[1] for e in self.elems if e[0] == "ub"], dtype=int)

    def __len__(self):
        return len(self.elems)

    def cut(self, viol) -> np.ndarray:
        """Indices of U violated by a point with violation masks (rows, lb, ub, int)."""
        vr, vl, vu, vi = viol
        bad_int = (vi | vl | vu)[self.int_cols]
        parts = [np.flatnonzero(vr),
                 self.nrow + np.flatnonzero(bad_int),
                 self.nrow + len(self.int_cols) + np.flatnonzero(vl[self.lb_cols]),
                 self.nrow + len(self.int_cols) + len(self.lb_cols) + np.flatnonzero(vu[self.ub_cols])]
        return np.concatenate(parts).astype(int)

    def state(self, State, H) -> "State":
        S = State(self.M)
        S.row[:] = False
        S.int[:] = False
        S.lb[:] = False
        S.ub[:] = False
        for k in H:
            kind, j = self.elems[k]
            if kind == "row":
                S.row[j] = True
            elif kind == "int":
                S.int[j] = True
            elif kind == "lb":
                S.lb[j] = True
            else:
                S.ub[j] = True
        return S

    def from_state(self, S) -> np.ndarray:
        H = [k for k, (kind, j) in enumerate(self.elems)
             if (kind == "row" and S.row[j]) or (kind == "int" and (S.int[j] or S.lb[j] or S.ub[j]))
             or (kind == "lb" and S.lb[j]) or (kind == "ub" and S.ub[j])]
        return np.array(H, dtype=int)


def min_hitting_set(n, cuts, tlimit, threads, start=None):
    """Minimum hitting set by HiGHS. Returns (set, lower bound, optimal?)."""
    if not cuts:
        return np.array([], dtype=int), 0, True
    lp = highspy.HighsLp()
    lp.num_col_ = n
    lp.num_row_ = len(cuts)
    lp.col_cost_ = np.ones(n)
    lp.col_lower_ = np.zeros(n)
    lp.col_upper_ = np.ones(n)
    lp.row_lower_ = np.ones(len(cuts))
    lp.row_upper_ = np.full(len(cuts), highspy.kHighsInf)
    # row-wise matrix
    starts, idx = [0], []
    for c in cuts:
        idx.extend(c.tolist())
        starts.append(len(idx))
    mat = highspy.HighsSparseMatrix()
    mat.format_ = highspy.MatrixFormat.kRowwise
    mat.num_col_, mat.num_row_ = n, len(cuts)
    mat.start_ = starts
    mat.index_ = idx
    mat.value_ = [1.0] * len(idx)
    lp.a_matrix_ = mat
    lp.integrality_ = [highspy.HighsVarType.kInteger] * n
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("threads", threads)
    h.setOptionValue("time_limit", max(tlimit, 0.5))
    h.passModel(lp)
    if start is not None:
        sol = highspy.HighsSolution()
        v = np.zeros(n)
        v[start] = 1.0
        sol.col_value = v.tolist()
        try:
            h.setSolution(sol)
        except Exception:
            pass
    h.run()
    info = h.getInfo()
    if info.primal_solution_status != highspy.SolutionStatus.kSolutionStatusFeasible:
        return None, 0, False
    x = np.asarray(h.getSolution().col_value)
    H = np.flatnonzero(x > 0.5)
    opt = h.getModelStatus() == highspy.HighsModelStatus.kOptimal
    lb = int(np.ceil(info.mip_dual_bound - 1e-6)) if np.isfinite(info.mip_dual_bound) else 0
    return H, (len(H) if opt else lb), opt


def solve(M, O, State, best_S, deadline, log, point_viol, threads=8, grow_tests=8, master_cap=60.0):
    """Runs the implicit hitting set loop until the deadline.

    Returns (State or None, lower bound, proved). The State is an infeasible subsystem (by O.test)
    no larger than the best known, proved minimum when proved is True."""
    U = Universe(M)
    n = len(U)
    ub_set = U.from_state(best_S)
    ub = len(ub_set)
    cuts, seen = [], set()

    def add(c):
        c = np.unique(c)
        if len(c) == 0:
            return False
        key = c.tobytes()
        if key in seen:
            return False
        seen.add(key)
        cuts.append(c)
        return True

    for _, viol in O.cache:
        add(U.cut(viol))
    log(f"ihs universe {n}, {len(cuts)} cuts from the witness cache, upper bound {ub}")
    lb, it, t0 = 0, 0, time.time()
    while time.time() < deadline:
        it += 1
        left = deadline - time.time()
        t_core = time.time()
        H, lb_m, opt = min_hitting_set(n, cuts, min(master_cap, 0.5 * left), threads)
        if H is None:
            log("ihs master found no hitting set in time")
            break
        lb = max(lb, lb_m)
        if lb >= ub:
            log(f"ihs lower bound {lb} reaches the best size {ub}, it is minimum ({it} iterations)")
            return U.state(State, ub_set), lb, True  # bounds of integer columns traded for integrality
        S = U.state(State, H)
        st = O.test(S, min(120.0, max(1.0, deadline - time.time())))
        if st == "INF":
            if opt:
                log(f"ihs found a minimum infeasible subsystem of size {len(H)} ({it} iterations, {time.time()-t0:.0f}s)")
                return S, len(H), True
            log(f"ihs hitting set of size {len(H)} is infeasible (master not optimal, bound {lb})")
            return S, lb, False
        if st != "FEAS" or O.last is None:
            log(f"ihs oracle {st} on a hitting set of size {len(H)}, stopping")
            break
        # grow, try to satisfy a few violated elements too, so the new cut is smaller
        c = U.cut(point_viol(O.last))
        # consist.md Q2(b), a smaller stored cut that also misses H is free
        for _, viol in reversed(O.cache[-200:]):
            c2 = U.cut(viol)
            if len(c2) < len(c) and not np.isin(H, c2).any():
                c = c2
        sat = np.setdiff1d(np.arange(n), c)
        rng = np.random.default_rng(it)
        core = time.time() - t_core  # master plus oracle time of this iteration
        t_grow = time.time()
        for k in rng.permutation(c)[:grow_tests]:
            # grow only while it costs no more than the rest of the iteration (consist.md Q2(b))
            if time.time() > deadline or time.time() - t_grow > core:
                break
            T = U.state(State, np.append(sat, k))
            if O.test(T, min(30.0, max(0.5, core - (time.time() - t_grow)), max(1.0, deadline - time.time()))) == "FEAS" and O.last is not None:
                c2 = U.cut(point_viol(O.last))
                if len(c2) < len(c):
                    add(c)  # keep the larger one too, it is valid
                    c = c2
                    sat = np.setdiff1d(np.arange(n), c)
        add(c)
        if it % 10 == 0:
            log(f"ihs iteration {it}, {len(cuts)} cuts, lower bound {lb}, last hitting set {len(H)}")
    log(f"ihs stopped, lower bound {lb}, best {ub}, {it} iterations")
    return None, lb, False
