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
import math
import os
import signal
import sys
import time
from pathlib import Path

import highspy
import numpy as np

HERE = Path(__file__).resolve().parent  # the iis folder
sys.path.insert(0, os.environ.get("IIS_CHECKER", str(HERE.parent / "external" / "mipcc27")))
sys.path.insert(0, str(HERE))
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
ADD_MIN_ROWS = int(os.environ.get("IIS_ADD_MIN_ROWS", "1000"))  # additive phase above this many rows
CPSAT = os.environ.get("IIS_CPSAT", "1") == "1"                # CP-SAT core filter for pure-integer models
CP_SHARE = float(os.environ.get("IIS_CP_SHARE", "0.25"))      # share of remaining time for the CP-SAT filter
IMPROVE = os.environ.get("IIS_IMPROVE", "1") == "1"
PAR = int(os.environ.get("IIS_PAR", "0"))  # parallel test workers, 0 means MIPCC_THREADS            # reruns with shuffled orders in spare time
# Ungar singleton switch, off by default. It fired on dingo from 10 early group answers and
# left the row phase unfinished in v15, v17 and v18 (2328 to 4645 against 1950)
# time shares of the row, int and lb phases (ub gets the rest), of the time left at phase start
# fixed shares cut productive row phases (dives, neos-1461051 in v22), so phases now end on a
# stall, not a share. Shares stay available for experiments
PHASE_SHARE = [float(x) for x in os.environ.get("IIS_PHASE_SHARE", "1,1,1").split(",")]
# restart on an early row stall, off by default, it fired on dives at 189 s with 8725 kept (v24)
# and the new order ended at 9473. Set IIS_RESTART_BEFORE=0.35 to enable
LOAD_ORDER = os.environ.get("IIS_LOAD_ORDER", "1") == "1"  # consist.md Q1 load-guided orders on reruns
LOAD_BETAS = [float(b) for b in os.environ.get("IIS_LOAD_BETAS", "0,1,inf").split(",")]  # by seed, 0 is uniform
LOAD_POINTS = int(os.environ.get("IIS_LOAD_POINTS", "3000"))  # most recent cached points used
POLISH = os.environ.get("IIS_POLISH", "1") == "1"  # drop elements whose certificate test is INF
SCORE_SELECT = os.environ.get("IIS_SCORE_SELECT", "1") == "1"  # compare answers by (1 + gamma) / size
IHS = os.environ.get("IIS_IHS", "1") == "1"  # exact mode by implicit hitting sets
IHS_MAX = int(os.environ.get("IIS_IHS_MAX", "3000"))  # largest element universe for it
IHS_SEED = int(os.environ.get("IIS_IHS_SEED", "2"))  # the rerun that runs it
IHS_SHARE = float(os.environ.get("IIS_IHS_SHARE", "0.5"))  # share of the remaining time
RETIGHTEN = os.environ.get("IIS_RETIGHTEN", "1") == "1"  # reruns 3, 7, ... restore all ints
ROW_BACK = os.environ.get("IIS_ROW_BACK", "0") == "1"  # rerun 4, add rows back, free columns, off until it wins on the combined set (fitted on mod008inf)
GATE_CAP = float(os.environ.get("IIS_GATE_CAP", "300"))  # fitted on stein45inf at 3600 s
ROW_BACK_MAX = int(os.environ.get("IIS_ROW_BACK_MAX", "200"))  # only models with few rows
FARKAS = os.environ.get("IIS_FARKAS", "1") == "1"  # reweighted l1 Farkas start for rerun 1
PARITY = os.environ.get("IIS_PARITY", "1") == "1"  # signed parity certificate start
PHASES = tuple(os.environ.get("IIS_PHASES", "row,free,int,ub,lb").split(","))
# portfolio, reruns with seed % 4 in (2, 3) use the v26 strategy (int-only general relaxation,
# phases row int lb ub). Neither order wins everywhere (dell 140 with v26, 189 with v27 on the
# same rerun, dingo the other way) and reruns run to the deadline, so alternate and keep the best
PHASES_ALT = tuple(os.environ.get("IIS_PHASES_ALT", "row,int,lb,ub").split(","))
PORTFOLIO = os.environ.get("IIS_PORTFOLIO", "1") == "1"
GEN_RELAX = os.environ.get("IIS_GEN_RELAX", "1") == "1"  # relax all general-integer integrality first
RESTART_BEFORE = float(os.environ.get("IIS_RESTART_BEFORE", "0"))  # share of the limit
STALL_RULE = os.environ.get("IIS_STALL_RULE", "rate")  # "rate" (consist.md Q3) or "fixed"
STALL_WIN = float(os.environ.get("IIS_STALL_WIN", "60"))
STALL_MIN = int(os.environ.get("IIS_STALL_MIN", "15"))
SINGLE_SWITCH = os.environ.get("IIS_SINGLE_SWITCH", "0") == "1"
IMPROVE_STALE = int(os.environ.get("IIS_IMPROVE_STALE", "3"))  # stop after this many reruns without a gain


def log(*a):
    print(f"[{time.time() - T0:8.2f}s]", *a, file=sys.stderr, flush=True)


T0 = float(os.environ.get("IIS_T0", time.time()))  # the supervisor's start time when run as its child


class Model:
    def __init__(self, path: str):
        be = HighsBackend()
        be.load_mps(path)
        m = be.np_model
        self.np = m
        self.hbe = be
        self.path = path
        self._scip = None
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

    @property
    def free(self):
        # ("free", j) stands for int, lb and ub of j together (gaps.md Q2), kept while int is kept
        return self.int


# element ids are (kind, index) with kind in "row", "lb", "ub", "int"


def snap(M: Model, x: np.ndarray) -> np.ndarray:
    """Round integer variables that are within TOL of an integer to that integer exactly.

    Solvers judge such points after rounding, and on big-M rows (coefficients up to 1e7) a
    1e-11 offset hides a row violation of hundreds. A snapped point that still fits is also a
    strictly stronger certificate."""
    x = np.asarray(x, dtype=float).copy()
    r = np.round(x)
    near = M.is_int & (np.abs(x - r) <= TOL)
    x[near] = r[near]
    return x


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
        self.by_elem: dict = {}  # atom -> ids of cached points breaking it
        self.judge = False  # judge mode, see _judge_test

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
        if not np.all(np.isfinite(x)):
            return
        x = snap(self.M, x)
        viol = violations(self.M, x, TOL - MARGIN)
        pid = len(self.cache)
        self.cache.append((x, viol))
        # index the point under every atom it breaks, so witness lookups only scan relevant points
        vr, vl, vu, vi = viol
        for kind, mask in (("row", vr), ("lb", vl), ("ub", vu), ("int", vi)):
            for i in np.flatnonzero(mask):
                self.by_elem.setdefault((kind, int(i)), []).append(pid)

    def cached_witness(self, S: State, e):
        """A cached point that breaks exactly e among kept elements (with margin)."""
        for pid in reversed(self.by_elem.get(e, ())):
            x, viol = self.cache[pid]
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
        if self.judge:
            return self._judge_test(S, tlimit)
        # INF is only believed at the loose tolerance INF_TOL (no point within 1e-4, so none
        # within the checker's 1e-5). FEAS is only believed with a point that satisfies S within TOL.
        # Anything in between is the grey zone and reported UNK, which keeps the elements.
        t0 = time.time()

        def left():
            return tlimit - (time.time() - t0)

        def good(x):
            if not np.all(np.isfinite(x)):
                return False
            x = snap(self.M, x)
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

    def _judge_test(self, S: State, tlimit: float) -> str:
        """Judge mode, for numerically hard models where our own tests and the checker disagree.

        Asks the official checker's HiGHS backend at the checker tolerance, and believes INF only
        if the checker's SCIP backend does not find a point either. A cheap own LP test first
        catches easy FEAS cases with a point to cache."""
        self.calls["judge"] = self.calls.get("judge", 0) + 1
        t0 = time.time()
        st, x = self._solve(S, True, CERT_TOL, max(1.0, 0.2 * tlimit))
        if st == "FEAS" and x is not None and np.all(np.isfinite(x)):
            x = snap(self.M, x)
            b = broken_kept(self.M, S, violations(self.M, x, TOL))
            if b is not None and not b:
                self.add_point(x)
                self.last = x
                return "FEAS"
        lft = max(1.0, tlimit - (time.time() - t0))
        h = highs_status(self.M, S, TOL, lft / 2)
        if h != "INF":
            return h
        c = scip_status(self.M, S, TOL, max(1.0, tlimit - (time.time() - t0)))
        return "FEAS" if c == "FEAS" else "INF"

    def certificate(self, S: State, e, tlimit: float):
        x = self.cached_witness(S, e)
        if x is not None:
            return x
        T = S.copy()
        drop(T, e)
        st, x = self._solve(T, False, CERT_TOL, tlimit)
        if st != "FEAS":
            return None
        if not np.all(np.isfinite(x)):
            return None
        x = snap(self.M, x)
        self.add_point(x)
        b = broken_kept(self.M, S, violations(self.M, x, TOL - MARGIN))
        if b == [e] and self._strict(x, e):
            return x
        return None


