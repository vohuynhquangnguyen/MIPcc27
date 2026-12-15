# How the solver works

This describes `iis/solver.py` at v32, the current best version. Code comments sometimes name
notes files (`gaps.md`, `formal.md`, `consist.md` and so on), those are theory notes in our private
working repo and are summarised here where they matter.

## The task

An infeasible MILP is given. We return a subset of its elements that is still infeasible, as small
as possible. Elements are rows, single finite bounds (a lower or an upper bound of one variable) and
integrality of one variable. The bounds of a variable whose integrality is kept come with it and
are not counted. The answer is scored by the best known size over our size, times a factor that
rises from 0.5 to 1 with the share of kept elements that carry a feasibility certificate (a point
that satisfies every other kept element and breaks this one, which proves the element is needed).

## Main objects

- `Model` reads the MPS file into a sparse matrix `A`, row sides, bounds and integrality flags.
- `State` is a subsystem, four boolean masks over the model (`row`, `lb`, `ub`, `int`). Every
  search step works on a `State`.
- `Oracle` answers "is this subsystem infeasible", returning `INF`, `FEAS` or `UNK`.
  - It solves the LP relaxation first with HiGHS, then the MIP if needed.
  - `INF` is believed only at a looser tolerance (1e-4) than the checker uses (1e-5), and `FEAS`
    only with a point that satisfies the subsystem at the checker tolerance. Anything in between
    is `UNK`, and an `UNK` element is always kept, which keeps the answer sound.
  - Every feasible point it ever sees goes into a cache with the set of elements the point breaks.
    A cached point that satisfies a candidate subsystem answers `FEAS` without solving, and a
    cached point that breaks exactly one kept element is a free certificate for it.

## One extraction, start to finish

`extract()` turns the whole model (or a given start) into an irreducible infeasible subsystem.

1. **Relax integrality in one test** when the LP relaxation is already infeasible. On mixed models
   all general integers (not binaries) are freed at once, integrality and both bounds together,
   which keeps later tests easy for presolve.
2. **LP IIS jump** on the first extraction when the LP relaxation is infeasible, HiGHS's own LP
   IIS gives a small start.
3. **CP-SAT core filter** (`cpcore.py`) for pure integer models with integral data. CP-SAT's
   unsatisfiable core gives a small row set quickly. It runs in a subprocess.
4. **Additive phase** on large models (over 1000 rows), building a small row set up from cached
   points instead of deleting from the full model.
5. **Deletion filter over phases.** The default order is rows, whole variables (`free`, drop
   integrality and both bounds in one test), integrality, upper bounds, lower bounds.
   - Candidates of a phase are tested in groups. If a group can go, all of it goes at once. If
     not, the group is split and the halves are retried. With 8 threads the groups are tested
     in parallel by worker processes (`par_filter`).
   - Half deduction. If a group failed and its left half could be removed, the right half must
     fail too, so it is marked without a test.
   - A variable in no kept row is separable, its integrality and bounds go without a test.
   - A phase ends when it stalls (fewer than 15 removals in the last 60 s) so one slow phase cannot
     starve the rest. Phases that were cut get a second pass with the time that is left.
6. **Final vote.** The checker's own backends (SCIP, then HiGHS) check the answer. If they find it
   feasible, removals are undone step by step (binary search over the removal history) until
   they agree it is infeasible.
7. **Integrality swap.** A variable whose answer keeps both bounds but not its integrality can keep
   its integrality instead (bounds come with it), one element less. The swap is only kept if the
   vote still says infeasible.

## Special starts

- **Parity certificates** (`parity.py`). For models made of equality rows with integer data, a
  combination of rows with signs ±1 whose coefficients are all even and whose right side is odd
  proves infeasibility, since an even number cannot equal an odd one. The rows come from the left
  null space of the matrix over GF(2), the signs from a 2-colouring of the rows that share a
  column, then local search. This gives enlight11 96 (optimal) and neos-807454 41 in about 0.1 s.
  A candidate is used only if the oracle and the vote both say infeasible.
- **Small LP IIS by Farkas** (`farkas.py`). A reweighted l1 minimisation over Farkas multipliers
  gives LP IISs with small support. The first rerun starts from it with integrality given back
  to its variables, so it can go below the LP IIS (stargod 173 where plain deletion keeps 184).

## Reruns until the deadline

After the first answer is written and certified, the remaining time goes to reruns with shuffled
orders. The smallest answer that the vote proves infeasible wins.

- Two removal orders alternate (a portfolio). Neither wins everywhere, so both run.
- Odd reruns keep integrality and search for mixed answers.
- Reruns continue to the deadline when the best answer is fully certified, since then more reruns
  can only help.

## Certificates

`certify()` looks for a point for each kept element, first in the cache, then by solving the
subsystem without that element. Certificates are written with the answer.

## Safety

- Every answer write is atomic, so the file on disk is always a complete valid answer.
- The first answer is streamed to disk while it shrinks.
- A supervisor process runs the solver as a child and kills the whole process group shortly
  before the time limit, since a long C-level solve can block Python's own timer.

## Helper scripts

- `bench.py` runs a folder of models, calls the official checker on each answer and writes one
  JSON line per model (resumable). If SCIP cannot decide, the HiGHS backend is asked too.
- `score.py` scores result files with the competition's formula estimate.
- `race.py` compares two versions on the same instances with a paired sign test and a bootstrap
  interval.
- `lowerbound.py` computes hitting-set lower bounds on the answer size from dumped witness points.
