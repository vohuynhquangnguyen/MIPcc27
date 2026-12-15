"""Signed parity certificates (notes/theory/gaps.md Q2 and Q3).

For equality rows A x = b with integral data, a vector s in {-1, 0, 1} over the rows proves
infeasibility of the subsystem K made of the rows in supp(s) plus integrality of every column j
with s^T A_j != 0, when s^T A_j is even for all j and s^T b is odd: summing the rows with signs s
gives 2 * (integer) = odd. Columns with s^T A_j = 0 cancel and need no element at all, so
|K| = |supp(s)| + #{j : s^T A_j != 0}. Bounds only shrink the set, so they are not needed.

s mod 2 is a codeword of the left null space of A mod 2 with odd inner product with b mod 2. We
enumerate odd codewords (all of them when the null space is small, else a reduced sample), sign
each by local search, and return candidates sorted by size. The caller checks every candidate
with its oracle before using it.
"""
from __future__ import annotations

import numpy as np


def _left_null_gf2(Ab: np.ndarray):
    """Left null space over GF(2) of the rows of Ab (m x n, uint8). Returns k x m basis."""
    m, n = Ab.shape
    M = np.concatenate([Ab % 2, np.eye(m, dtype=np.uint8)], axis=1)
    r = 0
    for c in range(n):
        piv = np.flatnonzero(M[r:, c]) + r
        if len(piv) == 0:
            continue
        p = piv[0]
        if p != r:
            M[[r, p]] = M[[p, r]]
        rows = np.flatnonzero(M[:, c])
        rows = rows[rows != r]
        M[rows] ^= M[r]
        r += 1
        if r == m:
            break
    return M[r:, n:]  # combinations giving the zero row


def _sign(rows_A: np.ndarray, rng, restarts=8, sweeps=30):
    """Signs s in {-1, 1} for the given dense rows (|R| x n integer) minimising the number of
    columns with a nonzero signed sum. Greedy flips from random starts."""
    R = rows_A.shape[0]
    best_s, best_v = None, None
    starts = [_two_colour(rows_A)]
    for t in range(restarts):
        s = starts[t].copy() if t < len(starts) else rng.choice([-1, 1], size=R)
        col = s @ rows_A
        v = int(np.count_nonzero(col))
        for _ in range(sweeps):
            improved = False
            for i in rng.permutation(R):
                new = col - 2 * s[i] * rows_A[i]
                nv = int(np.count_nonzero(new))
                if nv < v:
                    s[i] = -s[i]
                    col, v, improved = new, nv, True
            if not improved:
                break
        if best_v is None or v < best_v:
            best_s, best_v = s.copy(), v
    return best_s, best_v


def _two_colour(rows_A: np.ndarray):
    """Signs from the column-pair graph (gaps.md Q2). A column in exactly two rows cancels when
    the rows get opposite signs (same coefficient) or equal signs (opposite coefficients).
    BFS colouring, conflicts are left to the local search."""
    R = rows_A.shape[0]
    adj = [[] for _ in range(R)]
    nz = rows_A != 0
    for j in np.flatnonzero(nz.sum(axis=0) == 2):
        a, b = np.flatnonzero(nz[:, j])
        same = np.sign(rows_A[a, j]) == np.sign(rows_A[b, j])
        rel = -1 if same else 1  # s_b = rel * s_a
        adj[a].append((b, rel))
        adj[b].append((a, rel))
    s = np.zeros(R, dtype=np.int64)
    for r0 in range(R):
        if s[r0]:
            continue
        s[r0] = 1
        stack = [r0]
        while stack:
            a = stack.pop()
            for b, rel in adj[a]:
                if not s[b]:
                    s[b] = rel * s[a]
                    stack.append(b)
    return s


def candidates(A_eq, b_eq, row_ids, max_enum=16, samples=4000, keep=5, seed=0, log=print):
    """A_eq dense integer (m_eq x n), b_eq integer. Returns up to `keep` candidates
    (size, rows (model indices), int columns), smallest first, or [] if none exist."""
    rng = np.random.default_rng(seed)
    A2 = (A_eq % 2).astype(np.uint8)
    N = _left_null_gf2(A2)
    if len(N) == 0:
        return []
    odd = (N.astype(np.int64) @ (b_eq % 2)) % 2 == 1
    if not odd.any():
        return []
    v0 = N[np.flatnonzero(odd)[0]]
    even = [N[i] ^ v0 if odd[i] else N[i] for i in range(len(N)) if not np.array_equal(N[i], v0)]
    even = [e for e in even if e.any()]
    k = len(even)
    words = []
    if k <= max_enum:
        for mask in range(1 << k):
            w = v0.copy()
            for i in range(k):
                if mask >> i & 1:
                    w ^= even[i]
            words.append(w)
    else:
        # sample, then reduce weight greedily by adding basis vectors
        E = np.array(even)
        for _ in range(samples):
            w = v0 ^ (np.bitwise_xor.reduce(E[rng.random(k) < 0.5], axis=0) if k else 0)
            improved = True
            while improved:
                improved = False
                for e in E[rng.permutation(k)]:
                    w2 = w ^ e
                    if w2.sum() < w.sum():
                        w, improved = w2, True
            words.append(w)
    # unique, by weight
    seen, uniq = set(), []
    for w in sorted(words, key=lambda w: int(w.sum())):
        key = w.tobytes()
        if key not in seen:
            seen.add(key)
            uniq.append(w)
    log(f"parity null space dim {len(N)}, {len(uniq)} odd codewords, lightest {int(uniq[0].sum())} rows")
    out = []
    for w in uniq[: max(keep * 8, 40)]:
        R = np.flatnonzero(w)
        s, v = _sign(A_eq[R].astype(np.int64), rng)
        col = s @ A_eq[R].astype(np.int64)
        if np.any(col % 2) or (s @ b_eq[R]) % 2 == 0:
            continue  # cannot happen for a valid odd codeword, guard anyway
        ints = np.flatnonzero(col)
        out.append((len(R) + len(ints), [int(row_ids[i]) for i in R], [int(j) for j in ints]))
    out.sort(key=lambda t: t[0])
    return out[:keep]


def applicable(M):
    """Equality rows with integral data, and at least one integer variable."""
    eq = np.flatnonzero(M.is_le & M.is_ge)
    if len(eq) == 0 or not M.is_int.any() or len(eq) > 5000 or M.n > 20000:
        return None
    A = M.A[eq]
    if not np.allclose(A.data, np.round(A.data)) or not np.allclose(M.rhs[eq], np.round(M.rhs[eq])):
        return None
    # continuous columns must cancel exactly, keep the search to models where they are absent
    # from the equality rows or are few
    return eq
