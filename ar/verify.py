"""Check one equation of the aircraft-recovery model in isolation (as rostering/verify.py).

The model contains only the decision variables and the equation under test. All decisions are
fixed to many solutions of a small instance (the reference solution, re-timed solutions and
random mutations) and CP-SAT's behaviour is compared with the oracle in ar/oracles.py:

* restriction - CP-SAT finds the fixed solution feasible exactly when the oracle reports no violation,
* objective   - the optimum of the returned objective equals the oracle value.

    uv run python -m ar.verify --all
    uv run python -m ar.verify R4 --impl candidate.py:r4_ground_time
    uv run python -m ar.verify --make-reference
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
from .data import ROOT, Instance, load
from .equations import CONSTRAINTS, EQUATIONS, OBJECTIVES
from .model import ArModel, new_model
from .oracles import Solution, pair

INSTANCE = "small_s2027_c1006_d90"        # 6 aircraft, 30 flights, 90-min closure of the hub
REFERENCE_FILE = ROOT / "tests" / "golden" / "ar_reference.json"
SOLVED = (cp_model.OPTIMAL, cp_model.FEASIBLE)


@dataclass(frozen=True)
class Check:
    kind: str                                 # restriction | objective
    oracle: Callable
    outputs: Callable | None = None


CHECKS: dict[str, Check] = {
    **{k: Check("restriction", fn) for k, fn in oracles.RESTRICTIONS.items()},
    **{k: Check("objective", fn) for k, fn in oracles.OBJECTIVES.items()},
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

def make_reference(path: Path = REFERENCE_FILE, seconds: float = 60) -> dict:
    from .solve import solve

    inst = load(INSTANCE)
    out = solve(inst, "O2", seconds)            # total delay: the optimum swaps aircraft, O1 would not
    data = {"instance": INSTANCE, "status": out.status, "O1": oracles.o1(inst, out.solution),
            "O2": out.objective, "solution": out.solution.to_json()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1))
    return data


def reference() -> tuple[Instance, Solution]:
    data = json.loads(REFERENCE_FILE.read_text()) if REFERENCE_FILE.exists() else make_reference()
    return load(data["instance"]), Solution.from_json(data["solution"], "reference")


# ---------------------------------------------------------------------------------------------
# Solutions: re-timing and mutations
# ---------------------------------------------------------------------------------------------

def sync(inst: Instance, s: Solution) -> Solution:
    """Arrival = departure + duration and delay = time - schedule for every event."""
    for e in inst.departures:
        s.t[inst.arrival(e)] = s.t[e] + inst.duration(e)
    for e in inst.events:
        s.d[e] = s.t[e] - inst.sched[e]
    return s


def retime(inst: Instance, s: Solution) -> Solution:
    """Earliest times for the swaps of ``s``: ground time of the slot's aircraft, swap window and
    every closure (for all flights); delays and arrivals follow."""
    t = s.copy(s.label + " + retime")
    t.t = dict(inst.sched)
    holder = {}                                         # slot -> flight (first active literal)
    for e in inst.departures:
        flights = t.in_slot(inst, e)
        holder[e] = flights[0] if flights else e
    for _ in range(200):
        changed = False
        for e in inst.departures:
            f = e
            if inst.flight[f] is None:
                continue
            new = t.t[f]
            for cl in inst.closures:
                for port, off in ((inst.origin(f), 0), (inst.destination(f), inst.duration(f))):
                    if port == cl["airport"] and cl["start"] <= new + off < cl["end"]:
                        new = cl["end"] - off
            if new != t.t[f]:
                t.t[f], changed = new, True
        for i in inst.routes:
            slots = list(range(2, inst.n_events[i], 2))
            for j, j2 in zip(slots, slots[1:]):
                f, g = holder[(i, j)], holder[(i, j2)]
                need = t.t[f] + inst.duration(f) + inst.tat[i]
                if t.t[g] < need:
                    t.t[g], changed = need, True
        for e, f in t.x:
            if e != f and abs(t.t[e] - t.t[f]) > inst.delta:
                lo = e if t.t[e] < t.t[f] else f
                t.t[lo] = max(t.t[e], t.t[f]) - inst.delta
                changed = True
        if not changed:
            break
    return sync(inst, t)


def _slots_of(s: Solution, e) -> list:
    return [p for p in s.x if e in p]


def mutate(inst: Instance, base: Solution, rng: random.Random) -> Solution:
    s = base.copy()
    names = []
    flights = [e for e in inst.departures if inst.flight[e] is not None]
    for _ in range(rng.randint(1, 3)):
        op = rng.randrange(12)
        if op == 0:                                                     # shift a flight
            e = rng.choice(flights)
            k = rng.choice([-1, 1]) * rng.randint(1, 120)
            s.t[e] = max(inst.sched[e], s.t[e] + k)
            s.t[inst.arrival(e)] = s.t[e] + inst.duration(e)
            name = "shift flight"
        elif op == 1:                                                   # shift an arrival only
            e = inst.arrival(rng.choice(flights))
            s.t[e] += rng.choice([-1, 1]) * rng.randint(1, 30)
            name = "shift arrival"
        elif op == 2:                                                   # wrong delay value
            e = rng.choice(inst.events)
            s.d[e] += rng.choice([-1, 1]) * rng.randint(1, 30)
            name = "delay value"
        elif op == 3 and inst.pairs:                                    # activate a reciprocal swap
            e, f = rng.choice(inst.pairs)
            s.x = {p for p in s.x if e not in p and f not in p} | {pair(e, f)}
            for g in {q for p in base.x if e in p or f in p for q in p} - {e, f}:
                if not any(g in p for p in s.x):
                    s.x.add((g, g))
            name = "swap on"
        elif op == 4:                                                   # undo the swaps of a slot
            e = rng.choice(flights)
            for p in _slots_of(s, e):
                s.x.discard(p)
                s.x |= {(q, q) for q in p}
            name = "swap off"
        elif op == 5:                                                   # a second literal in a slot
            e = rng.choice(flights)
            f = rng.choice(inst.partners[e])
            s.x.add(pair(e, f))
            name = "extra literal"
        elif op == 6:                                                   # empty slot
            e = rng.choice(flights)
            for p in _slots_of(s, e):
                s.x.discard(p)
            name = "empty slot"
        elif op == 7:                                                   # into a closure
            cl = rng.choice(inst.closures)
            at = [e for e in inst.events if e[1] >= 2 and inst.airport[e] == cl["airport"]]
            e = rng.choice(at)
            dep = (e[0], e[1] - e[1] % 2)
            off = inst.sched[e] - inst.sched[dep]
            s.t[dep] = max(inst.sched[dep], rng.randint(cl["start"], cl["end"] - 1) - off)
            s.t[inst.arrival(dep)] = s.t[dep] + inst.duration(dep)
            name = "into closure"
        elif op == 8:                                                   # delay above the maximum
            e = rng.choice(inst.departures)
            s.t[e] = inst.sched[e] + inst.max_delay[e] + rng.randint(1, 60)
            s.t[inst.arrival(e)] = s.t[e] + inst.duration(e)
            name = "above max delay"
        elif op == 9:                                                   # short ground time
            i = rng.choice(inst.routes)
            slots = list(range(2, inst.n_events[i], 2))
            if len(slots) >= 2:
                j = rng.choice(slots[:-1])
                f = (s.in_slot(inst, (i, j)) or [(i, j)])[0]
                g = (s.in_slot(inst, (i, j + 2)) or [(i, j + 2)])[0]
                s.t[g] = max(inst.sched[g], s.t[inst.arrival(f)] + inst.tat[i] - rng.randint(1, inst.tat[i]))
                s.t[inst.arrival(g)] = s.t[g] + inst.duration(g)
            name = "short ground time"
        elif op == 10:                                                  # swap window exceeded
            sw = [p for p in s.x if p[0] != p[1]] or [pair(*rng.choice(inst.pairs))]
            e, f = rng.choice(sw)
            s.x.add(pair(e, f))
            s.t[f] = s.t[e] + inst.delta + rng.randint(1, 60)
            s.t[inst.arrival(f)] = s.t[f] + inst.duration(f)
            name = "outside swap window"
        else:                                                           # move an anchor
            i = rng.choice(inst.routes)
            s.t[(i, 0)] += rng.randint(1, 30)
            name = "move anchor"
        names.append(name)
    r = rng.random()
    if r < 0.3:
        s = retime(inst, s)
        names.append("retime")
    elif r < 0.6:
        s = sync(inst, s)
        names.append("sync")
    s.label = ", ".join(names)
    return s


def solutions(inst: Instance, base: Solution, check: Check, n: int, seed: int) -> list[Solution]:
    rng = random.Random(seed)
    out = [base, retime(inst, base)]
    pool = [mutate(inst, base, rng) for _ in range(12 * n)]
    if check.kind == "restriction":
        bad = [s for s in pool if check.oracle(inst, s)]
        good = [s for s in pool if not check.oracle(inst, s)]
        out += bad[: n // 2]
        out += good[: n - len(out)]
        out += bad[n // 2: n // 2 + n - len(out)]
    else:
        out += pool[: n - len(out)]
    return out[:n]


# ---------------------------------------------------------------------------------------------
# Checking
# ---------------------------------------------------------------------------------------------

def _fixings(m: ArModel, s: Solution) -> list:
    out = [(v, s.t[e]) for e, v in m.t.items()]
    out += [(v, s.d[e]) for e, v in m.d.items()]
    out += [(v, int(pair(e, f) in s.x)) for (e, f), v in m.x.items()]
    return out


def _solve(m: ArModel, s: Solution, objective=None):
    if objective is None:
        m.model.ClearObjective()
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
    if status == cp_model.MODEL_INVALID:
        raise RuntimeError("MODEL_INVALID")
    if status not in SOLVED + (cp_model.INFEASIBLE,):
        raise RuntimeError(f"solver status {solver.StatusName(status)}")
    return solver, status


def check_equation(eq_id: str, impl: Callable | None = None, *, samples: int = 40, seed: int = 0) -> Result:
    eq, check = EQUATIONS[eq_id], CHECKS[eq_id]
    start = time.time()
    inst, base = reference()
    m = new_model(inst)
    objective = (impl or eq.fn)(m)
    if check.kind == "objective" and objective is None:
        raise ValueError(f"{eq_id}: an objective function must return the expression to minimise")
    result = Result(eq_id)
    for s in solutions(inst, base, check, samples, seed):
        expected = check.oracle(inst, s)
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
        solver, status = _solve(m, s, objective)
        result.outcomes["feasible"] = result.outcomes.get("feasible", 0) + 1
        if status not in SOLVED:
            result.failures.append(f"[{s.label}] CP-SAT infeasible, oracle value {expected}")
        elif round(solver.ObjectiveValue()) != expected:
            result.failures.append(f"[{s.label}] optimum expected {expected}, got {solver.ObjectiveValue():.0f}")
    result.seconds = time.time() - start
    return result


def load_function(spec: str) -> Callable:
    path, _, name = spec.partition(":")
    module_spec = importlib.util.spec_from_file_location(f"candidate_{abs(hash(path))}", path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return getattr(module, name)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify equations of the aircraft-recovery model one by one.")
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
        print(f"reference written to {REFERENCE_FILE} ({data['status']}, O2 = {data['O2']}, O1 = {data['O1']})")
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
