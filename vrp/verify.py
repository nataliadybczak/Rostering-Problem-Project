"""Check one equation of the parcel-locker model in isolation (as rostering/verify.py).

The model contains only the decision variables, the equations the tested one requires (reference
implementations) and the equation under test. All decisions are fixed to many solutions (the
reference solution of a small Kraków instance, edge cases and random mutations) and CP-SAT's
behaviour is compared with the oracle in vrp/oracles.py:

* restriction - CP-SAT finds the fixed solution feasible exactly when the oracle reports no violation,
* value       - the outputs take exactly the oracle values (minimised and maximised),
* minimum     - the minimised outputs take the oracle values,
* objective   - the optimum of the returned objective equals the oracle value,

and "no values" (oracle None) must be infeasible for CP-SAT too.

    uv run python -m vrp.verify --all
    uv run python -m vrp.verify L2 --impl candidate.py:l2_compartment_capacity
    uv run python -m vrp.verify --make-reference
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ortools.sat.python import cp_model

from . import oracles
from .data import ROOT, SIZES, Instance, small
from .equations import CONSTRAINTS, EQUATIONS, OBJECTIVES, Equation
from .model import Targets, VrpModel, new_model
from .oracles import Solution

SEED = 2                                      # small_s2: 6 lockers, 9 visits, 19 parcels, 3 express, 3 vans
REFERENCE_FILE = ROOT / "tests" / "golden" / "vrp_reference.json"
SOLVED = (cp_model.OPTIMAL, cp_model.FEASIBLE)


@dataclass(frozen=True)
class Check:
    kind: str                                 # restriction | value | minimum | objective
    oracle: Callable
    outputs: Callable[[VrpModel], dict] | None = None


CHECKS: dict[str, Check] = {
    **{k: Check("restriction", fn) for k, fn in oracles.RESTRICTIONS.items()},
    "R6": Check("minimum", oracles.r6, lambda m: {f"ot[{v}]": m.ot[v] for v in m.inst.vans}),
    "D1": Check("value", oracles.d1, lambda m: {f"s[{u}]": m.service[u] for u in m.inst.visits}),
    "D2": Check("value", oracles.d2, lambda m: {f"dur[{v}]": m.dur[v] for v in m.inst.vans}),
    "D3": Check("value", oracles.d3, lambda m: {"redir": m.redir}),
    "O1": Check("objective", oracles.o1),
    "O2": Check("objective", oracles.o2),
    "O3": Check("objective", oracles.o3),
    "O4": Check("objective", oracles.o4),
    "O5": Check("objective", oracles.o5),
    "O6": Check("objective", oracles.o6),
}


@dataclass
class Result:
    eq_id: str
    samples: int = 0
    failures: list = field(default_factory=list)
    outcomes: dict = field(default_factory=dict)
    seconds: float = 0.0

    @property
    def passed(self) -> bool:
        return not self.failures and self.samples > 0

    def summary(self) -> str:
        state = "PASS" if self.passed else "FAIL"
        cases = ", ".join(f"{k}: {v}" for k, v in sorted(self.outcomes.items()))
        return f"{self.eq_id:3} {state}  {self.samples} solutions ({cases}) in {self.seconds:.1f}s"


# ---------------------------------------------------------------------------------------------
# Reference solution
# ---------------------------------------------------------------------------------------------

def make_reference(path: Path = REFERENCE_FILE, seconds: float = 20) -> dict:
    from .solve import solve

    out = solve(small(SEED), seconds=seconds)
    data = {"seed": SEED, "solution": out.solution.to_json(),
            "targets": {"ideal": out.targets.ideal, "nadir": out.targets.nadir, "scale": out.targets.scale}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1))
    return data


def reference() -> tuple[Instance, Solution, Targets]:
    data = json.loads(REFERENCE_FILE.read_text()) if REFERENCE_FILE.exists() else make_reference()
    t = data["targets"]
    return small(data["seed"]), Solution.from_json(data["solution"], "reference"), \
        Targets(t["ideal"], t["nadir"], t["scale"])


# ---------------------------------------------------------------------------------------------
# Solutions: edge cases and mutations
# ---------------------------------------------------------------------------------------------

def routes(inst: Instance, s: Solution) -> dict[str, list]:
    """Visit sequence of every used van that has a proper tour from the depot."""
    at = {inst.node[u]: u for u in inst.visits}
    out = {}
    for v in inst.vans:
        succ = {i: j for (w, i, j) in s.arcs if w == v}
        seq, cur = [], succ.get(0)
        while cur not in (None, 0) and len(seq) <= len(inst.visits):
            seq.append(at[cur])
            cur = succ.get(cur)
        out[v] = seq
    return out


def with_routes(inst: Instance, s: Solution, rts: dict[str, list], label: str) -> Solution:
    """Same parcels and times, vans and arcs rebuilt from the routes."""
    t = s.copy(label)
    t.used = {v for v, seq in rts.items() if seq}
    t.y = {(v, u) for v, seq in rts.items() for u in seq}
    t.arcs = set()
    for v, seq in rts.items():
        nodes = [0] + [inst.node[u] for u in seq]
        if seq:
            t.arcs |= {(v, i, j) for i, j in zip(nodes, nodes[1:] + [0])}
    return t


def retime(inst: Instance, s: Solution) -> Solution:
    """Earliest times along every route, waiting for opening hours and for released compartments."""
    t = s.copy(s.label + " + retime")
    for v, seq in routes(inst, s).items():
        t.dep[v] = inst.start[v]
        now, prev = inst.start[v], 0
        for u in seq:
            arrive = now + inst.tau[prev][inst.node[u]]
            arrive = max(arrive, inst.open[u[0]])
            if u[1] > 1:
                p = (u[0], u[1] - 1)
                arrive = max(arrive, t.T.get(p, 0) + oracles.service(inst, t, p))
            t.T[u] = arrive
            for k in SIZES:                            # wait until enough compartments are free (L2)
                filled = sum(1 for _, (l, n), kk in t.w if l == u[0] and n <= u[1] and kk == k)
                need = inst.H * (filled - inst.free[u[0], k])
                if need > 0 and inst.pick[u[0], k] > 0:
                    t.T[u] = max(t.T[u], inst.T0 - (-need // inst.pick[u[0], k]))
            now, prev = t.T[u] + oracles.service(inst, t, u), inst.node[u]
        t.ret[v] = now + inst.tau[prev][0] if seq else inst.start[v]
    return t


def empty(inst: Instance) -> Solution:
    return Solution(T={u: inst.T0 for u in inst.visits}, dep=dict(inst.start), ret=dict(inst.start), label="empty")


def _smallest_fit(inst: Instance, p: str) -> str:
    return inst.fits(p)[0]


def mutate(inst: Instance, base: Solution, rng: random.Random) -> Solution:
    s = base.copy()
    names = []
    for _ in range(rng.randint(1, 3)):
        op = rng.randrange(17)
        rts = routes(inst, s)
        visited = [u for seq in rts.values() for u in seq]
        delivered = sorted({p for p, _ in s.z})
        if op == 0 and visited:                                       # drop a visit, keep its parcels
            v = rng.choice([v for v in rts if rts[v]])
            rts[v].remove(rng.choice(rts[v]))
            s, name = with_routes(inst, s, rts, ""), "drop visit"
        elif op == 1 and visited:                                     # drop a visit with its parcels
            v = rng.choice([v for v in rts if rts[v]])
            u = rng.choice(rts[v])
            rts[v].remove(u)
            s = with_routes(inst, s, rts, "")
            s.z = {(p, x) for p, x in s.z if x != u}
            s.w = {(p, x, k) for p, x, k in s.w if x != u}
            name = "drop visit and parcels"
        elif op == 2:                                                 # insert an unused visit slot
            free = [u for u in inst.visits if u not in visited]
            if free:
                u, v = rng.choice(free), rng.choice(inst.vans)
                rts[v].insert(rng.randint(0, len(rts[v])), u)
                s = with_routes(inst, s, rts, "")
                for p in [p for p in inst.parcels if p not in delivered and u[0] in inst.locations(p)][:3]:
                    s.z.add((p, u))
                    s.w.add((p, u, _smallest_fit(inst, p)))
                name = f"insert {u}"
            else:
                name = "noop"
        elif op == 3 and delivered:                                   # move a parcel to another visit
            p = rng.choice(delivered)
            old = next(x for q, x in s.z if q == p)
            u = rng.choice(visited or inst.visits)
            s.z = (s.z - {(p, old)}) | {(p, u)}
            s.w = {(q, x, k) for q, x, k in s.w if q != p} | {(p, u, rng.choice(SIZES))}
            name = "move parcel"
        elif op == 4 and visited:                                     # deliver an undelivered parcel
            todo = [p for p in inst.parcels if p not in delivered]
            if todo:
                p = rng.choice(todo)
                options = [u for u in visited if u[0] in inst.locations(p)] or visited
                u = rng.choice(options)
                s.z.add((p, u))
                s.w.add((p, u, rng.choice(inst.fits(p)) if rng.random() < 0.8 else rng.choice(SIZES)))
            name = "add parcel"
        elif op == 5 and delivered:                                   # remove a delivered parcel
            p = rng.choice(delivered)
            s.z = {(q, x) for q, x in s.z if q != p}
            s.w = {(q, x, k) for q, x, k in s.w if q != p}
            name = "remove parcel"
        elif op == 6 and s.w:                                         # change a compartment size
            p, u, k = rng.choice(sorted(s.w))
            s.w = (s.w - {(p, u, k)}) | {(p, u, rng.choice(SIZES))}
            name = "change compartment"
        elif op == 7:                                                 # shift a time
            delta = rng.choice([-1, 1]) * rng.randint(1, 3600)
            if visited and rng.random() < 0.6:
                u = rng.choice(visited)
                s.T[u] = max(0, min(86400, s.T[u] + delta))
            else:
                v = rng.choice(inst.vans)
                d = s.dep if rng.random() < 0.5 else s.ret
                d[v] = max(0, min(86400, d[v] + delta))
            name = "shift time"
        elif op == 8:                                                 # swap two consecutive visits
            long = [v for v in rts if len(rts[v]) >= 2]
            if long:
                v = rng.choice(long)
                i = rng.randrange(len(rts[v]) - 1)
                rts[v][i], rts[v][i + 1] = rts[v][i + 1], rts[v][i]
                s = with_routes(inst, s, rts, "")
            name = "swap visits"
        elif op == 9 and visited:                                     # a second van makes the same visit
            u = rng.choice(visited)
            v = rng.choice([v for v in inst.vans if u not in rts[v]])
            rts[v].insert(rng.randint(0, len(rts[v])), u)
            s, name = with_routes(inst, s, rts, ""), "duplicate visit"
        elif op == 10:                                                # toggle used without visits
            v = rng.choice(inst.vans)
            s.used ^= {v}
            name = "toggle used"
        elif op == 11:                                                # subtour
            long = [v for v in rts if len(rts[v]) >= 3]
            if long:
                v = rng.choice(long)
                a, b, c = rts[v][-3:]
                s.arcs = {(w, i, j) for (w, i, j) in s.arcs if w != v or j not in (inst.node[b], inst.node[c])
                          and i not in (inst.node[b], inst.node[c])}
                s.arcs |= {(v, inst.node[a], 0), (v, inst.node[b], inst.node[c]), (v, inst.node[c], inst.node[b])}
            name = "subtour"
        elif op == 12:                                                # route moved to another van
            v, w = rng.sample(inst.vans, 2)
            rts[v], rts[w] = rts[w], rts[v]
            s, name = with_routes(inst, s, rts, ""), "swap vans"
        elif op == 13 and s.z:                                        # parcel without compartment or vice versa
            p, u = rng.choice(sorted(s.z))
            if rng.random() < 0.5:
                s.w = {(q, x, k) for q, x, k in s.w if (q, x) != (p, u)}
            else:
                s.z.discard((p, u))
            name = "z/w mismatch"
        elif op == 15 and delivered and visited:                      # deliver a parcel twice
            p = rng.choice(delivered)
            u = rng.choice(visited)
            s.z.add((p, u))
            s.w.add((p, u, _smallest_fit(inst, p)))
            name = "deliver twice"
        elif op == 16 and visited:                                    # visit outside opening hours
            u = rng.choice(visited)
            l = u[0]
            early = inst.open[l] - rng.randint(1, 1800)
            late = inst.close[l] - oracles.service(inst, s, u) + rng.randint(1, 1800)
            s.T[u] = early if early >= 0 and rng.random() < 0.5 else min(late, 86400)
            name = "outside opening hours"
        else:                                                         # deliver everything possible at home
            for p in inst.parcels:
                if p in delivered:
                    continue
                at_home = [u for u in visited if u[0] == inst.home[p]]
                if at_home:
                    s.z.add((p, at_home[0]))
                    s.w.add((p, at_home[0], _smallest_fit(inst, p)))
            name = "deliver all at home"
        names.append(name)
    if rng.random() < 0.5:
        s = retime(inst, s)
        names.append("retime")
    s.label = ", ".join(names)
    return s


def solutions(inst: Instance, base: Solution, check: Check, n: int, seed: int, targets: Targets) -> list[Solution]:
    rng = random.Random(seed)
    out = [base, empty(inst), retime(inst, base)]
    pool = [mutate(inst, base if rng.random() < 0.85 else empty(inst), rng) for _ in range(12 * n)]
    if check.kind == "restriction":
        bad = [s for s in pool if check.oracle(inst, s)]
        good = [s for s in pool if not check.oracle(inst, s)]
        out += bad[: n // 2]
        out += good[: n - len(out)]
        out += bad[n // 2: n // 2 + n - len(out)]
    else:
        def ok(s):
            r = check.oracle(inst, s, targets) if check.oracle is oracles.o6 else check.oracle(inst, s)
            return r is not None
        feasible = [s for s in pool if ok(s)]
        infeasible = [s for s in pool if not ok(s)]
        out += infeasible[: n // 6] + feasible[: n - len(out) - min(len(infeasible), n // 6)]
    return out[:n]


# ---------------------------------------------------------------------------------------------
# Checking
# ---------------------------------------------------------------------------------------------

def _requirements(eq: Equation) -> list[Equation]:
    needed, stack = set(), list(eq.requires)
    while stack:
        eq_id = stack.pop()
        if eq_id not in needed:
            needed.add(eq_id)
            stack.extend(EQUATIONS[eq_id].requires)
    return [e for e in CONSTRAINTS + OBJECTIVES if e.id in needed]


def empty_model(inst: Instance, targets: Targets) -> VrpModel:
    m = new_model(inst)
    m.targets = targets
    return m


def _fixings(m: VrpModel, s: Solution) -> list[tuple[cp_model.IntVar, int]]:
    out = [(x, int(v in s.used)) for v, x in m.used.items()]
    out += [(x, int(k in s.y)) for k, x in m.y.items()]
    out += [(x, int(k in s.arcs)) for k, x in m.a.items()]
    out += [(x, int(k in s.z)) for k, x in m.z.items()]
    out += [(x, int(k in s.w)) for k, x in m.w.items()]
    out += [(x, s.T.get(u, 0)) for u, x in m.T.items()]
    out += [(x, s.dep[v]) for v, x in m.dep.items()]
    out += [(x, s.ret[v]) for v, x in m.ret.items()]
    return out


def _solve(m: VrpModel, s: Solution, objective=None, maximize=False):
    if objective is None:
        m.model.ClearObjective()
    elif maximize:
        m.model.Maximize(objective)
    else:
        m.model.Minimize(objective)
    fixed = m.model.clone()
    proto = fixed.proto
    for var, value in _fixings(m, s):
        dom = proto.variables[var.index].domain
        dom.clear()
        dom.extend([value, value])
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.max_time_in_seconds = 60
    status = solver.Solve(fixed)
    if status not in SOLVED + (cp_model.INFEASIBLE, cp_model.MODEL_INVALID):
        raise RuntimeError(f"solver status {solver.StatusName(status)}")
    if status == cp_model.MODEL_INVALID:
        raise RuntimeError("MODEL_INVALID")
    return solver, status


def _compare(expected: dict, solver, outputs: dict) -> list[str]:
    diffs = []
    for name, want in expected.items():
        if name not in outputs:
            diffs.append(f"{name}: missing output")
            continue
        got = solver.Value(outputs[name])
        if got != want:
            diffs.append(f"{name}: expected {want}, got {got}")
    extra = set(outputs) - set(expected)
    if extra:
        diffs.append(f"unexpected outputs {sorted(extra)[:5]}")
    return diffs


def check_equation(eq_id: str, impl: Callable | None = None, *, samples: int = 40, seed: int = 0) -> Result:
    eq, check = EQUATIONS[eq_id], CHECKS[eq_id]
    start = time.time()
    inst, base, targets = reference()
    m = empty_model(inst, targets)
    for req in _requirements(eq):
        req.fn(m)
    objective = (impl or eq.fn)(m)
    if check.kind == "objective" and objective is None:
        raise ValueError(f"{eq_id}: an objective function must return the expression to minimise")
    outputs = check.outputs(m) if check.outputs else {}

    result = Result(eq_id)
    for s in solutions(inst, base, check, samples, seed, targets):
        expected = check.oracle(inst, s, targets) if check.oracle is oracles.o6 else check.oracle(inst, s)
        result.samples += 1
        if check.kind == "restriction":
            _, status = _solve(m, s)
            feasible = status in SOLVED
            key = "violated" if expected else "feasible"
            result.outcomes[key] = result.outcomes.get(key, 0) + 1
            if feasible != (not expected):
                detail = "; ".join(expected[:3]) if expected else "no violation expected"
                result.failures.append(f"[{s.label}] CP-SAT {'feasible' if feasible else 'infeasible'}, "
                                       f"oracle: {detail}")
            continue
        target = objective if check.kind == "objective" else cp_model.LinearExpr.Sum(list(outputs.values()))
        solver, status = _solve(m, s, target)
        if expected is None:
            result.outcomes["infeasible"] = result.outcomes.get("infeasible", 0) + 1
            if status in SOLVED:
                result.failures.append(f"[{s.label}] oracle: infeasible, CP-SAT found a solution")
            continue
        result.outcomes["feasible"] = result.outcomes.get("feasible", 0) + 1
        if status not in SOLVED:
            result.failures.append(f"[{s.label}] oracle: feasible, CP-SAT infeasible")
            continue
        if check.kind == "objective":
            if round(solver.ObjectiveValue()) != expected:
                result.failures.append(f"[{s.label}] optimum expected {expected}, got {solver.ObjectiveValue():.0f}")
            continue
        diffs = _compare(expected, solver, outputs)
        if check.kind == "value" and not diffs:
            solver, status = _solve(m, s, target, maximize=True)
            diffs = [f"(maximised) {d}" for d in _compare(expected, solver, outputs)]
        if diffs:
            result.failures.append(f"[{s.label}] " + "; ".join(diffs[:3]))
    result.seconds = time.time() - start
    return result


def load_function(spec: str) -> Callable:
    path, _, name = spec.partition(":")
    module_spec = importlib.util.spec_from_file_location(f"candidate_{abs(hash(path))}", path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return getattr(module, name)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify equations of the parcel-locker model one by one.")
    ap.add_argument("equation", nargs="?", choices=sorted(EQUATIONS))
    ap.add_argument("--impl", help="file.py:function replacing the reference implementation")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--list", action="store_true", help="list the equations")
    ap.add_argument("--samples", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--show", type=int, default=3, help="failures to print per equation")
    ap.add_argument("--json", action="store_true", help="print one JSON line per equation")
    ap.add_argument("--make-reference", action="store_true")
    args = ap.parse_args(argv)
    if args.make_reference:
        data = make_reference()
        print(f"reference written to {REFERENCE_FILE} (targets {data['targets']})")
        return 0
    if args.list:
        for eq in CONSTRAINTS + OBJECTIVES:
            print(f"{eq.id:3} {CHECKS[eq.id].kind:11} {eq.name}")
        return 0
    if not args.all and not args.equation:
        ap.error("give an equation id, --all or --list")
    ids = list(EQUATIONS) if args.all else [args.equation]
    try:
        impl = load_function(args.impl) if args.impl else None
    except Exception as exc:                  # syntax error, missing function, failing import ...
        message = f"cannot load {args.impl}: {type(exc).__name__}: {exc}"
        print(json.dumps({"equation": ids[0], "passed": False, "samples": 0, "outcomes": {},
                          "failures": [message], "seconds": 0}) if args.json else message)
        return 1
    ok = True
    for eq_id in ids:
        try:
            r = check_equation(eq_id, impl, samples=args.samples, seed=args.seed)
        except Exception as exc:              # an implementation may raise while building the model
            r = Result(eq_id, failures=[f"error while building or solving: {type(exc).__name__}: {exc}"])
        if args.json:
            print(json.dumps({"equation": eq_id, "passed": r.passed, "samples": r.samples, "outcomes": r.outcomes,
                              "failures": r.failures, "seconds": round(r.seconds, 2)}), flush=True)
        else:
            print(r.summary(), flush=True)
            for f in r.failures[: args.show]:
                print("   ", f)
        ok &= r.passed
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
