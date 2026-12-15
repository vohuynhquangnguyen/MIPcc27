"""MIPcc27 IIS solver, version 0.

Deletion filter over rows, continuous bounds and integrality, with
- a feasible point cache, so a stored point that breaks exactly one kept element
  proves that element necessary without a solve (and is its certificate)
- an LP relaxation test before each MIP test, since an infeasible LP proves the
  subsystem infeasible
- dynamic batch sizes, removing many elements per solve while that works
- a hard deadline, the answer on disk is always an infeasible subsystem

Usage  python solver.py INSTANCE SOLUTION
"""

from __future__ import annotations

import json
import os
import signal
import sys
import time
from pathlib import Path

import highspy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "external" / "mipcc27"))
from mipcc_iis_checker.backend.highs import HighsBackend  # noqa: E402

TOL = 1e-5            # the checker's absolute tolerance
INF_TOL = float(os.environ.get("IIS_INF_TOL", "1e-4"))  # infeasible verdicts only believed at this looser tolerance
SOLVE_TOL = INF_TOL
CERT_TOL = 1e-9       # tolerance for points meant as certificates
MARGIN = 0.25 * TOL   # certificates must hold with this extra slack
VERIFY = os.environ.get("IIS_VERIFY", "1") == "1"              # SCIP check of the final answer
DEBUG_VERIFY = os.environ.get("IIS_DEBUG_VERIFY", "0") == "1"  # SCIP check of every INF verdict
TRACE = os.environ.get("IIS_TRACE", "0") == "1"                # log every filter decision
LP_IIS = os.environ.get("IIS_LP_IIS", "1") == "1"             # HiGHS LP IIS first cut
ADD_MIN_ROWS = int(os.environ.get("IIS_ADD_MIN_ROWS", "300"))  # additive phase above this many rows


def log(*a):
    print(f"[{time.time() - T0:8.2f}s]", *a, file=sys.stderr, flush=True)


T0 = time.time()


class Model:
    def __init__(self, path: str):
        be = HighsBackend()
        be.load_mps(path)
        m = be.np_model
        self.A = m.A.tocsr()
        self.Ac = self.A.tocsc()
        self.rhs = np.asarray(m.rhs, dtype=float)
        s = np.asarray(m.senses, dtype="U1")
        self.is_le = np.isin(s, ("<", "="))
        self.is_ge = np.isin(s, (">", "="))
        self.lb = np.asarray(m.lb, dtype=float)
        self.ub = np.asarray(m.ub, dtype=float)
        self.is_int = np.asarray(m.is_integer, dtype=bool)
        self.vnames = [str(v) for v in m.variable_names]
        self.rnames = [str(r) for r in m.constraint_names]
        self.m, self.n = self.A.shape
        self.row_lo = np.where(self.is_ge, self.rhs, -np.inf)
        self.row_up = np.where(self.is_le, self.rhs, np.inf)
        self.row_lo[~np.isfinite(self.rhs)] = -np.inf
        self.row_up[~np.isfinite(self.rhs)] = np.inf


class State:
    """Kept elements. Bounds of an integer variable are enforced while its integrality is kept."""

    def __init__(self, M: Model):
        self.row = np.ones(M.m, bool)
        self.lb = np.isfinite(M.lb).copy()
        self.ub = np.isfinite(M.ub).copy()
        self.int = M.is_int.copy()

    def copy(self):
        s = State.__new__(State)
        s.row, s.lb, s.ub, s.int = self.row.copy(), self.lb.copy(), self.ub.copy(), self.int.copy()
        return s

    def eff_lb(self):
        return self.lb | self.int

    def eff_ub(self):
        return self.ub | self.int


# element ids are (kind, index) with kind in "row", "lb", "ub", "int"


def violations(M: Model, x: np.ndarray, tol: float):
    """Boolean masks of atoms that x violates by more than tol."""
    act = M.A @ x
    vr = (M.is_le & (act - M.rhs > tol)) | (M.is_ge & (M.rhs - act > tol))
    vr &= np.isfinite(M.rhs)
    vl = np.isfinite(M.lb) & (x < M.lb - tol)
    vu = np.isfinite(M.ub) & (x > M.ub + tol)
    vi = M.is_int & (np.abs(x - np.round(x)) > tol)
    return vr, vl, vu, vi


