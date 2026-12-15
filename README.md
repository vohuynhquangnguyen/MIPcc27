# MIP Workshop 2027 computational competition

Our team's work for the MIPcc27 computational competition of the Mixed Integer Programming
Workshop 2027. The theme is explainability and small infeasible subsystems.

## The task

An infeasible mixed integer linear program is given. A solver must return a subset of its
constraints that is still infeasible and as small as possible, so that a person can see why the
model has no solution.

- Elements that can be kept or dropped are rows, single finite variable bounds and the integrality
  of single variables. The bounds of a variable whose integrality is kept come with it and are not
  counted.
- The answer must be infeasible. The organisers check it with Gurobi, and a public checker with
  SCIP and HiGHS backends is provided.
- Smaller answers score higher. Elements that come with a feasibility certificate (a point that
  satisfies the rest of the answer and breaks this element, which proves it is needed) raise the
  score further.
- The time limit is one hour per instance with at least 8 threads.

The official repository with the rules, the checker and 50 public instances is
[mixedinteger/MIPcc27](https://github.com/mixedinteger/MIPcc27).

## Folders

- [hung/](hung/), Hung's solver, how it works and one folder per posted version.
