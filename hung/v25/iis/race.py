"""Paired comparison of two runs, usable while they are still running (racing).

Usage  python iis/race.py A.jsonl B.jsonl
Uses only instances both runs have finished. Per instance the quality score of each run is
computed against the best known size over both runs and Gurobi's reference. Reports wins and
losses, a two-sided sign test, and a bootstrap 95% interval for the mean score difference B minus A.
Verdict B better or A better once the interval excludes zero, else keep running.
"""
import math
import random
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from score import load, size  # noqa: E402


def q(r, best):
    s = size(r["check"])
    if s is None:
        return 0.0
    share = r["check"]["counts"]["total_certified"] / s if s else 1.0
    return (best / s if s else 1.0) * (0.5 + 0.5 * share)


def main(fa, fb):
    A, B = load(fa), load(fb)
    common = sorted(set(A) & set(B))
    d = []
    for n in common:
        cand = [x for x in (size(A[n]["check"]), size(B[n]["check"]), size(A[n].get("ref")),
                            size(B[n].get("ref"))) if x is not None]
        if not cand:
            continue
        best = min(cand)
        d.append((n, q(B[n], best) - q(A[n], best)))
    w = sum(x > 1e-9 for _, x in d)
    l = sum(x < -1e-9 for _, x in d)
    k, nn = min(w, l), w + l
    p = min(1.0, 2 * sum(math.comb(nn, i) for i in range(k + 1)) / 2 ** nn) if nn else 1.0
    rnd = random.Random(0)
    vals = [x for _, x in d]
    boots = sorted(sum(rnd.choice(vals) for _ in vals) / len(vals) for _ in range(4000)) if vals else [0]
    lo, hi = boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots)) - 1]
    mean = sum(vals) / len(vals) if vals else 0.0
    verdict = "B better" if lo > 0 else ("A better" if hi < 0 else "undecided, keep running")
    print(f"instances {len(d)}  B wins {w}  A wins {l}  sign test p={p:.3f}")
    print(f"mean score diff B-A {mean:+.4f}  95% CI [{lo:+.4f}, {hi:+.4f}]  -> {verdict}")
    for n, x in sorted(d, key=lambda t: t[1]):
        if abs(x) > 0.02:
            print(f"   {n:36s} {x:+.3f}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