def broken_kept(M, S: State, viol):
    """Kept elements a point breaks, as a list of (kind, idx). Forced int bounds count as the int."""
    vr, vl, vu, vi = viol
    # bounds of a kept integer variable are always enforced and are not elements,
    # so a point breaking one proves nothing about any single element
    if ((vl | vu) & S.int).any():
        return None
    out = [("row", int(i)) for i in np.flatnonzero(vr & S.row)]
    out += [("lb", int(j)) for j in np.flatnonzero(vl & S.lb)]
    out += [("ub", int(j)) for j in np.flatnonzero(vu & S.ub)]
    out += [("int", int(j)) for j in np.flatnonzero(vi & S.int)]
    return out


class Oracle:
    def __init__(self, M: Model, threads: int):
        self.M = M
        self.threads = threads
        self.calls = {"lp": 0, "mip": 0}
        self.cache: list[tuple[np.ndarray, tuple]] = []  # (x, violation masks at TOL - MARGIN)
        self.last = None  # point behind the most recent FEAS answer of test()

    def _solve(self, S: State, relax_int: bool, tol: float, tlimit: float):
        M = self.M
        lp = highspy.HighsLp()
        rows = np.flatnonzero(S.row)
        sub = M.A[rows].tocsc()
        lp.num_col_ = M.n
        lp.num_row_ = len(rows)
        lp.col_cost_ = np.zeros(M.n)
        lp.col_lower_ = np.where(S.eff_lb(), M.lb, -np.inf)
        lp.col_upper_ = np.where(S.eff_ub(), M.ub, np.inf)
        if not relax_int and S.int.any():
            lp.integrality_ = [highspy.HighsVarType.kInteger if f else highspy.HighsVarType.kContinuous
                               for f in S.int]
        lp.row_lower_ = M.row_lo[rows]
        lp.row_upper_ = M.row_up[rows]
        mat = highspy.HighsSparseMatrix()
        mat.format_ = highspy.MatrixFormat.kColwise
        mat.start_ = sub.indptr.tolist()
        mat.index_ = sub.indices.tolist()
        mat.value_ = sub.data.tolist()
        lp.a_matrix_ = mat
        h = highspy.Highs()
        h.setOptionValue("output_flag", False)
        h.setOptionValue("threads", self.threads)
        h.setOptionValue("primal_feasibility_tolerance", tol)
        h.setOptionValue("mip_feasibility_tolerance", tol)
        h.setOptionValue("time_limit", max(tlimit, 0.01))
        h.passModel(lp)
        h.run()
        st = h.getModelStatus()
        if st == highspy.HighsModelStatus.kInfeasible:
            return "INF", None
        if h.getInfo().primal_solution_status == highspy.SolutionStatus.kSolutionStatusFeasible:
            return "FEAS", np.asarray(h.getSolution().col_value, dtype=float)
        return "UNK", None

    def lp_iis(self, S: State, tlimit: float):
        """HiGHS LP IIS of S with integrality dropped. Returns a smaller State or None."""
        M = self.M
        rows = np.flatnonzero(S.row)
        sub = M.A[rows].tocsc()
        lp = highspy.HighsLp()
        lp.num_col_, lp.num_row_ = M.n, len(rows)
        lp.col_cost_ = np.zeros(M.n)
        lp.col_lower_ = np.where(S.eff_lb(), M.lb, -np.inf)
        lp.col_upper_ = np.where(S.eff_ub(), M.ub, np.inf)
        lp.row_lower_, lp.row_upper_ = M.row_lo[rows], M.row_up[rows]
        mat = highspy.HighsSparseMatrix()
        mat.format_ = highspy.MatrixFormat.kColwise
        mat.start_, mat.index_, mat.value_ = sub.indptr.tolist(), sub.indices.tolist(), sub.data.tolist()
        lp.a_matrix_ = mat
        h = highspy.Highs()
        h.setOptionValue("output_flag", False)
        h.setOptionValue("primal_feasibility_tolerance", SOLVE_TOL)
        h.setOptionValue("iis_strategy", 6)
        h.setOptionValue("time_limit", max(tlimit, 0.1))
        h.setOptionValue("iis_time_limit", max(tlimit, 0.1))
        h.passModel(lp)
        h.run()
        if h.getModelStatus() != highspy.HighsModelStatus.kInfeasible:
            return None
        st, I = h.getIis()
        if st == highspy.HighsStatus.kError or not I.valid_:
            return None
        T = S.copy()
        T.int[:] = False
        T.row[:] = False
        T.row[rows[np.asarray(list(I.row_index_), dtype=int)]] = True
        T.lb[:] = False
        T.ub[:] = False
        for j, b in zip(I.col_index_, I.col_bound_):
            b = int(b)
            if b in (2, 4):
                T.lb[j] = np.isfinite(M.lb[j]) and S.eff_lb()[j]
            if b in (3, 4):
                T.ub[j] = np.isfinite(M.ub[j]) and S.eff_ub()[j]
        return T

    def add_point(self, x):
        self.cache.append((x, violations(self.M, x, TOL - MARGIN)))

    def cached_witness(self, S: State, e):
        """A cached point that breaks exactly e among kept elements (with margin)."""
        for x, viol in reversed(self.cache):
            b = broken_kept(self.M, S, viol)
            if b is not None and b == [e] and self._strict(x, e):
                return x
        return None

    def cached_feasible(self, S: State):
        for x, viol in reversed(self.cache):
            b = broken_kept(self.M, S, viol)
            if b is not None and not b:
                return x
        return None

    def _strict(self, x, e):
        """e must be broken by clearly more than TOL."""
        M = self.M
        k, i = e
        t = TOL + MARGIN
        if k == "row":
            a = M.A[i] @ x
            return (M.is_le[i] and a - M.rhs[i] > t) or (M.is_ge[i] and M.rhs[i] - a > t)
        if k == "lb":
            return x[i] < M.lb[i] - t
        if k == "ub":
            return x[i] > M.ub[i] + t
        return abs(x[i] - round(x[i])) > t

    def test(self, S: State, tlimit: float):
        """Is subsystem S infeasible? returns 'INF', 'FEAS' or 'UNK'."""
        xc = self.cached_feasible(S)
        if xc is not None:
            self.last = xc
            return "FEAS"
        # INF is only believed at the loose tolerance INF_TOL (no point within 1e-4, so none
        # within the checker's 1e-5). FEAS is only believed with a point that satisfies S within TOL.
        # Anything in between is the grey zone and reported UNK, which keeps the elements.
        t0 = time.time()

        def left():
            return tlimit - (time.time() - t0)

        def good(x):
            self.add_point(x)
            b = broken_kept(self.M, S, violations(self.M, x, TOL))
            if b is not None and not b:
                self.last = x
                return True
            return False

        relax_only = not S.int.any()
        self.calls["lp"] += 1
        st, x = self._solve(S, True, INF_TOL, tlimit)
        if st == "INF":
            return "INF"
        if st == "FEAS" and good(x):
            return "FEAS"
        if relax_only:
            st, x = self._solve(S, True, CERT_TOL, left())
            return "FEAS" if st == "FEAS" and good(x) else "UNK"
        self.calls["mip"] += 1
        st, x = self._solve(S, False, INF_TOL, left())
        if TRACE:
            log(f"  mip tol={INF_TOL:g} -> {st}")
        if st == "INF":
            return "INF"
        if st == "FEAS" and good(x):
            return "FEAS"
        if st == "UNK":
            return "UNK"
        self.calls["mip"] += 1
        self.calls["grey"] = self.calls.get("grey", 0) + 1
        st, x = self._solve(S, False, CERT_TOL, left())
        if TRACE:
            log(f"  mip tol={CERT_TOL:g} -> {st}")
        return "FEAS" if st == "FEAS" and good(x) else "UNK"

    def certificate(self, S: State, e, tlimit: float):
        x = self.cached_witness(S, e)
        if x is not None:
            return x
        T = S.copy()
        drop(T, e)
        st, x = self._solve(T, False, CERT_TOL, tlimit)
        if st != "FEAS":
            return None
        self.add_point(x)
        b = broken_kept(self.M, S, self.cache[-1][1])
        if b == [e] and self._strict(x, e):
            return x
        return None


