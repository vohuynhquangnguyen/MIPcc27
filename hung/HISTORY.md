# Every version

What each version tried and how it went, oldest first. Failed ideas are kept on purpose, they show
what did not work and why. Each folder has the code of that version and a README with details.
The four versions that were the best at their time (v25, v28, v30, v32) have full result tables.

| version | what it tried | status |
|---|---|---|
| [v1](v1/) | looser infeasible tolerance, additive phase, final SCIP check | adopted |
| [v2](v2/) | CP-SAT core filter, reruns, integrality swap | adopted |
| [v3](v3/) | CP-SAT in a worker process | adopted |
| [v4](v4/) | round near-integer values | adopted |
| [v5](v5/) | final vote by SCIP and HiGHS | adopted |
| [v6](v6/) | parallel single tests (v6b, spawned workers) | adopted (this is v6b, the fixed version) |
| [v7](v7/) | time reserved for the final vote | adopted, with a known cost |
| [v8](v8/) | whole deletion filter parallel | adopted |
| [v9](v9/) | judge mode, separable variables, mixed reruns | adopted |
| [v10](v10/) | longer mixed reruns (lucky run) | adopted, later found lucky |
| [v11](v11/) | supervisor enforces the deadline | adopted |
| [v12](v12/) | adaptive caps on group tests | failed |
| [v13](v13/) | cap only group tests | never run |
| [v14](v14/) | cap where groups keep failing | failed |
| [v15](v15/) | stopping rule and single-test switch | failed (bug) |
| [v16](v16/) | dual-first order, rerun count | not adopted |
| [v17](v17/) | estimator fix | not adopted |
| [v18](v18/) | verified integrality swap | partly adopted |
| [v19](v19/) | single-test switch off | adopted |
| [v20](v20/) | half deduction, reruns to the deadline | adopted |
| [v21](v21/) | no cap before any infeasible answer | adopted |
| [v22](v22/) | fixed phase time budgets | failed |
| [v23](v23/) | phases end on a stall | adopted |
| [v24](v24/) | restart on an early stall | failed |
| [v25](v25/) | restart off | best at the time |
| [v26](v26/) | relax general integers first | partly adopted |
| [v27](v27/) | free whole variables | partly adopted |
| [v28](v28/) | portfolio of two orders | best at the time |
| [v29](v29/) | parity start | bug, fixed in v30 |
| [v30](v30/) | parity vote fix | best at the time |
| [v31](v31/) | Farkas start | adopted in v32 |
| [v32](v32/) | rerun gate cap | current best |
| [v33](v33/) | retighten reruns, row-back | partly adopted |
| [v33b](v33b/) | row-back adds all rows | failed |
| [v34](v34/) | row-back off | not adopted |
| [v35](v35/) | exact mode | in progress |
| [v37](v37/) | polish, score selection, rate stall rule | untested |
| [v38](v38/) | guided deletion orders | untested |
| [v39](v39/) | exact mode slices | untested |

## Lessons

- One run per version is not enough. v10 looked best for a long time, and a rerun of the same code
  scored clearly lower. Since then versions are compared with two runs each and a rank test.
- Caps on test time (v12 to v15) and fixed phase budgets (v22) cut productive work. Phases that end
  on a stall (v23) work better.
- The biggest single gain came from freeing whole variables (v27), found by asking why Gurobi's
  answers kept no integrality of general integers.
- Structure-specific starts (parity v29, Farkas v31) help a few models a lot and cost nothing
  elsewhere, as long as each candidate is verified before use.
- Tuning to one instance (row-back for mod008inf, v33b) does not pay. Changes are now judged on the
  50 public instances plus held-out unseen models.