def name_sets(M: Model, S: State):
    """Kept rows, applied bounds and kept integers by name, as the checker builds them."""
    rows = {M.rnames[i] for i in np.flatnonzero(S.row)}
    lbs = {M.vnames[j] for j in np.flatnonzero(S.eff_lb() & np.isfinite(M.lb))}
    ubs = {M.vnames[j] for j in np.flatnonzero(S.eff_ub() & np.isfinite(M.ub))}
    ints = {M.vnames[j] for j in np.flatnonzero(S.int)}
    return rows, lbs, ubs, ints


def scip_status(M: Model, S: State, tol: float, tlimit: float) -> str:
    """Second opinion through the official checker's SCIP backend. 'INF', 'FEAS' or 'UNK'.

    Uses the checker's own subsystem solve, so FEAS always comes with a point the checker's
    arithmetic accepts at tol. Any exception gives 'UNK'."""
    try:
        if M._scip is None:
            from mipcc_iis_checker.backend.scip import ScipBackend
            be = ScipBackend()
            be.load_mps(M.path)
            M._scip = be
        st, _ = M._scip.solve_subsystem(*name_sets(M, S), time_limit=max(tlimit, 1.0), tolerance=tol)
        return {"INFEASIBLE": "INF", "FEASIBLE": "FEAS"}.get(st, "UNK")
    except Exception as ex:  # never let the second opinion crash the run
        log(f"scip_status error {type(ex).__name__}: {ex}")
        return "UNK"


def highs_status(M: Model, S: State, tol: float, tlimit: float) -> str:
    """Second opinion through the official checker's HiGHS backend, 'INF', 'FEAS' or 'UNK'."""
    try:
        st, _ = M.hbe.solve_subsystem(*name_sets(M, S), time_limit=max(tlimit, 1.0), tolerance=tol)
        return {"INFEASIBLE": "INF", "FEASIBLE": "FEAS"}.get(st, "UNK")
    except Exception as ex:
        log(f"highs_status error {type(ex).__name__}: {ex}")
        return "UNK"


def judge_vote(M: Model, S: State, tlimit: float):
    """Vote of the checker's SCIP and HiGHS backends at the checker tolerance.

    Returns (verdict, quick). FEAS if either finds a point, INF if one proves infeasibility and
    neither finds a point, else UNK. quick tells a numerical UNK from a timeout."""
    t = time.time()
    a = scip_status(M, S, TOL, tlimit / 2)
    if a == "FEAS":
        return "FEAS", True
    b = highs_status(M, S, TOL, tlimit / 2)
    log(f"judge vote scip={a} highs={b} in {time.time() - t:.1f}s")
    if b == "FEAS":
        return "FEAS", True
    if "INF" in (a, b):
        return "INF", True
    return "UNK", time.time() - t < 0.8 * tlimit


def valid_certs(M: Model, S: State, certs: dict) -> dict:
    """Keep only certificates the checker's own arithmetic accepts, as written to JSON."""
    rows, lbs, ubs, ints = name_sets(M, S)
    km = M.np.sub_system(rows, lbs, ubs, ints)
    kind = {"row": "row", "lb": "lower_bound", "ub": "upper_bound", "int": "integer"}
    out = {}
    for e, x in certs.items():
        if not np.all(np.isfinite(x)):
            continue
        k, i = e
        name = M.rnames[i] if k == "row" else M.vnames[i]
        cert = {M.vnames[j]: float(x[j]) for j in np.flatnonzero(x != 0.0)}
        try:
            ok, _ = km.is_feasible(cert, TOL, ignore=(kind[k], name))
        except Exception:
            ok = False
        if ok:
            out[e] = x
    return out


def _rows_state(S: State, rows) -> State:
    T = S.copy()
    keep = np.zeros(len(T.row), bool)
    keep[np.asarray(rows, dtype=int)] = True
    T.row &= keep
    return T


def drop(S: State, e):
    k, i = e
    if k == "free":  # the whole variable, integrality and both bounds
        S.int[i] = S.lb[i] = S.ub[i] = False
        return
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


class Restart(Exception):
    """The first extraction stalled early, start again with another order."""


class PhaseOver(Exception):
    """The time budget of one deletion phase is spent, its untested elements stay kept."""


# ---- parallel single-element tests ---------------------------------------------------------
# Workers are spawned fresh and load the model themselves (HiGHS does not survive a fork).
# A FEAS answer for S minus e stays valid for every later (smaller) S, so it proves e necessary
# no matter what happens meanwhile. An INF answer is only usable if S did not change since.
_W = {}


_POOLS: list = []  # live worker pools of this process, killed before any exit


def _kill_pools():
    for p in _POOLS:
        try:
            for w in getattr(p, "_pool", []):
                if w.pid:
                    os.kill(w.pid, signal.SIGKILL)
        except Exception:
            pass


def _w_init(path):
    import threading as _th
    try:  # the kernel kills this worker the moment the parent dies, even inside a HiGHS solve
        import ctypes
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
    except Exception:
        pass
    M = Model(path)
    _W["O"] = Oracle(M, 1)
    _W["M"] = M
    ppid = os.getppid()

    def orphan_guard():  # never outlive the parent, even after its os._exit
        while True:
            if os.getppid() != ppid:
                os._exit(0)
            time.sleep(0.5)
    _th.Thread(target=orphan_guard, daemon=True).start()


def _w_test(packed, tlimit, judge=False):
    M = _W["M"]
    T = State.__new__(State)
    T.row = np.unpackbits(packed[0], count=M.m).astype(bool)
    T.lb = np.unpackbits(packed[1], count=M.n).astype(bool)
    T.ub = np.unpackbits(packed[2], count=M.n).astype(bool)
    T.int = np.unpackbits(packed[3], count=M.n).astype(bool)
    O = _W["O"]
    O.last = None
    O.judge = judge
    st = O.test(T, tlimit)
    return st, (O.last if st == "FEAS" else None)


def _w_cert(packed, e, tlimit):
    """Raw point for S minus e at tight tolerance, judged by the parent."""
    M = _W["M"]
    T = State.__new__(State)
    T.row = np.unpackbits(packed[0], count=M.m).astype(bool)
    T.lb = np.unpackbits(packed[1], count=M.n).astype(bool)
    T.ub = np.unpackbits(packed[2], count=M.n).astype(bool)
    T.int = np.unpackbits(packed[3], count=M.n).astype(bool)
    drop(T, e)
    st, x = _W["O"]._solve(T, False, CERT_TOL, tlimit)
    if st == "FEAS" and x is not None and np.all(np.isfinite(x)):
        return x
    return st  # "INF" makes e a polish candidate (consist.md Fact 4.1)


def _pack(T: State):
    return (np.packbits(T.row), np.packbits(T.lb), np.packbits(T.ub), np.packbits(T.int))