def scip_status(M: Model, S: State, tol: float, tlimit: float) -> str:
    """Second opinion from SCIP on subsystem S, 'INF', 'FEAS' or 'UNK'."""
    import pyscipopt as ps
    mdl = ps.Model()
    mdl.hideOutput()
    mdl.setParam("numerics/feastol", tol)
    mdl.setParam("limits/time", max(tlimit, 0.5))
    lb = np.where(S.eff_lb(), M.lb, -np.inf)
    ub = np.where(S.eff_ub(), M.ub, np.inf)
    xs = [mdl.addVar(lb=None if not np.isfinite(lb[j]) else float(lb[j]),
                     ub=None if not np.isfinite(ub[j]) else float(ub[j]),
                     vtype="I" if S.int[j] else "C") for j in range(M.n)]
    A = M.A
    for i in np.flatnonzero(S.row):
        s, e = A.indptr[i], A.indptr[i + 1]
        expr = ps.quicksum(float(v) * xs[j] for j, v in zip(A.indices[s:e], A.data[s:e]))
        lo, up = M.row_lo[i], M.row_up[i]
        if np.isfinite(lo) and np.isfinite(up) and lo == up:
            mdl.addCons(expr == float(lo))
        else:
            if np.isfinite(lo):
                mdl.addCons(expr >= float(lo))
            if np.isfinite(up):
                mdl.addCons(expr <= float(up))
    mdl.optimize()
    st = mdl.getStatus()
    if st == "infeasible":
        return "INF"
    if mdl.getNSols() > 0:
        sol = mdl.getBestSol()
        x = np.array([mdl.getSolVal(sol, v) for v in xs])
        b = broken_kept(M, S, violations(M, x, TOL))
        return "FEAS" if b is not None and not b else "UNK"
    return "UNK"


