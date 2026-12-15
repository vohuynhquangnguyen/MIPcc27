"""Quality score and shifted geometric mean time for results files.

q_i = 0 if the checker fails, else (best known size / our size) * (0.5 + 0.5 * certified share)
best known size = smallest passing size over the reference and every results file given.

Usage  python score.py results/a.jsonl [results/b.jsonl ...]
"""

import json
import math
import sys
from pathlib import Path


def load(p):
    """Rows by instance. An answer SCIP could not decide counts as passed if HiGHS passes it."""
    rows = {}
    for l in Path(p).read_text().splitlines():
        if l.strip():
            r = json.loads(l)
            if not r["check"].get("passed") and (r.get("check_highs") or {}).get("passed"):
                r["check"] = r["check_highs"]
            rows[r["name"]] = r
    return rows


def size(c):
    if not c or not c.get("passed") or "counts" not in c:
        return None
    return c["counts"]["total_kept"]


def main(files):
    runs = {f: load(f) for f in files}
    names = sorted(set().union(*[set(r) for r in runs.values()]))
    best = {}
    for n in names:
        cands = []
        for r in runs.values():
            if n in r:
                for key in ("check", "ref"):
                    s = size(r[n].get(key))
                    if s is not None:
                        cands.append(s)
        best[n] = min(cands) if cands else None

    print(f"{'file':40s} {'n':>3s} {'pass':>4s} {'score':>6s} {'sgm_t':>7s} {'cert%':>6s} "
          f"{'irred':>5s} {'<ref':>4s} {'=ref':>4s} {'>ref':>4s}")
    for f, r in runs.items():
        qs, logt, cert, irr, w, t_, l = [], [], [], 0, 0, 0, 0
        for n in names:
            if n not in r:
                continue
            c = r[n]["check"]
            s = size(c)
            t = r[n]["wall"] if s is not None else r[n]["limit"]
            logt.append(math.log(t + 10))
            if s is None or best[n] is None:
                qs.append(0.0)
                continue
            share = c["counts"]["total_certified"] / s if s else 1.0
            cert.append(share)
            irr += bool(c.get("minimal"))
            qs.append((best[n] / s if s else 1.0) * (0.5 + 0.5 * share))
            rs = size(r[n].get("ref"))
            if rs is not None:
                w += s < rs
                t_ += s == rs
                l += s > rs
        k = len(qs)
        if not k:
            continue
        print(f"{Path(f).name:40s} {k:3d} {sum(q > 0 for q in qs):4d} {sum(qs)/k:6.3f} "
              f"{math.exp(sum(logt)/k)-10:7.1f} {100*sum(cert)/max(1,len(cert)):6.1f} "
              f"{irr:5d} {w:4d} {t_:4d} {l:4d}")


if __name__ == "__main__":
    main(sys.argv[1:])
