"""DIMACS CNF to a 0-1 MPS model, the way SATLIB instances appear in the smallset.

Clause with positive literals P and negative literals N becomes
    sum_{j in P} x_j - sum_{j in N} x_j >= 1 - |N|,  x binary, zero objective.
Usage: python3 -I cnf2mps.py OUT_DIR file.cnf ...
"""
import gzip
import sys
from pathlib import Path


def convert(src: Path, out_dir: Path):
    clauses, cur, nvar = [], [], 0
    for line in src.read_text(errors="replace").splitlines():
        t = line.strip()
        if not t or t[0] in "cp%":
            if t.startswith("p"):
                nvar = int(t.split()[2])
            continue
        for tok in t.split():
            v = int(tok)
            if v == 0:
                if cur:
                    clauses.append(cur)
                cur = []
            else:
                cur.append(v)
    if cur:
        clauses.append(cur)
    name = src.stem
    cols = {j: [] for j in range(1, nvar + 1)}
    rhs = []
    for i, c in enumerate(clauses):
        lits = {}
        for v in c:
            lits[abs(v)] = lits.get(abs(v), 0) + (1 if v > 0 else -1)
        neg = sum(1 for v in c if v < 0)
        for j, a in lits.items():
            if a:
                cols[j].append((f"c{i+1}", a))
        rhs.append(1 - neg)
    L = [f"NAME {name}", "ROWS", " N obj"] + [f" G c{i+1}" for i in range(len(clauses))]
    L += ["COLUMNS", "    MARKER                 'MARKER'                 'INTORG'"]
    for j in range(1, nvar + 1):
        L.append(f"    x{j} obj 0")
        L += [f"    x{j} {r} {a}" for r, a in cols[j]]
    L += ["    MARKER                 'MARKER'                 'INTEND'", "RHS"]
    L += [f"    rhs c{i+1} {b}" for i, b in enumerate(rhs) if b != 0]
    L += ["BOUNDS"] + [f" BV bnd x{j}" for j in range(1, nvar + 1)] + ["ENDATA"]
    with gzip.open(out_dir / f"{name}.mps.gz", "wt") as f:
        f.write("\n".join(L) + "\n")
    return name, nvar, len(clauses)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for p in sys.argv[2:]:
        print(*convert(Path(p), out))
