"""Solve the aircraft-recovery model built from the equations (reference implementation).

    uv run python -m ar.solve small_s2027_c1003_d120            # original objective O1
    uv run python -m ar.solve --family small --objective O2      # all instances of a family
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass

from ortools.sat.python import cp_model

from .data import Instance, load, names
from .equations import EQUATIONS, add_constraints
from .model import ArModel, new_model
from .oracles import Solution, pair


@dataclass
class Outcome:
    status: str
    objective: int | None
    bound: float | None
    seconds: float
    solution: Solution | None
    swaps: int = 0


def extract(m: ArModel, solver: cp_model.CpSolver) -> Solution:
    s = Solution(t={e: solver.Value(v) for e, v in m.t.items()}, d={e: solver.Value(v) for e, v in m.d.items()})
    s.x = {pair(e, f) for (e, f), v in m.x.items() if solver.Value(v)}
    return s


def solve(inst: Instance, objective: str = "O1", seconds: float = 60, workers: int = 8,
          hint: Solution | None = None) -> Outcome:
    start = time.time()
    m = new_model(inst)
    add_constraints(m)
    m.model.Minimize(EQUATIONS[objective].fn(m))
    if hint is not None:
        for e, v in m.t.items():
            m.model.AddHint(v, hint.t[e])
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 0
    status = solver.Solve(m.model)
    ok = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    sol = extract(m, solver) if ok else None
    return Outcome(solver.StatusName(status), round(solver.ObjectiveValue()) if ok else None,
                   solver.BestObjectiveBound() if ok else None, time.time() - start, sol,
                   sum(1 for e, f in sol.x if e != f) if sol else 0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("instances", nargs="*")
    ap.add_argument("--family", choices=["small", "domestic", "international"])
    ap.add_argument("--objective", default="O1", choices=["O1", "O2"])
    ap.add_argument("--seconds", type=float, default=60)
    args = ap.parse_args()
    todo = args.instances or names(args.family)
    for name in todo:
        inst = load(name)
        out = solve(inst, args.objective, args.seconds)
        print(f"{name:36} {out.status:9} {args.objective}={out.objective} swaps={out.swaps} "
              f"O2={sum(out.solution.t[e] - inst.sched[e] for e in inst.departures if inst.flight[e]) if out.solution else None} "
              f"{out.seconds:.1f}s", flush=True)


if __name__ == "__main__":
    main()