def drop(S: State, e):
    k, i = e
    getattr(S, k)[i] = False


def kept_elements(S: State, M: Model):
    """Counted elements of S, in the order they are tried for removal."""
    out = [("row", int(i)) for i in np.flatnonzero(S.row)]
    out += [("int", int(j)) for j in np.flatnonzero(S.int)]
    out += [("lb", int(j)) for j in np.flatnonzero(S.lb & ~S.int)]
    out += [("ub", int(j)) for j in np.flatnonzero(S.ub & ~S.int)]
    return out


def to_json(M: Model, S: State, certs: dict):
    def cert(e):
        x = certs.get(e)
        if x is None:
            return {}
        return {"certificate": {M.vnames[j]: float(x[j]) for j in np.flatnonzero(x != 0.0)}}

    rows = {}
    for i in range(M.m):
        rows[M.rnames[i]] = {"action": "keep", **cert(("row", i))} if S.row[i] else {"action": "relax"}
    cols = {}
    for j in range(M.n):
        c = {}
        if M.is_int[j]:
            c["integrality"] = ({"action": "keep", **cert(("int", j))} if S.int[j] else {"action": "relax"})
        if not S.int[j]:
            if np.isfinite(M.lb[j]):
                c["lower_bound"] = {"action": "keep", **cert(("lb", j))} if S.lb[j] else {"action": "relax"}
            if np.isfinite(M.ub[j]):
                c["upper_bound"] = {"action": "keep", **cert(("ub", j))} if S.ub[j] else {"action": "relax"}
        if c:
            cols[M.vnames[j]] = c
    return {"rows": rows, "columns": cols}


