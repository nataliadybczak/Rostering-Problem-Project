"""Solve a (small) instance with the monolithic CP-SAT model.

Phase 1: each of O1-O5 alone (all constraints, K2 hard) -> ideal values and a payoff table;
the nadir of each objective is its worst value over the phase-1 solutions.
Phase 2: Chebyshev compromise O6.

    uv run python -m vrp.solve --seed 0
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass

from ortools.sat.python import cp_model

from . import oracles
from .data import Instance, small
from .equations import OBJECTIVES, add_constraints
from .model import Targets, VrpModel, new_model
from .oracles import Solution

SOLVED = (cp_model.OPTIMAL, cp_model.FEASIBLE)
KEYS = ("O1", "O2", "O3", "O4", "O5")


@dataclass
class Outcome:
    solution: Solution
    status: str
    targets: Targets
    values: dict[str, int]
    seconds: float


def build(inst: Instance) -> VrpModel:
    m = new_model(inst)
    add_constraints(m)
    for eq in OBJECTIVES:
        if eq.id != "O6":
            eq.fn(m)
    return m


def extract(m: VrpModel, solver: cp_model.CpSolver, label: str = "") -> Solution:
    val = solver.Value
    return Solution(
        used={v for v, x in m.used.items() if val(x)},
        y={k for k, x in m.y.items() if val(x)},
        arcs={k for k, x in m.a.items() if val(x)},
        T={u: val(x) for u, x in m.T.items()},
        dep={v: val(x) for v, x in m.dep.items()},
        ret={v: val(x) for v, x in m.ret.items()},
        z={k for k, x in m.z.items() if val(x)},
        w={k for k, x in m.w.items() if val(x)},
        label=label,
    )


def _run(m: VrpModel, objective, seconds: float, workers: int) -> tuple[cp_model.CpSolver, int]:
    m.model.Minimize(objective)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 0
    status = solver.Solve(m.model)
    return solver, status


def _weights(inst: Instance, targets: Targets | None = None) -> dict[str, int]:
    """Weights that bring O1-O5 to a common scale (from the targets, else from rough upper bounds)."""
    if targets is not None:
        return {k: max(1, targets.scale // max(1, targets.nadir[k] - targets.ideal[k])) for k in KEYS}
    longest = max(max(row) for row in inst.dist)
    rough = {"O1": sum(inst.fixed.values()) + sum(inst.cost_km[v] * longest * len(inst.nodes) // 1000
                                                    for v in inst.vans),
             "O2": sum(inst.value[p] for p in inst.parcels if p not in inst.express),
             "O3": len(inst.parcels), "O4": max(inst.end[v] - inst.start[v] for v in inst.vans),
             "O5": len(inst.vans) * inst.ot_max}
    return {k: max(1, 1_000_000 // max(1, r)) for k, r in rough.items()}


def _secondary(m: VrpModel, weights: dict[str, int], skip: str | None = None):
    """Weighted sum of the objectives plus the total route time (removes idle waiting at the depot)."""
    total_time = sum(m.ret[v] - m.dep[v] for v in m.inst.vans)
    return sum(weights[k] * m.objectives[k] for k in KEYS if k != skip) + total_time


def _lexicographic(m: VrpModel, primary, bound_name: str, weights: dict[str, int], skip: str | None,
                   seconds: float, workers: int) -> tuple[cp_model.CpSolver, int]:
    solver, status = _run(m, primary, seconds, workers)
    if status not in SOLVED:
        raise RuntimeError(f"{m.inst.name}: {bound_name} {solver.StatusName(status)}")
    best = round(solver.ObjectiveValue())
    active = m.model.NewBoolVar(f"bound_{bound_name}")    # the bound holds only under the assumption
    m.model.Add(primary <= best).OnlyEnforceIf(active)
    m.model.AddAssumptions([active])
    solver2, status2 = _run(m, _secondary(m, weights, skip), seconds, workers)
    m.model.ClearAssumptions()
    if status2 not in SOLVED:
        raise RuntimeError(f"{m.inst.name}: {bound_name} (secondary) {solver2.StatusName(status2)}")
    return solver2, status if status2 == cp_model.OPTIMAL else status2


def solve(inst: Instance, seconds: float = 20, workers: int = 8) -> Outcome:
    start = time.time()
    m = build(inst)
    rough = _weights(inst)
    payoff = {}
    for key in KEYS:
        solver, _ = _lexicographic(m, m.objectives[key], key, rough, key, seconds, workers)
        payoff[key] = {k: solver.Value(m.objectives[k]) for k in KEYS}
    ideal = {k: payoff[k][k] for k in KEYS}
    nadir = {k: max(row[k] for row in payoff.values()) for k in KEYS}
    m.targets = Targets(ideal, nadir)
    z = OBJECTIVES[-1].fn(m)
    solver, status = _lexicographic(m, z, "O6", _weights(inst, m.targets), None, seconds, workers)
    sol = extract(m, solver, "reference")
    violations = {k: v for k, v in oracles.check_solution(inst, sol).items() if v}
    if violations:
        raise AssertionError(f"reference solution violates {violations}")
    values = {k: solver.Value(m.objectives[k]) for k in KEYS}
    return Outcome(sol, solver.StatusName(status), m.targets, values, time.time() - start)


def describe(inst: Instance, sol: Solution) -> str:
    lines = []
    at = {inst.node[u]: u for u in inst.visits}
    for v in inst.vans:
        if v not in sol.used:
            lines.append(f"  {v}: unused")
            continue
        succ = {i: j for (w, i, j) in sol.arcs if w == v}
        route, cur = [], succ[0]
        while cur != 0:
            u = at[cur]
            n_parcels = sum(1 for _, u2 in sol.z if u2 == u)
            route.append(f"{u[0]}#{u[1]}@{sol.T[u] // 3600:02d}:{sol.T[u] % 3600 // 60:02d}({n_parcels})")
            cur = succ[cur]
        lines.append(f"  {v}: {sol.dep[v] // 60} min -> " + " -> ".join(route) + f" -> {sol.ret[v] // 60} min")
    delivered = {p for p, _ in sol.z}
    lines.append(f"  delivered {len(delivered)}/{len(inst.parcels)}, express {len(inst.express & delivered)}/"
                 f"{len(inst.express)}, redirected {oracles.o3(inst, sol)}, "
                 f"repeat visits {sum(1 for u in inst.visits if u[1] > 1 and oracles.vis(sol, u))}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=20)
    args = ap.parse_args()
    inst = small(args.seed)
    print(inst.summary())
    out = solve(inst, args.seconds)
    print(f"{out.status} in {out.seconds:.1f}s; ideal {out.targets.ideal}; nadir {out.targets.nadir}")
    print(f"compromise {out.values}")
    print(describe(inst, out.solution))


if __name__ == "__main__":
    main()
