"""Small LP IIS by reweighted l1 on the Farkas system (notes/theory/gaps.md Q4).

The LP relaxation row_lo <= A x <= row_up, lb <= x <= ub is infeasible iff there are multipliers
p (row lower), q (row upper), s (lb), t (ub), all >= 0, with
    A^T (p - q) + s - t = 0  and  row_lo p - row_up q + lb s - ub t >= 1
(only finite sides take part). The support of such a vector is an infeasible subsystem; a vertex
support is an LP IIS. Minimising a weighted sum of the multipliers and reweighting by
1 / (value + eps) pushes toward small supports. Each candidate is checked by the caller.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp
from scipy.optimize import linprog


def candidates(M, rows=None, iters=12, starts=4, seed=0, theta=1.0, log=print, time_limit=60.0):
    """Returns a list of (size, row indices, lb columns, ub columns), smallest first."""
    import time
    t0 = time.time()
    rng = np.random.default_rng(seed)
    A = M.A.tocsr()
    if rows is not None:
        A = A[rows]
        lo, up = M.row_lo[rows], M.row_up[rows]
        rid = np.asarray(rows)
    else:
        lo, up = M.row_lo, M.row_up
        rid = np.arange(M.m)
    m, n = A.shape
    P = np.flatnonzero(np.isfinite(lo))
    Q = np.flatnonzero(np.isfinite(up))
    S = np.flatnonzero(np.isfinite(M.lb))
    T = np.flatnonzero(np.isfinite(M.ub))
    At = A.T.tocsr()
    blocks = [At[:, P], -At[:, Q], sp.identity(n, format="csr")[:, S], -sp.identity(n, format="csr")[:, T]]
    Aeq = sp.hstack(blocks).tocsr()
    rhs_vec = np.concatenate([lo[P], -up[Q], M.lb[S], -M.ub[T]])
    N = Aeq.shape[1]
    kinds = np.concatenate([np.zeros(len(P)), np.zeros(len(Q)), np.ones(len(S)), 2 * np.ones(len(T))]).astype(int)
    idx = np.concatenate([P, Q, S, T])
    out = []
    for st in range(starts):
        w = np.ones(N) if st == 0 else rng.uniform(0.5, 1.5, N)
        for it in range(iters):
            if time.time() - t0 > time_limit:
                break
            res = linprog(w, A_ub=-rhs_vec[None, :], b_ub=[-theta], A_eq=Aeq, b_eq=np.zeros(n),
                          bounds=(0, None), method="highs")
            if res.status != 0:
                return []  # LP relaxation feasible, or numerical trouble
            v = res.x
            sup = v > 1e-9 * max(1.0, v.max())
            r = np.unique(rid[idx[sup & (kinds == 0)]])
            lbs = np.unique(idx[sup & (kinds == 1)])
            ubs = np.unique(idx[sup & (kinds == 2)])
            out.append((len(r) + len(lbs) + len(ubs), r.tolist(), lbs.tolist(), ubs.tolist()))
            w = 1.0 / (v + 1e-3 * max(1e-9, v.max()))
    if not out:
        return []
    seen, uniq = set(), []
    for c in sorted(out, key=lambda c: c[0]):
        key = (tuple(c[1]), tuple(c[2]), tuple(c[3]))
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    log(f"farkas l1 {len(out)} solves, sizes {[c[0] for c in uniq[:5]]}")
    return uniq
