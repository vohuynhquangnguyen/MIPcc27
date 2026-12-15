"""Run the solver on a set of instances and check every answer with the official checker.

One JSON line per instance is appended to OUT as soon as it finishes, and
instances already in OUT are skipped, so a stopped run resumes where it left off.

Usage  python bench.py --models DIR --out results.jsonl --work DIR [--limit S] [--threads N]
       [--only name1,name2] [--checker scip|highs] [--shard i/k]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKER = Path(os.environ.get("IIS_CHECKER", str(HERE.parent / "external" / "mipcc27")))


def name_of(p: Path) -> str:
    return p.name[:-7] if p.name.endswith(".mps.gz") else p.name[:-4]


def check(inst: Path, sol: Path, backend: str, tlimit: float, report: Path) -> dict:
    env = dict(os.environ, PYTHONPATH=str(CHECKER))
    cmd = [sys.executable, "-m", "mipcc_iis_checker", "--instance", str(inst), "--solution", str(sol),
           "--solver", backend, "--time-limit", str(tlimit), "-o", str(report)]
    t = time.time()
    p = subprocess.run(cmd, env=env, capture_output=True, text=True)
    res = {"check_seconds": round(time.time() - t, 2)}
    if report.exists():
        d = json.loads(report.read_text())
        res.update(passed=d["passed"], infeasible=d["infeasible"], minimal=d["minimal"],
                   counts=d["counts"], errors=d["errors"][:3],
                   bad_certs=len(d["invalid_certificates"]))
    else:
        res.update(passed=False, errors=[p.stderr[-500:]])
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--refs", default=None, help="folder of reference solutions to check as baseline")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--limit", type=float, default=300)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--checker", default="scip")
    ap.add_argument("--check-limit", type=float, default=600)
    ap.add_argument("--only", default=None)
    ap.add_argument("--shard", default=None, help="i/k, run every k-th instance starting at i")
    ap.add_argument("--tag", default="v0")
    a = ap.parse_args()

    out = Path(a.out)
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            if line.strip():
                done.add(json.loads(line)["name"])

    models = sorted(p for p in Path(a.models).iterdir() if p.name.endswith((".mps", ".mps.gz")))
    if a.only:
        keep = set(a.only.split(","))
        models = [p for p in models if name_of(p) in keep]
    # longest first (by the time file of an earlier run), so array task 0 gets the slowest
    # instance and short ones fill the tail, which shortens the wall time of a whole run
    tf = Path(os.environ.get("IIS_TIMES", "results/times.json"))
    if tf.exists():
        times = json.loads(tf.read_text())
        models.sort(key=lambda p: -times.get(name_of(p), 0.0))
    if a.shard:
        i, k = map(int, a.shard.split("/"))
        models = models[i::k]

    for inst in models:
        name = name_of(inst)
        if name in done:
            continue
        sol = work / f"{name}.json"
        logf = work / f"{name}.log"
        if sol.exists():
            sol.unlink()
        env = dict(os.environ, MIPCC_TIME_LIMIT=str(a.limit), MIPCC_THREADS=str(a.threads),
                   PYTHONPATH=os.pathsep.join([str(HERE)] + [x for x in [os.environ.get("PYTHONPATH")] if x]))
        t = time.time()
        with open(logf, "w") as lf:
            try:
                # by module name, so it also works when the code is a zip archive
                p = subprocess.run([sys.executable, "-m", "solver", str(inst), str(sol)],
                                   env=env, stdout=lf, stderr=lf, timeout=a.limit + 10)
                rc = p.returncode
            except subprocess.TimeoutExpired:
                rc = "timeout"
        rec = {"name": name, "tag": a.tag, "limit": a.limit, "threads": a.threads,
               "wall": round(time.time() - t, 2), "rc": rc}
        if rc == 0 and sol.exists() and rec["wall"] <= a.limit:
            rec["check"] = check(inst, sol, a.checker, a.check_limit, work / f"{name}.check.json")
        else:
            rec["check"] = {"passed": False, "errors": ["run failed or over time"]}
        if (a.checker != "highs" and not rec["check"].get("passed") and rec["check"].get("infeasible") is None
                and "run failed" not in str(rec["check"].get("errors"))):
            # SCIP undecided or crashed ("error in LP solver" on moruya, gen07), get the HiGHS
            # verdict too, the competition judge is Gurobi
            # SCIP is stricter than the Gurobi judge on hard numerics, get the HiGHS verdict too
            rec["check_highs"] = check(inst, sol, "highs", a.check_limit, work / f"{name}.check_highs.json")
        if a.refs:
            ref = Path(a.refs) / f"{name}.json.gz"
            cache = Path(os.environ.get("IIS_REFCACHE", "results/refcheck")) / f"{name}.{a.checker}.json"
            if cache.exists():  # the reference never changes, check it once
                rec["ref"] = json.loads(cache.read_text())
            elif ref.exists():
                rec["ref"] = check(inst, ref, a.checker, a.check_limit, work / f"{name}.refcheck.json")
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(rec["ref"]))
        with open(out, "a") as f:
            f.write(json.dumps(rec) + "\n")
            f.flush()
            os.fsync(f.fileno())
        c = rec["check"]
        kept = c.get("counts", {}).get("total_kept")
        cert = c.get("counts", {}).get("total_certified")
        rk = rec.get("ref", {}).get("counts", {}).get("total_kept")
        print(f"{name:40s} rc={rc} wall={rec['wall']:7.1f} passed={c.get('passed')} "
              f"kept={kept} cert={cert} minimal={c.get('minimal')} ref_kept={rk}", flush=True)


if __name__ == "__main__":
    main()