def write_atomic(path: str, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


class Deadline(Exception):
    pass


def main(inst: str, out: str):
    limit = float(os.environ.get("MIPCC_TIME_LIMIT", "3600"))
    threads = int(os.environ.get("MIPCC_THREADS", "8"))
    margin = min(60.0, 0.05 * limit) + 5.0
    deadline = T0 + limit - margin
    stop = {"flag": False}
    signal.signal(signal.SIGTERM, lambda *a: stop.update(flag=True))

    write_atomic(out, {})  # all keep, valid whenever the model is infeasible
    M = Model(inst)
    log(f"loaded m={M.m} n={M.n} ints={int(M.is_int.sum())}")
    O = Oracle(M, threads)
    S = State(M)
    necessary: dict = {}  # element -> witness point
    history: list = []    # removed groups, in order
    last_write = [0.0]

    def remaining():
        if stop["flag"]:
            return 0.0
        return deadline - time.time()

    def checkpoint(force=False):
        if force or time.time() - last_write[0] > 10:
            write_atomic(out, to_json(M, S, {}))
            last_write[0] = time.time()

    def try_remove(group):
        """Try removing group from S. True if removed."""
        if remaining() <= 0:
            raise Deadline
        T = S.copy()
        for e in group:
            drop(T, e)
        t1 = time.time()
        st = O.test(T, min(remaining(), max(5.0, 0.2 * remaining())))
        if TRACE:
            log(f"try {group[0][0]} x{len(group)} first={group[0][1]} -> {st} in {time.time()-t1:.2f}s")
        if st == "INF" and DEBUG_VERIFY:
            s2 = scip_status(M, T, INF_TOL, 60.0)
            if s2 != "INF":
                log(f"DISAGREE highs=INF scip={s2} group={group[:5]}{'...' if len(group) > 5 else ''}"
                    f" size={len(group)} lp_calls={O.calls}")
        if st == "INF":
            for e in group:
                drop(S, e)
            history.append(list(group))
            checkpoint()
            return True
        if st == "FEAS" and len(group) == 1:
            x = O.cache[-1][0] if O.cache else None
            necessary[group[0]] = x
        return False

    try:
        # stage 1, relax all integrality at once if the LP relaxation is infeasible
        if S.int.any():
            ints = [("int", int(j)) for j in np.flatnonzero(S.int)]
            if try_remove(ints):
                log("LP relaxation infeasible, all integrality relaxed")
        # stage 1b, if the LP relaxation is infeasible jump to HiGHS's LP IIS, kept only if our own test agrees
        if not S.int.any() and LP_IIS:
            T = O.lp_iis(S, min(remaining(), 0.3 * remaining()))
            if T is not None:
                st = O.test(T, min(remaining(), 60.0))
                log(f"LP IIS has {len(kept_elements(T, M))} elements, own test {st}")
                if st == "INF":
                    removed = [e for e in kept_elements(S, M) if not getattr(T, e[0])[e[1]]]
                    S = T
                    history.append(removed)
                    checkpoint(force=True)
        # stage 1c, large models, witness-guided additive phase. Start from no rows, add the rows the
        # current point breaks until the set is infeasible, so every solve stays small
        if S.row.sum() > ADD_MIN_ROWS and remaining() > 0:
            T = S.copy()
            T.row[:] = False
            t_add = time.time()
            steps = 0
            scale = 1.0 + abs(M.A).max(axis=1).toarray().ravel()
            while remaining() > 0:
                st = O.test(T, min(remaining(), max(5.0, 0.1 * remaining())))
                steps += 1
                if st != "FEAS":
                    break
                x = O.last
                act = M.A @ x
                gap = np.maximum(np.where(M.is_le, act - M.rhs, -np.inf), np.where(M.is_ge, M.rhs - act, -np.inf))
                cand = np.flatnonzero(S.row & ~T.row & (gap > TOL))
                if len(cand) == 0:
                    st = "UNK"
                    break
                nadd = max(1, int(T.row.sum()) // 20)
                pick = cand[np.argsort(-(gap[cand] / scale[cand]))[:nadd]]
                T.row[pick] = True
            log(f"additive phase {st} with {int(T.row.sum())} rows after {steps} tests in {time.time()-t_add:.1f}s")
            if st == "INF":
                removed = [e for e in kept_elements(S, M) if not getattr(T, e[0])[e[1]]]
                S = T
                history.append(removed)
                checkpoint(force=True)
        # stage 2, deletion filter with dynamic batches
        for phase in ("row", "int", "lb", "ub"):
            cand = [e for e in kept_elements(S, M) if e[0] == phase]
            k = max(1, len(cand) // 8)
            i = 0
            while i < len(cand):
                group = [e for e in cand[i:i + k] if getattr(S, e[0])[e[1]] and e not in necessary]
                if not group:
                    i += k
                    continue
                if len(group) == 1 and O.cached_witness(S, group[0]) is not None:
                    necessary[group[0]] = O.cached_witness(S, group[0])
                    i += 1
                    continue
                if try_remove(group):
                    i += k
                    k = min(2 * k, max(1, len(cand)))
                elif k > 1:
                    k = max(1, k // 4)
                else:
                    i += 1
            log(f"phase {phase} done, kept {len(kept_elements(S, M))}, calls {O.calls}")
    except Deadline:
        log("deadline during filtering")

    # second opinion, if SCIP finds S feasible, undo removals until it does not
    hard_left = T0 + limit - 10.0 - time.time()
    if VERIFY and history and hard_left > 5:
        budget = min(hard_left / 3, 300.0)
        st = scip_status(M, S, INF_TOL, budget)
        log(f"final verify scip={st}")
        if st == "FEAS":
            def state_after(p):
                T = State(M)
                for g in history[:p]:
                    for e in g:
                        drop(T, e)
                return T
            lo, hi = 0, len(history)  # state_after(lo) trusted infeasible (full model), hi is not
            while hi - lo > 1 and time.time() < T0 + limit - 15.0:
                mid = (lo + hi) // 2
                left = T0 + limit - 15.0 - time.time()
                if scip_status(M, state_after(mid), INF_TOL, max(1.0, left / 4)) == "INF":
                    lo = mid
                else:
                    hi = mid
            S = state_after(lo)
            log(f"backtracked to {lo} of {len(history)} removal steps, kept {len(kept_elements(S, M))}")
    checkpoint(force=True)

    # stage 3, certificates for kept elements
    certs = {}
    kept = kept_elements(S, M)
    # cheap pass first, stored points only, done even past the soft deadline
    hard = T0 + limit - 5.0
    for e in kept:
        if time.time() > hard - 2.0:
            break
        x = O.cached_witness(S, e)
        if x is not None:
            certs[e] = x
    write_atomic(out, to_json(M, S, certs))
    for e in kept:
        if remaining() <= 0:
            break
        if e in certs:
            continue
        x = O.certificate(S, e, min(remaining(), 30.0))
        if x is not None:
            certs[e] = x
    write_atomic(out, to_json(M, S, certs))
    log(f"done kept={len(kept)} certs={len(certs)} calls={O.calls}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