def main(inst: str, out: str):
    limit = float(os.environ.get("MIPCC_TIME_LIMIT", "3600"))
    threads = int(os.environ.get("MIPCC_THREADS", "8"))
    margin = min(60.0, 0.05 * limit) + 5.0
    deadline = T0 + limit - margin
    stop = {"flag": False}
    signal.signal(signal.SIGTERM, lambda *a: stop.update(flag=True))

    write_atomic(out, {})  # all keep, valid whenever the model is infeasible
    # watchdog, whatever is running, exit 0 just before the limit. Every write is atomic, so the
    # file on disk is always a complete answer
    import threading
    wd = threading.Timer(max(1.0, T0 + limit - 3.0 - time.time()), lambda: (log("watchdog exit"), _kill_pools(), os._exit(0)))
    wd.daemon = True
    wd.start()
    M = Model(inst)
    log(f"loaded m={M.m} n={M.n} ints={int(M.is_int.sum())}")
    O = Oracle(M, threads)
    best = {"S": None, "size": None}
    nwork = PAR or threads
    pool = {"p": None}
    streamed = [math.inf]  # size of the answer streamed to disk by the first extraction

    def get_pool():
        if pool["p"] is None and nwork > 1:
            import multiprocessing as mp
            pool["p"] = mp.get_context("spawn").Pool(nwork, initializer=_w_init, initargs=(M.path,))
            _POOLS.append(pool["p"])
            log(f"started {nwork} test workers")
        return pool["p"]

    def remaining():
        if stop["flag"]:
            return 0.0
        return deadline - time.time()

    def exact_mode(B, budget):
        """Implicit hitting sets (iis/ihs.py), on models with a small element universe. Returns
        True when the best answer is proved minimum."""
        nonlocal good
        import ihs
        nU = M.m + int(M.is_int.sum()) + int(np.isfinite(M.lb[~M.is_int]).sum() + np.isfinite(M.ub[~M.is_int]).sum())
        if nU > IHS_MAX:
            return False
        log(f"exact mode on a universe of {nU}, {budget:.0f}s")
        try:
            S3, lb, proved = ihs.solve(M, O, State, B, time.time() + budget, log,
                                       lambda x: violations(M, snap(M, x), TOL - MARGIN), threads=nwork)
        except Exception as ex:
            log(f"exact mode failed {type(ex).__name__}: {ex}")
            return False
        if S3 is not None:
            n3 = len(kept_elements(S3, M))
            if n3 < best["size"]:
                v3 = judge_vote(M, S3, min(120.0, 0.1 * remaining()))[0]
                log(f"exact mode answer {n3}, vote {v3} (best {best['size']} {best['v']})")
                if (v3 == "INF", -n3) > (best["v"] == "INF", -best["size"]):
                    good3 = certify(S3, deadline)
                    best["S"], best["size"], best["v"], good = S3, n3, v3, good3
                    sizes.append(n3)
                    write_atomic(out, to_json(M, S3, good3))
        return proved and best["v"] == "INF"

    def load_order(S, cand, beta, rng):
        """consist.md Q1. Cached points that break only candidates give correction sets C'(x)
        of this phase. Elements with low load s(e) = sum over sets containing e of 1 / |C'| are
        deleted first, high-load ones last. beta = inf builds the reverse greedy suffix
        (Theorem 1.3), a finite beta samples Plackett-Luce with weights exp(-beta s / mean s)."""
        idx = {e: k for k, e in enumerate(cand)}
        sets = []
        for _, viol in O.cache[-LOAD_POINTS:]:
            b = broken_kept(M, S, viol)
            if not b:
                continue
            ks = [idx.get(e) for e in b]
            if any(k is None for k in ks):
                continue  # breaks a fixed element, says nothing about this phase
            sets.append(ks)
        if not sets:
            return cand
        load = np.zeros(len(cand))
        for ks in sets:
            load[ks] += 1.0 / len(ks)
        if np.isinf(beta):
            unhit = list(range(len(sets)))
            member = [[] for _ in cand]
            for q, ks in enumerate(sets):
                for k in ks:
                    member[k].append(q)
            hit = np.zeros(len(sets), bool)
            cnt = np.array([len(m) for m in member], float)
            suffix = []
            while not hit.all():
                c = cnt + 0.5 * rng.random(len(cand))  # random tie break
                c[suffix] = -1
                k = int(np.argmax(c))
                if cnt[k] <= 0:
                    break
                suffix.append(k)
                for q in member[k]:
                    if not hit[q]:
                        hit[q] = True
                        for k2 in sets[q]:
                            cnt[k2] -= 1
            rest = [k for k in range(len(cand)) if k not in set(suffix)]
            order = rest + suffix[::-1]  # the first greedy pick goes last
        else:
            key = -beta * load / max(load.mean(), 1e-12) + rng.gumbel(size=len(cand))
            order = list(np.argsort(-key))
        return [cand[k] for k in order]

    def retightened(B):
        T = B.copy()
        T.int = M.is_int.copy()
        T.lb[M.is_int] = False  # applied automatically with integrality, not counted
        T.ub[M.is_int] = False
        return T

    def row_back(B):
        """ties.md Q4, mod008inf. The minimum IIS (323) has one row more than deletion keeps
        (5), and with it two whole columns can go. For each deleted row r, start from the best
        answer with all integralities back plus r, and run only the column phases."""
        nonlocal good
        rows = np.flatnonzero(~B.row)
        np.random.default_rng(7).shuffle(rows)
        # single rows, then all deleted rows at once when there are few (mod008inf's second
        # optimum keeps all 7 rows and frees 3 columns, a single row back gives only 324)
        adds = [[int(r)] for r in rows] + ([rows.tolist()] if 1 < len(rows) <= 20 else [])
        log(f"row-back pass, {len(adds)} additions over {len(rows)} deleted rows")
        for add in adds:
            if remaining() < 60:
                break
            r = add[0] if len(add) == 1 else -1
            T = retightened(best["S"])
            T.row[add] = True
            S3, v3 = extract(5000 + len(add) * 997 + int(r), time.time() + min(remaining() / 4, 60.0), T,
                             phases=("free", "int", "ub", "lb"))
            if S3 is None:
                continue
            n3 = len(kept_elements(S3, M))
            if (v3 == "INF", -n3) > (best["v"] == "INF", -best["size"]):
                log(f"row-back with rows {add[:5]} gives {n3} (best {best['size']})")
                good3 = certify(S3, deadline)
                best["S"], best["size"], best["v"], good = S3, n3, v3, good3
                sizes.append(n3)
                write_atomic(out, to_json(M, S3, good3))

    def parity_start():
        """Signed parity certificate (gaps.md Q2, Q3, iis/parity.py), checked by the oracle and
        the judge vote before use. enlight11 96 and neos-807454 41 in about 0.1 s."""
        try:
            import parity
            eq = parity.applicable(M)
            if eq is None:
                return None
            A = M.A[eq].toarray().astype(np.int64)
            b = np.round(M.rhs[eq]).astype(np.int64)
            cands = parity.candidates(A, b, eq, log=log)
        except Exception as ex:
            log(f"parity search failed {type(ex).__name__}: {ex}")
            return None
        cands = [c for c in cands if M.is_int[c[2]].all()]  # a continuous column cannot keep integrality
        for size, rows, ints in cands[:3]:
            T = State(M)
            T.row[:] = False
            T.row[rows] = True
            T.int[:] = False
            T.int[ints] = True
            T.lb[:] = False
            T.ub[:] = False
            lft = remaining()
            if lft < 30:
                return None
            st = O.test(T, min(60.0, 0.1 * lft))
            vote = judge_vote(M, T, min(120.0, 0.15 * lft))[0] if st == "INF" else "-"
            log(f"parity candidate {size} ({len(rows)} rows, {len(ints)} int), test {st}, vote {vote}")
            if st == "INF" and vote == "INF":
                return T
        return None

    def extract(seed: int, run_deadline: float, start: State | None = None, allow_restart: bool = False,
                phases: tuple | None = None):
        """One full extraction, from the whole model or from start (a known infeasible State).
        Returns a verified infeasible State."""
        rng = np.random.default_rng(seed)
        alt = PORTFOLIO and seed % 4 >= 2
        ctx = {"S": start.copy() if start is not None else State(M)}
        necessary: dict = {}
        history: list = []
        last_write = [0.0]

        phase_end = [math.inf]  # end of the current phase's time budget

        def left():
            return min(remaining(), run_deadline - time.time(), phase_end[0] - time.time())

        removals: list = []  # (time, elements removed) in the current phase
        phase_t0 = [math.inf]

        ext_events = [0, time.time()]  # INF answers and start of this extraction, for the rate rule

        def stalled():
            if STALL_RULE == "rate":
                return stalled_rate()
            return stalled_fixed()

        def stalled_rate():
            """consist.md Q3, marginal value rule. Leave a phase when its rate of INF answers is
            below the extraction's average rate. The window is W = 19 / average rate (a Poisson
            test at about 10% errors) and the phase is cut at 13 or fewer INF answers in W. No
            fixed seconds, before any INF answer the extraction falls back to the fixed rule."""
            now = time.time()
            ev, t0x = ext_events
            if ev < 4:
                return stalled_fixed()
            lam = ev / max(1.0, now - t0x)
            W = 19.0 / lam
            if now - phase_t0[0] < W:
                return False
            return sum(1 for t, _ in removals if t > now - W) <= 13

        def stalled_fixed():
            """A phase stalls when it ran at least STALL_WIN s and removed fewer than STALL_MIN
            elements in the last STALL_WIN s (dingo slow region about 4 per 30 s, productive
            phases hundreds, dives about 85 per 30 s late in its row phase)."""
            now = time.time()
            if now - phase_t0[0] < STALL_WIN:
                return False
            return sum(n for t, n in removals if t > now - STALL_WIN) < STALL_MIN

        def out_of_time():
            # the phase budget ran out but the run has time, so move on to the next phase
            if min(remaining(), run_deadline - time.time()) > 0:
                raise PhaseOver
            raise Deadline

        def checkpoint(force=False):
            # only the first extraction streams to disk, later ones only write if they win
            if best["S"] is None and (force or time.time() - last_write[0] > 10):
                k = len(kept_elements(ctx["S"], M))
                if k < streamed[0]:  # after a restart, never replace a smaller streamed answer
                    write_atomic(out, to_json(M, ctx["S"], {}))
                    streamed[0] = k
                last_write[0] = time.time()

        def try_remove(group):
            if left() <= 0:
                out_of_time()
            if stalled() and min(remaining(), run_deadline - time.time()) > 0:
                raise PhaseOver
            S = ctx["S"]
            T = S.copy()
            for e in group:
                drop(T, e)
            t1 = time.time()
            st = O.test(T, min(left(), max(5.0, 0.2 * left())))
            if TRACE:
                log(f"try {group[0][0]} x{len(group)} first={group[0][1]} -> {st} in {time.time()-t1:.2f}s")
            if st == "INF" and DEBUG_VERIFY:
                s2 = scip_status(M, T, INF_TOL, 60.0)
                if s2 != "INF":
                    log(f"DISAGREE highs=INF scip={s2} size={len(group)}")
            if st == "INF":
                for e in group:
                    drop(S, e)
                history.append(list(group))
                removals.append((time.time(), len(group)))
                ext_events[0] += 1
                checkpoint()
                return True
            if st == "FEAS" and len(group) == 1:
                necessary[group[0]] = True
            return False

        def par_filter(cand, k0):
            """Parallel deletion over cand, starting with groups of size k0.

            Groups are tested concurrently against the current S. A fresh INF drops the group,
            an INF that arrives after S changed goes to a speculative group tried later as one,
            a failed group is split in two and requeued in front, a failed single element is
            necessary (FEAS) or kept (UNK). Raises Deadline when out of time."""
            from collections import deque
            P = get_pool()
            k = max(1, k0)
            pending = deque(cand[i:i + k] for i in range(0, len(cand), k))
            inflight = []  # (async result, group, version)
            spec: list = []
            version = [0]

            def kept(e):
                return getattr(ctx["S"], e[0])[e[1]] and e not in necessary

            took: list = []  # durations of decisive (INF or FEAS) answers
            grp = {"n": 0, "inf": 0}
            bigm: dict = {}  # group tests answered, and how many removed their group
            recs: dict = {}  # size bucket -> list of (duration, answer) of decided group tests

            def bigm_stats(T):
                """gaps.md Q1(b) conjecture, tests are slow when big-M links x <= U z are kept
                without a cap row on x. Logs uncapped links and general-integer integralities."""
                if not TRACE:
                    return ""
                if "links" not in bigm:
                    A, nz = M.A, np.diff(M.A.indptr)
                    links, caps = [], {}
                    for i in np.flatnonzero(nz == 2):
                        c = A.indices[A.indptr[i]:A.indptr[i + 1]]
                        v = A.data[A.indptr[i]:A.indptr[i + 1]]
                        if np.abs(v).max() > 10 and (v == 1).any():
                            links.append((i, int(c[v == 1][0])))
                        else:
                            for j in c:
                                caps.setdefault(int(j), []).append(i)
                    bigm["links"], bigm["caps"] = links, caps
                    bigm["gen"] = M.is_int & ~((M.lb == 0) & (M.ub == 1))
                unc = sum(1 for i, x in bigm["links"] if T.row[i] and not any(T.row[r] for r in bigm["caps"].get(x, ())))
                return f" uncapped={unc} genint={int((T.int & bigm['gen']).sum())}"

            def bucket(n):
                return max(0, int(n).bit_length() - 1)

            def cap_for(n):
                """Stopping rule of guidance.md Proposition 2.5. Continue a group test of size n
                at age c while the remaining time of past tests of the same size that ran past c
                is below the INF count among them times the cost of removing a split INF group."""
                b = bucket(n)
                r = recs.get(b, [])
                if len(r) < 5:
                    return None  # too little evidence, never cut
                inf_half = [t for t, a in recs.get(b - 1, []) if a == "INF"] or [t / 2 for t, a in r if a == "INF"]
                if not inf_half:
                    # no INF seen at this size or the next one down, so the cost of a removal
                    # is unknown and the rule gives no reason to cut. A 5 s cap here split
                    # slow INF groups on dingo (int phase 393 s against 25 s in v10)
                    return None
                a_split = 2.0 * sum(inf_half) / len(inf_half)
                for c in sorted({t for t, _ in r}):
                    longer = [(t, a) for t, a in r if t > c]
                    n_inf = sum(a == "INF" for _, a in longer)
                    if sum(t - c for t, _ in longer) >= n_inf * a_split:
                        return max(5.0, c)
                return None

            def p_hat():
                """Maximum likelihood p for P(group of size k is INF) = p^k. Searched over
                r = 1 - p on a log grid from 1e-6 to 0.9, in log space so nothing underflows."""
                obs = [(len(g), a) for g, a in grp_obs]
                if len(obs) < 10:
                    return None
                best_p, best_ll = None, -math.inf
                for r in np.logspace(-6, math.log10(0.9), 240):
                    lp = math.log1p(-r)
                    ll = 0.0
                    for kk, a in obs:
                        x = kk * lp  # log of p^k
                        ll += x if a == "INF" else math.log(max(1e-300, -math.expm1(x)))
                    if ll > best_ll:
                        best_p, best_ll = 1.0 - r, ll
                return best_p

            grp_obs: list = []  # (group, answer) of fresh top-level group tests, for p_hat
            twin: dict = {}  # id of a left half -> its right half
            halves: set = set()  # ids of groups that are halves of a failed group
            deduced = [0]
            mode = {"single": False}

            def submit(group):
                T = ctx["S"].copy()
                for e in group:
                    drop(T, e)
                tl = min(left(), max(5.0, 0.2 * left()))
                if len(group) > 1:
                    c = cap_for(len(group))
                    if c is not None:
                        tl = min(tl, c)
                inflight.append((P.apply_async(_w_test, (_pack(T), tl, O.judge)), group, version[0],
                                 time.time()))
                if TRACE:
                    log(f"submit x{len(group)} {group[0]} cap={tl:.1f}s{bigm_stats(T)}")

            try:
                while pending or inflight or spec:
                    if left() <= 0:
                        out_of_time()
                    if stalled() and min(remaining(), run_deadline - time.time()) > 0:
                        raise PhaseOver
                    spec = [e for e in spec if kept(e)]
                    busy_spec = any(isinstance(f[2], tuple) for f in inflight)
                    if spec and not busy_spec and len(inflight) < nwork:
                        submit(spec)
                        inflight[-1] = (inflight[-1][0], inflight[-1][1], ("spec", version[0]), inflight[-1][3])
                        spec = []
                    while pending and len(inflight) < nwork:
                        g = [e for e in pending.popleft() if kept(e)]
                        if not g:
                            continue
                        if len(g) == 1 and O.cached_witness(ctx["S"], g[0]) is not None:
                            necessary[g[0]] = True
                            continue
                        submit(g)
                    done = [f for f in inflight if f[0].ready()]
                    if not done:
                        if not inflight and not pending and not spec:
                            break
                        time.sleep(0.005)
                        continue
                    for f in done:
                        inflight.remove(f)
                        res, group, tag, t_sub = f
                        is_spec = isinstance(tag, tuple)
                        v = tag[1] if is_spec else tag
                        st, x = res.get()
                        dur = time.time() - t_sub
                        if st in ("INF", "FEAS"):
                            took.append(dur)
                        if len(group) > 1 and not is_spec:
                            grp["n"] += 1
                            grp["inf"] += st == "INF"
                            if st in ("INF", "FEAS"):
                                recs.setdefault(bucket(len(group)), []).append((dur, st))
                                if id(group) not in halves:  # halves of failed groups bias p up (formal.md Q2)
                                    grp_obs.append((group, st))
                            try:
                                ph = p_hat()
                            except Exception as ex:  # an estimate must never stop the filter
                                log(f"p_hat failed {type(ex).__name__}: {ex}")
                                ph = None
                            n_pend = sum(len(g) for g in pending)
                            med = sorted(took)[len(took) // 2] if took else 0.0
                            # Ungar counts tests, not seconds. Singletons only when testing every
                            # pending element alone fits in half the time left (dingo)
                            cheap = n_pend * med / max(1, nwork) < 0.5 * left()
                            if (SINGLE_SWITCH and ph is not None and 1.0 - ph >= 0.38
                                    and not mode["single"] and cheap):
                                # Ungar's bound (guidance.md Fact 2.3), groups cannot beat singletons
                                mode["single"] = True
                                flat = [e for g in pending for e in g]
                                pending.clear()
                                pending.extend([e] for e in flat)
                                log(f"group tests switched off, estimated necessary share {1 - ph:.2f}")
                        if x is not None:
                            O.add_point(x)
                        fresh = v == version[0]
                        if st == "INF":
                            # S minus the parent was feasible on a superset of the current S, so
                            # it stays feasible, and with L gone the twin must hold a necessary
                            # element. Split it, or mark it necessary, without a test
                            Rr = twin.pop(id(group), None)
                            if Rr is not None and any(g is Rr for g in pending):
                                for q, g in enumerate(pending):
                                    if g is Rr:
                                        del pending[q]
                                        break
                                if len(Rr) == 1:
                                    if fresh:
                                        necessary[Rr[0]] = True
                                    else:
                                        pending.appendleft(Rr)
                                elif fresh:
                                    h2 = len(Rr) // 2
                                    L2, R2 = Rr[:h2], Rr[h2:]
                                    twin[id(L2)] = R2
                                    halves.add(id(L2)); halves.add(id(R2))
                                    pending.appendleft(R2)
                                    pending.appendleft(L2)
                                else:
                                    pending.appendleft(Rr)
                                deduced[0] += fresh
                        if st == "INF" and fresh:
                            live = [e for e in group if getattr(ctx["S"], e[0])[e[1]]]
                            for e in live:
                                drop(ctx["S"], e)
                            if live:
                                history.append(live)
                                removals.append((time.time(), len(live)))
                                ext_events[0] += 1
                                version[0] += 1
                                checkpoint()
                        elif st == "INF":
                            spec.extend(group)  # S changed meanwhile, try them together later
                        elif len(group) == 1:
                            if st == "FEAS":
                                necessary[group[0]] = True
                        elif mode["single"]:
                            pending.extendleft([e] for e in reversed(group))
                        else:  # split and retry the halves first
                            h = len(group) // 2
                            L, Rr = group[:h], group[h:]
                            twin[id(L)] = Rr  # if L comes back INF, Rr must fail (formal.md Q2)
                            halves.add(id(L)); halves.add(id(Rr))
                            pending.appendleft(Rr)
                            pending.appendleft(L)
                        if TRACE:
                            log(f"par x{len(group)} {group[0]} -> {st} stale={not fresh} spec={is_spec} "
                                f"took={dur:.2f}s inflight={len(inflight)} pending={sum(len(g) for g in pending)}")
            finally:
                if deduced[0]:
                    log(f"par_filter deduced {deduced[0]} failed halves without a test")
                if inflight:  # abandon running tests, restart the pool so stale work stops
                    P.terminate()
                    pool["p"] = None

        def replace(T):
            S = ctx["S"]
            removed = [e for e in kept_elements(S, M) if not getattr(T, e[0])[e[1]]]
            ctx["S"] = T
            history.append(removed)
            checkpoint(force=True)

        try:
            S = ctx["S"]
            # stage 1, relax all integrality at once if the LP relaxation is infeasible
            if start is not None:
                pass  # start is already small, go straight to the deletion filter
            elif S.int.any():
                ints = [("int", int(j)) for j in np.flatnonzero(S.int)]
                # odd reruns keep integrality, to reach mixed IISs
                if seed % 2 == 0 and try_remove(ints):
                    log("LP relaxation infeasible, all integrality relaxed")
                elif GEN_RELAX:
                    # general (non-binary) integers only. In the neos-3426xxx family good answers
                    # keep no general-integer integrality and bad ones keep about 1000, which
                    # makes every later test a hard MIP (the dingo slow region)
                    # gaps.md Q1(a) and Q5 rank 1, free the whole variable (int, lb and ub), which
                    # presolve can substitute out, where int alone leaves hard [0, U] columns
                    kind = "int" if alt else "free"  # v26 style (int only) on alternate reruns
                    gen = [(kind, e[1]) for e in ints if not (M.lb[e[1]] == 0 and M.ub[e[1]] == 1)]
                    if gen and len(gen) < len(ints) and try_remove(gen):
                        log(f"all {len(gen)} general integers {'relaxed' if alt else 'freed'} in one test")
            # stage 1b, LP relaxation infeasible, jump to HiGHS's LP IIS (first extraction only)
            if not ctx["S"].int.any() and LP_IIS and seed == 0 and start is None:
                T = O.lp_iis(ctx["S"], min(left(), 0.3 * left()))
                if T is not None:
                    st = O.test(T, min(left(), 60.0))
                    log(f"LP IIS has {len(kept_elements(T, M))} elements, own test {st}")
                    if st == "INF":
                        replace(T)
            # stage 1c, pure-integer models with integral data, CP-SAT core-guided row filter
            used_cp = False
            S = ctx["S"]
            if CPSAT and S.int.any() and left() > 0 and start is None:
                import cpcore
                if (seed % 3 != 2) and cpcore.applicable(M, S):  # every third rerun goes without CP-SAT
                    def on_shrink(C):
                        keep = np.zeros(M.m, bool)
                        keep[C] = True
                        S2 = ctx["S"]
                        removed = [("row", int(i)) for i in np.flatnonzero(S2.row & ~keep)]
                        if removed:
                            S2.row &= keep
                            history.append(removed)
                            checkpoint()
                    rows = np.flatnonzero(S.row)
                    rows = rows[rng.permutation(len(rows))] if seed else rows
                    C, pts = cpcore.run_in_subprocess(M, rows.tolist(), threads, seed, CP_SHARE * left(), log)
                    for x in pts:
                        O.add_point(np.asarray(x, dtype=float))
                    if C is not None and O.test(_rows_state(ctx["S"], C), min(left(), 60.0)) != "FEAS":
                        on_shrink(C)
                        used_cp = True
                    elif C is not None:
                        log("cpsat core rejected, a point satisfies it")
            # stage 1d, large models, witness-guided additive phase
            S = ctx["S"]
            big = S.row.sum() > ADD_MIN_ROWS
            use_add = big if seed == 0 else (S.row.sum() > 100 and (seed % 2 == 1) != big)
            if not used_cp and use_add and left() > 0 and start is None:
                T = S.copy()
                T.row[:] = False
                t_add = time.time()
                steps = 0
                scale = 1.0 + abs(M.A).max(axis=1).toarray().ravel()
                jitter = 1.0 + 0.5 * rng.random(M.m) if seed else np.ones(M.m)
                st = "UNK"
                while left() > 0:
                    st = O.test(T, min(left(), max(5.0, 0.1 * left())))
                    steps += 1
                    if st != "FEAS":
                        break
                    x = O.last
                    act = M.A @ x
                    gap = np.maximum(np.where(M.is_le, act - M.rhs, -np.inf),
                                     np.where(M.is_ge, M.rhs - act, -np.inf))
                    cand = np.flatnonzero(S.row & ~T.row & (gap > TOL))
                    if len(cand) == 0:
                        st = "UNK"
                        break
                    nadd = max(1, int(T.row.sum()) // 20)
                    pick = cand[np.argsort(-(gap[cand] / scale[cand] * jitter[cand]))[:nadd]]
                    T.row[pick] = True
                log(f"additive phase {st} with {int(T.row.sum())} rows after {steps} tests"
                    f" in {time.time()-t_add:.1f}s")
                if st == "INF":
                    replace(T)
            # odd reruns from the whole model keep integrality. If the LP relaxation is infeasible,
            # find the rows of an LP IIS so the row phase can try them first
            first_rows: set = set()
            if seed % 2 == 1 and start is None and ctx["S"].int.any() and left() > 0:
                R = ctx["S"].copy()
                R.int[:] = False
                if O._solve(R, True, INF_TOL, min(left(), 30.0))[0] == "INF":
                    T = O.lp_iis(R, min(left(), 0.1 * left()))
                    if T is not None:
                        first_rows = set(np.flatnonzero(T.row).tolist())
                        log(f"dual-first order, {len(first_rows)} LP IIS rows tried first")
            # stage 2, deletion filter with dynamic batches. Each phase gets a share of the time
            # left when it starts, so one phase that runs into hard tests cannot starve the
            # rest (dingo, tests slowed from about 70 to 1 answer per second in the row or lb
            # phase while the ub phase alone removes about a third of the elements). Untested
            # elements stay kept, which is always sound, and a second pass retries cut phases
            share = {"row": PHASE_SHARE[0], "int": PHASE_SHARE[1], "lb": PHASE_SHARE[2], "ub": 1.0}
            # free whole variables before integrality alone (enlight11, 106 x integralities that
            # go only with their bounds), and ub before lb (gaps.md Q1(d), on dingo ub removed
            # 1104 in 1.4 s against 495 in 15 s for lb)
            share["free"] = share["int"]
            order = phases if phases is not None else (PHASES_ALT if alt else PHASES)
            plan = [(ph, share[ph]) for ph in order]
            cut: list = []
            q = 0
            while q < len(plan):
                phase, frac = plan[q]
                q += 1
                phase_end[0] = time.time() + frac * min(remaining(), run_deadline - time.time())
                phase_t0[0] = time.time()
                removals.clear()
                try:
                    if phase in ("free", "int"):
                        # a variable in no kept row is separable from the rest, its integrality and
                        # bounds can go without a test (S minus them is infeasible iff S is)
                        S = ctx["S"]
                        used = np.zeros(M.n, bool)
                        used[M.A[np.flatnonzero(S.row)].indices] = True
                        # unless the variable's own domain is empty, then it is an IIS by itself
                        with np.errstate(invalid="ignore"):
                            ok_dom = (M.lb <= M.ub) & (~M.is_int | (np.ceil(M.lb - TOL) <= np.floor(M.ub + TOL)))
                        loose = ~used & ok_dom & (S.int | S.lb | S.ub)
                        if loose.any():
                            gone = ([("int", int(j)) for j in np.flatnonzero(loose & S.int)]
                                    + [("lb", int(j)) for j in np.flatnonzero(loose & S.lb)]
                                    + [("ub", int(j)) for j in np.flatnonzero(loose & S.ub)])
                            for e in gone:
                                drop(S, e)
                            history.append(gone)
                            log(f"dropped {len(gone)} elements of {int(loose.sum())} variables in no kept row")
                    if phase == "free":
                        cand = [("free", int(j)) for j in np.flatnonzero(ctx["S"].int)]
                    else:
                        cand = [e for e in kept_elements(ctx["S"], M) if e[0] == phase]
                    if seed:
                        cand = [cand[q] for q in rng.permutation(len(cand))]
                        beta = LOAD_BETAS[seed % len(LOAD_BETAS)] if LOAD_ORDER else 0.0
                        if beta and phase != "free" and len(cand) > 1:
                            cand = load_order(ctx["S"], cand, beta, rng)
                    if phase == "row" and first_rows:
                        # dual-first order (guidance.md 3.2), rows behind LP infeasibility go first so
                        # the rest of the deletion runs where only integrality makes S infeasible
                        cand = [e for e in cand if e[1] in first_rows] + [e for e in cand if e[1] not in first_rows]
                    k = max(1, len(cand) // 8)
                    i = 0
                    while i < len(cand):
                        S = ctx["S"]
                        group = [e for e in cand[i:i + k] if getattr(S, e[0])[e[1]] and e not in necessary]
                        if not group:
                            i += k
                            continue
                        if len(group) == 1 and O.cached_witness(S, group[0]) is not None:
                            necessary[group[0]] = True
                            i += 1
                            continue
                        if nwork > 1 and len(cand) - i >= 2 * nwork:
                            # parallel from here on, groups small enough to keep every worker busy
                            par_filter(cand[i:], max(1, min(k, (len(cand) - i) // (2 * nwork))))
                            break
                        if try_remove(group):
                            i += k
                            k = min(2 * k, max(1, len(cand)))
                        elif k > 1:
                            k = max(1, k // 4)
                        else:
                            i += 1
                    log(f"phase {phase} done, kept {len(kept_elements(ctx['S'], M))}, calls {O.calls}")
                except PhaseOver:
                    if (allow_restart and phase == "row" and q == 1
                            and time.time() - T0 < RESTART_BEFORE * limit):
                        # formal.md Q3, the run sits in a slow region where every test is hard.
                        # Good runs finish all phases in about 200 s on dingo, so a fresh order
                        # beats grinding on. The streamed answer on disk stays valid meanwhile
                        log(f"row phase stalled at {time.time() - T0:.0f}s with "
                            f"{len(kept_elements(ctx['S'], M))} kept, restarting with a new order")
                        raise Restart
                    cut.append(phase)
                    log(f"phase {phase} stalled or budget spent, kept {len(kept_elements(ctx['S'], M))}, moving on")
                finally:
                    phase_end[0] = math.inf
                    phase_t0[0] = math.inf
                if q == len(order) and cut:
                    # second pass over the cut phases with the time left, the last one gets all
                    plan += [(ph, 1.0 if i == len(cut) - 1 else 0.5) for i, ph in enumerate(cut)]
        except Deadline:
            log("deadline during filtering")
            if best["S"] is not None and not O.judge:
                return None, None  # an unfinished improvement run is useless

        # second opinion, if SCIP finds S feasible (or fails fast), undo removals until it does not
        S = ctx["S"]
        vstat = "UNK"
        hard_left = T0 + limit - 10.0 - time.time()
        if VERIFY and history and hard_left > 5:
            budget = min(hard_left / 3, 300.0)
            st, quick = judge_vote(M, S, budget)
            vstat = st
            log(f"final verify {st} quick={quick}")
            if st in ("FEAS", "UNK"):
                if best["S"] is not None and not O.judge:
                    return None, None
                def state_after(p):
                    T = start.copy() if start is not None else State(M)
                    for g in history[:p]:
                        for e in g:
                            drop(T, e)
                    return T
                lo, hi = 0, len(history)
                while hi - lo > 1 and time.time() < T0 + limit - 15.0:
                    mid = (lo + hi) // 2
                    lft = T0 + limit - 15.0 - time.time()
                    if judge_vote(M, state_after(mid), max(2.0, lft / 4))[0] == "INF":  # UNK is not INF
                        lo = mid
                    else:
                        hi = mid
                if lo == 0 and st == "UNK":
                    # nothing smaller verifies, an undecided S is no worse than an undecided model,
                    # unless the whole model itself is decidable
                    lft = T0 + limit - 12.0 - time.time()
                    whole = judge_vote(M, State(M), max(2.0, lft / 2))[0] if lft > 4 else "UNK"
                    S = State(M) if whole == "INF" else S
                    vstat = whole if whole == "INF" else "UNK"
                else:
                    S = state_after(lo)
                    vstat = "INF" if lo > 0 else "UNK"
                log(f"backtracked to {lo} of {len(history)} removal steps, kept {len(kept_elements(S, M))}")
        # free size cut (soundness.md Corollary 1a)
        swap = np.flatnonzero(M.is_int & ~S.int & S.lb & S.ub & np.isfinite(M.lb) & np.isfinite(M.ub))
        if len(swap):
            # sound in exact arithmetic, but the judge works with tolerances and once accepted a
            # point for the swapped subsystem (osun in v10b), so the swap is verified on its own
            T = S.copy()
            T.int[swap] = True
            lft = T0 + limit - 8.0 - time.time()
            sv = judge_vote(M, T, max(1.0, min(30.0, lft / 3)))[0] if lft > 3 and vstat == "INF" else "UNK"
            if sv == "INF":
                S = T
                log(f"kept integrality instead of both bounds for {len(swap)} variables, size -{len(swap)}")
            else:
                log(f"integrality swap of {len(swap)} variables not verified ({sv}), kept the bounds")
        return S, vstat

    polish_cands: list = []

    def polish(S, good):
        """consist.md Fact 4.1. A certificate test is a deletion test, so an element whose
        certificate test came back INF may be removable. Retest at the deletion tolerance, drop
        on INF, and keep the result only if the judge vote still says INF. Certificates already
        held stay valid for a subset."""
        cands = [e for e in dict.fromkeys(polish_cands) if e not in good]
        polish_cands.clear()
        if not cands or remaining() < 30:
            return S, good
        T = S.copy()
        removed = 0
        for e in cands:
            if remaining() < 20:
                break
            U = T.copy()
            drop(U, e)
            if O.test(U, min(60.0, 0.1 * remaining())) == "INF":
                T = U
                removed += 1
        if not removed:
            return S, good
        v = judge_vote(M, T, min(120.0, 0.1 * remaining()))[0]
        log(f"polish removed {removed} of {len(cands)} elements whose certificate test was INF, vote {v}")
        if v != "INF":
            return S, good
        kept = set(kept_elements(T, M))
        return T, valid_certs(M, T, {e: x for e, x in good.items() if e in kept})

    def cached_gamma(S):
        """Share of S certified by cached points, the cheap gamma of consist.md Fact 4.2."""
        kept = kept_elements(S, M)
        if not kept or len(kept) > 20000:
            return 0.0
        return sum(O.cached_witness(S, e) is not None for e in kept) / len(kept)

    def certify(S, hard_stop: float, write: bool = False):
        certs = {}
        kept = kept_elements(S, M)
        for e in kept:
            if time.time() > hard_stop:
                break
            x = O.cached_witness(S, e)
            if x is not None:
                certs[e] = x
        if write:  # stored-point certificates go to disk before any further solving
            write_atomic(out, to_json(M, S, valid_certs(M, S, certs)))
        todo = [e for e in kept if e not in certs]
        P = get_pool() if len(todo) >= 2 * nwork else None
        if P is None:
            for e in todo:
                if remaining() <= 0 or time.time() > hard_stop:
                    break
                x = O.certificate(S, e, min(remaining(), 30.0))
                if x is not None:
                    certs[e] = x
        else:
            packed = _pack(S)
            todo = list(reversed(todo))
            inflight = []
            last_w = time.time()
            while (todo or inflight) and remaining() > 0 and time.time() < hard_stop:
                while todo and len(inflight) < nwork:
                    e = todo.pop()
                    if e in certs:
                        continue
                    x = O.cached_witness(S, e)  # a point from another certificate may do
                    if x is not None:
                        certs[e] = x
                        continue
                    tl = min(remaining(), hard_stop - time.time(), 30.0)
                    inflight.append((P.apply_async(_w_cert, (packed, e, max(tl, 1.0))), e))
                done = [f for f in inflight if f[0].ready()]
                if not done:
                    time.sleep(0.005)
                    continue
                for f in done:
                    inflight.remove(f)
                    x = f[0].get()
                    if isinstance(x, str) or x is None:
                        if x == "INF":
                            polish_cands.append(f[1])
                        continue
                    x = snap(M, x)
                    O.add_point(x)
                    e = f[1]
                    b = broken_kept(M, S, violations(M, x, TOL - MARGIN))
                    if b == [e] and O._strict(x, e):
                        certs[e] = x
                if write and time.time() - last_w > 30:
                    write_atomic(out, to_json(M, S, valid_certs(M, S, certs)))
                    last_w = time.time()
            if inflight:
                P.terminate()
                pool["p"] = None
        good = valid_certs(M, S, certs)
        if len(good) < len(certs):
            log(f"dropped {len(certs) - len(good)} certificates the checker arithmetic rejects")
        return good

    # first extraction, written as soon as it exists, then certified
    t_first = time.time()
    pstart = parity_start() if PARITY else None
    # leave the judge vote enough time on big models, it was starved on maritime-jg3d9
    try:
        S, vstat = extract(0, deadline - min(0.08 * limit, 240.0), pstart, allow_restart=pstart is None)
        if (pstart is not None and vstat != "INF"
                and len(kept_elements(S, M)) == len(kept_elements(pstart, M))):
            # nothing was removed from the parity start, so the final vote was skipped, but the
            # start itself was voted INF. Without this the judge-mode re-extraction replaced
            # enlight11's 96 with 193 (v29)
            vstat = "INF"
    except Restart:
        if pool["p"] is not None:  # drop workers still busy with tests of the stalled run
            pool["p"].terminate()
            pool["p"] = None
        S, vstat = extract(2, deadline - min(0.08 * limit, 240.0))
    t_first = time.time() - t_first
    best["S"], best["size"], best["v"] = S, len(kept_elements(S, M)), vstat
    write_atomic(out, to_json(M, S, {}))
    good = certify(S, T0 + limit - 8.0, write=True)
    write_atomic(out, to_json(M, S, good))
    if POLISH and vstat == "INF":
        S, good = polish(S, good)
        best["S"], best["size"] = S, len(kept_elements(S, M))
        write_atomic(out, to_json(M, S, good))
    log(f"extraction 0 kept={best['size']} certs={len(good)} in {t_first:.1f}s calls={O.calls}")

    # judge mode, when the second opinion could not confirm our answer the model is numerically
    # hard (osun, otra), so extract again with the checker's own backends as the oracle
    if vstat != "INF" and remaining() > 60:
        O.judge = True
        log("judge mode on, extracting again with the checker backends as oracle")
        tj = time.time()
        S2, v2 = extract(0, deadline - min(0.08 * limit, 240.0))
        if S2 is not None:
            n2 = len(kept_elements(S2, M))
            log(f"judge extraction kept={n2} verify={v2} in {time.time() - tj:.1f}s")
            if (v2 == "INF", -n2) > (best["v"] == "INF", -best["size"]):
                good = certify(S2, T0 + limit - 8.0)
                best["S"], best["size"], best["v"] = S2, n2, v2
                write_atomic(out, to_json(M, S2, good))

    # improvement, rerun with shuffled orders while time allows, keep the smallest verified answer
    seed = 0
    stale = 0
    sizes = [best["size"]]  # sizes of finished extractions, for the rerun value estimate

    def rerun_value():
        """Expected size gain of one more rerun, guidance.md Lemma 5.3, sizes taken as normal."""
        mu = sum(sizes) / len(sizes)
        sd = (sum((x - mu) ** 2 for x in sizes) / (len(sizes) - 1)) ** 0.5 if len(sizes) > 1 else 0.1 * mu
        sd = max(sd, 0.02 * mu, 0.5)
        z = (best["size"] - mu) / sd
        Phi = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
        phi = math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)
        return sd * (z * Phi + phi)

    # rerun while time allows and the expected gain is at least half an element. The stale count
    # stays as a backstop against long runs of unfinished reruns
    unfinished = 0

    def want_rerun():
        # formal.md Q4(a), when the best answer is fully certified the extra time has no other
        # use, and rerunning until the deadline is optimal for any size distribution (karun
        # stopped at 25 s of 600 s with 135 while 73 has about 1 in 9 chance per rerun)
        if len(good) >= best["size"]:
            return True
        return stale < 3 * IMPROVE_STALE and (len(sizes) < 3 or rerun_value() >= 0.5)

    # the gate on t_first is capped, at 3600 s stein45inf's first extraction took 1070 s and the
    # uncapped gate (3 x 1070 s left) blocked every rerun, 242 against 221 at 600 s. Reruns have
    # their own deadline (half the remaining time), so a long first pass needs no bigger gate
    t_rr0 = time.time()  # start of the reruns, for the mean rerun time
    while IMPROVE and remaining() > max(30.0, min(3.0 * t_first, GATE_CAP)) and unfinished < 3 * IMPROVE_STALE and want_rerun():
        seed += 1
        t1 = time.time()
        # odd reruns keep integrality and search mixed IISs, they need more time than the LP route
        span = max(60.0, 4.0 * t_first) if seed % 2 == 0 else max(120.0, 4.0 * t_first, 0.3 * remaining())
        B = best["S"]
        start = None
        if seed == 1 and FARKAS and M.A.nnz < 300000 and remaining() > 120:
            # gaps.md Q4, reweighted l1 on the Farkas system gives small LP IISs (stargod 173 in
            # 0.7 s where row deletion keeps 184). Start rerun 1 from it with integrality on its
            # variables, so the extraction can go below the LP IIS
            try:
                import farkas
                fc = farkas.candidates(M, log=log, time_limit=min(60.0, 0.05 * remaining()))
            except Exception as ex:
                fc = []
                log(f"farkas search failed {type(ex).__name__}: {ex}")
            if fc and fc[0][0] < best["size"] + 10:
                size_f, rows_f, lbs_f, ubs_f = fc[0]
                F = State(M)
                F.row[:] = False
                F.row[rows_f] = True
                F.int[:] = False
                F.lb[:] = False
                F.lb[lbs_f] = True
                F.ub[:] = False
                F.ub[ubs_f] = True
                if O.test(F, min(60.0, 0.1 * remaining())) == "INF":
                    B = F
                    log(f"rerun 1 base is the Farkas LP IIS of size {size_f} (best {best['size']})")
        if seed == 1 and B is not None and not B.int.any() and M.is_int.any():
            # the best answer is an LP IIS. Give back integrality to the integer variables in its
            # rows: still infeasible, and with integrality some rows may become unnecessary,
            # which reaches mixed IISs smaller than any LP IIS (stargod)
            start = B.copy()
            used = np.zeros(M.n, bool)
            used[M.A[np.flatnonzero(B.row)].indices] = True
            start.int = M.is_int & used
            log(f"rerun 1 starts from the LP IIS with integrality on {int(start.int.sum())} variables")
        if (RETIGHTEN and start is None and seed >= 3 and seed % 4 == 3 and B is not None
                and (M.is_int & ~B.int).any()):
            # ties.md Q2, give the best answer back every integrality (their bounds come with it)
            # and delete again, rows first. With all ints kept more rows go (stein45inf 192 to
            # 185 rows plus ints, then 167 after the int phase)
            start = retightened(B)
            log(f"rerun {seed} starts from the best answer with all {int(start.int.sum())} integralities back")
        if IHS and seed >= IHS_SEED and (seed & (seed - 1)) == 0 and B is not None and remaining() > 120:
            # doubling slices (consist.md Q2(c)), exact mode runs at reruns 2, 4, 8, 16 ... with a
            # slice of seed x the mean rerun time, so it gets about half the time while it runs
            # and reruns keep the rest. The cache keeps every point, so each slice resumes
            d = (time.time() - t_rr0) / max(1, seed - 1)
            if exact_mode(B, min(IHS_SHARE * remaining(), max(60.0, seed * d))):
                break  # the best answer is proved minimum, nothing left to gain
            continue
        if ROW_BACK and seed == 4 and B is not None and M.m <= ROW_BACK_MAX and M.is_int.any():
            row_back(B)
            continue
        S2, v2 = extract(seed, time.time() + min(remaining() / 2, span), start)
        if S2 is None:
            log(f"extraction {seed} unfinished or not verified")
            stale += 1
            unfinished += 1
            continue
        n2 = len(kept_elements(S2, M))
        log(f"extraction {seed} kept={n2} verify={v2} in {time.time()-t1:.1f}s (best {best['size']} {best['v']})")
        # a subsystem the second solver proves infeasible beats one it cannot decide, then smaller wins
        if SCORE_SELECT and v2 == "INF" and best["v"] == "INF":
            # consist.md Fact 4.2, the score is about (1 + gamma) / size, not 1 / size
            g2 = cached_gamma(S2)
            g1 = len(good) / max(1, best["size"])
            better = (1 + g2) / n2 > (1 + g1) / best["size"] + 1e-12 and n2 <= best["size"] * 1.5
        else:
            better = (v2 == "INF", -n2) > (best["v"] == "INF", -best["size"])
        stale = 0 if better else stale + 1
        sizes.append(n2)
        if better:
            good2 = certify(S2, deadline)
            if POLISH and v2 == "INF":
                S2, good2 = polish(S2, good2)
                n2 = len(kept_elements(S2, M))
            if not (SCORE_SELECT and v2 == "INF" and best["v"] == "INF") or \
                    (1 + len(good2) / n2) / n2 > (1 + len(good) / max(1, best["size"])) / best["size"]:
                best["S"], best["size"], best["v"], good = S2, n2, v2, good2
                write_atomic(out, to_json(M, S2, good2))
    log(f"done kept={best['size']} certs={len(good)} rounds={seed} calls={O.calls}")
    dump = os.environ.get("IIS_DUMP")
    if dump:  # witness masks and the final answer, for the offline lower bound (guidance.md 1)
        try:
            pts = O.cache
            def stack(k):
                return np.packbits(np.array([v[k] for _, v in pts], bool), axis=1) if pts else np.zeros((0, 0), np.uint8)
            B = best["S"]
            np.savez_compressed(os.path.join(dump, Path(out).stem + ".witness.npz"),
                                vr=stack(0), vl=stack(1), vu=stack(2), vi=stack(3), m=M.m, n=M.n,
                                row=B.row, lb=B.lb, ub=B.ub, int=B.int, is_int=M.is_int)
            log(f"dumped {len(pts)} witness masks")
        except Exception as ex:
            log(f"witness dump failed {type(ex).__name__}: {ex}")
    if pool["p"] is not None:
        pool["p"].terminate()


def supervise(inst: str, out: str) -> int:
    """Run the solver as a child in its own process group and kill the whole group shortly
    before the limit. A long C-level solve can hold the interpreter lock, which keeps the
    child's own watchdog from firing, so only an outside process can guarantee the deadline.
    The answer on disk is always complete because every write is atomic."""
    import subprocess
    limit = float(os.environ.get("MIPCC_TIME_LIMIT", "3600"))
    if not os.path.exists(out):
        write_atomic(out, {})
    env = dict(os.environ, IIS_CHILD="1", IIS_T0=repr(T0),
               PYTHONPATH=os.pathsep.join([str(HERE)] + [x for x in [os.environ.get("PYTHONPATH")] if x]))
    # run by module name, so it also works when the code is a zip archive
    p = subprocess.Popen([sys.executable, "-m", "solver", inst, out], env=env,
                         start_new_session=True)

    def kill_group(*_):
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            pass
    signal.signal(signal.SIGTERM, lambda *a: (kill_group(), os._exit(0)))
    try:
        p.wait(timeout=max(1.0, T0 + limit - 2.0 - time.time()))
    except subprocess.TimeoutExpired:
        print(f"[{time.time() - T0:8.2f}s] supervisor killed the solver at the deadline", file=sys.stderr)
    kill_group()  # workers too, even after a normal exit
    return 0


if __name__ == "__main__":
    if os.environ.get("IIS_CHILD") != "1" and os.environ.get("IIS_SUPERVISE", "1") == "1":
        try:
            supervise(sys.argv[1], sys.argv[2])
        except Exception:
            import traceback
            traceback.print_exc()
        sys.exit(0)
    try:
        main(sys.argv[1], sys.argv[2])
    except Exception:  # never exit non-zero, the answer already on disk is valid
        import traceback
        traceback.print_exc()
        if not os.path.exists(sys.argv[2]):
            write_atomic(sys.argv[2], {})
    _kill_pools()
    sys.exit(0)
