"""Independent oracles of the equations: plain Python on a fixed solution, no CP-SAT.

A ``Solution`` fixes every decision variable of vrp/model.py. For each equation the oracle
returns

* restriction - the list of violations (empty = satisfied),
* value / minimum - the outputs the equation must define, or ``None`` if no values exist,
* objective - the optimal value of the objective with the decisions fixed, or ``None``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .data import SIZES, Instance

Visit = tuple[str, int]


@dataclass
class Solution:
    used: set[str] = field(default_factory=set)
    y: set[tuple[str, Visit]] = field(default_factory=set)
    arcs: set[tuple[str, int, int]] = field(default_factory=set)
    T: dict[Visit, int] = field(default_factory=dict)
    dep: dict[str, int] = field(default_factory=dict)
    ret: dict[str, int] = field(default_factory=dict)
    z: set[tuple[str, Visit]] = field(default_factory=set)
    w: set[tuple[str, Visit, str]] = field(default_factory=set)
    label: str = ""

    def copy(self, label: str | None = None) -> "Solution":
        return Solution(set(self.used), set(self.y), set(self.arcs), dict(self.T), dict(self.dep), dict(self.ret),
                        set(self.z), set(self.w), self.label if label is None else label)

    def to_json(self) -> dict:
        return {"used": sorted(self.used), "y": sorted([v, l, n] for v, (l, n) in self.y),
                "arcs": sorted(list(a) for a in self.arcs),
                "T": sorted([l, n, t] for (l, n), t in self.T.items()),
                "dep": self.dep, "ret": self.ret, "z": sorted([p, l, n] for p, (l, n) in self.z),
                "w": sorted([p, l, n, k] for p, (l, n), k in self.w)}

    @classmethod
    def from_json(cls, d: dict, label: str = "") -> "Solution":
        return cls(set(d["used"]), {(v, (l, n)) for v, l, n in d["y"]}, {tuple(a) for a in d["arcs"]},
                   {(l, n): t for l, n, t in d["T"]}, dict(d["dep"]), dict(d["ret"]),
                   {(p, (l, n)) for p, l, n in d["z"]}, {(p, (l, n), k) for p, l, n, k in d["w"]}, label)


# ---------------------------------------------------------------------------------------------
# Derived quantities
# ---------------------------------------------------------------------------------------------

def vis(s: Solution, u: Visit) -> int:
    return int(any(u2 == u for _, u2 in s.y))


def service(inst: Instance, s: Solution, u: Visit) -> int:
    return inst.sigma0 * vis(s, u) + inst.sigma1 * sum(1 for _, u2 in s.z if u2 == u)


def time_of(s: Solution, u: Visit) -> int:
    return s.T.get(u, 0)


# ---------------------------------------------------------------------------------------------
# Restrictions
# ---------------------------------------------------------------------------------------------

def r1(inst: Instance, s: Solution) -> list[str]:
    out = []
    for u in inst.visits:
        vans = [v for v in inst.vans if (v, u) in s.y]
        if len(vans) > 1:
            out.append(f"visit {u} made by {vans}")
    return out


def r2(inst: Instance, s: Solution) -> list[str]:
    """AddCircuit semantics: the nodes without a true loop literal form exactly one circuit of the arcs."""
    out = []
    for v in inst.vans:
        active = ({0} if v in s.used else set()) | {inst.node[u] for u in inst.visits if (v, u) in s.y}
        arcs = [(i, j) for (w, i, j) in s.arcs if w == v]
        if not active:
            if arcs:
                out.append(f"{v}: arcs without active nodes")
            continue
        succ, pred = {}, {}
        for i, j in arcs:
            if i not in active or j not in active:
                out.append(f"{v}: arc {i}->{j} touches an inactive node")
            succ.setdefault(i, []).append(j)
            pred.setdefault(j, []).append(i)
        for i in active:
            if len(succ.get(i, [])) != 1 or len(pred.get(i, [])) != 1:
                out.append(f"{v}: node {i} has {len(succ.get(i, []))} out / {len(pred.get(i, []))} in arcs")
        if out:
            continue
        start = next(iter(active))
        seen, cur = {start}, succ[start][0]
        while cur != start:
            seen.add(cur)
            cur = succ[cur][0]
        if seen != active:
            out.append(f"{v}: subtour, circuit covers {len(seen)} of {len(active)} nodes")
    return out


def r3(inst: Instance, s: Solution) -> list[str]:
    out = []
    for v in inst.vans:
        visits = [u for u in inst.visits if (v, u) in s.y]
        if visits and v not in s.used:
            out.append(f"{v} visits {visits[0]} but is not used")
        if v in s.used and not visits:
            out.append(f"{v} used without visits")
    return out


def r4(inst: Instance, s: Solution) -> list[str]:
    out = []
    at = {inst.node[u]: u for u in inst.visits}
    for v, i, j in s.arcs:
        if i == 0:
            if time_of(s, at[j]) < s.dep[v] + inst.tau[0][j]:
                out.append(f"{v}: arrives at {at[j]} too early after leaving the depot")
        elif j == 0:
            if s.ret[v] < time_of(s, at[i]) + service(inst, s, at[i]) + inst.tau[i][0]:
                out.append(f"{v}: returns before finishing {at[i]}")
        elif time_of(s, at[j]) < time_of(s, at[i]) + service(inst, s, at[i]) + inst.tau[i][j]:
            out.append(f"{v}: {at[i]} -> {at[j]} too fast")
    return out


def r5(inst: Instance, s: Solution) -> list[str]:
    out = []
    for u in inst.visits:
        if vis(s, u):
            t, l = time_of(s, u), u[0]
            if t < inst.open[l] or t + service(inst, s, u) > inst.close[l]:
                out.append(f"visit {u} at {t} outside [{inst.open[l]}, {inst.close[l]}]")
    return out


def r7(inst: Instance, s: Solution) -> list[str]:
    out = []
    for l in inst.lockers:
        for n in range(1, inst.max_visits[l]):
            prev, nxt = (l, n), (l, n + 1)
            if vis(s, nxt) and not vis(s, prev):
                out.append(f"{nxt} used before {prev}")
            if vis(s, nxt) and time_of(s, nxt) < time_of(s, prev) + service(inst, s, prev):
                out.append(f"{nxt} overlaps {prev}")
    return out


def r8(inst: Instance, s: Solution) -> list[str]:
    out = []
    for t in sorted(set(inst.vtype.values())):
        same = [v for v in inst.vans if inst.vtype[v] == t]
        for v, w in zip(same, same[1:]):
            if w in s.used and v not in s.used:
                out.append(f"{w} used while {v} is not")
    return out


def k1(inst: Instance, s: Solution) -> list[str]:
    count = {}
    for p, _ in s.z:
        count[p] = count.get(p, 0) + 1
    return [f"{p} delivered {c} times" for p, c in count.items() if c > 1]


def k2(inst: Instance, s: Solution) -> list[str]:
    delivered = {}
    for p, _ in s.z:
        delivered[p] = delivered.get(p, 0) + 1
    return [f"express {p} delivered {delivered.get(p, 0)} times" for p in sorted(inst.express)
            if delivered.get(p, 0) != 1]


def k3(inst: Instance, s: Solution) -> list[str]:
    return [f"{p} delivered at {u}, which is not visited" for p, u in s.z if not vis(s, u)]


def _by_van(inst: Instance, s: Solution, amount: dict[str, int], cap: dict[str, int], what: str) -> list[str]:
    out = []
    for v in inst.vans:
        load = sum(amount[p] for p, u in s.z if (v, u) in s.y)
        if load > cap[v]:
            out.append(f"{v} carries {load} {what} > {cap[v]}")
    return out


def k4(inst: Instance, s: Solution) -> list[str]:
    return _by_van(inst, s, inst.vol, inst.Q, "dl")


def k5(inst: Instance, s: Solution) -> list[str]:
    return _by_van(inst, s, inst.wt, inst.W, "hg")


def k6(inst: Instance, s: Solution) -> list[str]:
    return [f"visit {u} delivers nothing" for u in inst.visits
            if vis(s, u) and not any(u2 == u for _, u2 in s.z)]


def l1(inst: Instance, s: Solution) -> list[str]:
    out = []
    for p in inst.parcels:
        fits = inst.fits(p)
        for u in inst.visits:
            sizes = [k for k in SIZES if (p, u, k) in s.w]
            if any(k not in fits for k in sizes):
                out.append(f"{p} (size {inst.size[p]}) in a compartment {sizes} at {u}")
            elif len(sizes) != int((p, u) in s.z):
                out.append(f"{p} at {u}: {len(sizes)} compartments, delivered {int((p, u) in s.z)}")
    return out


def l2(inst: Instance, s: Solution) -> list[str]:
    out = []
    for l in inst.lockers:
        for n in range(1, inst.max_visits[l] + 1):
            if not vis(s, (l, n)):
                continue
            for k in SIZES:
                filled = sum(1 for p, (l2_, n2), k2_ in s.w if l2_ == l and n2 <= n and k2_ == k)
                if inst.H * filled > inst.H * inst.free[l, k] + inst.pick[l, k] * (time_of(s, (l, n)) - inst.T0):
                    out.append(f"{l} visit {n}: {filled} compartments {k} filled, not enough free by then")
    return out


def l3(inst: Instance, s: Solution) -> list[str]:
    return [f"{p} delivered to {u[0]}, not home or alternative" for p, u in s.z if u[0] not in inst.locations(p)]


RESTRICTIONS = {"R1": r1, "R2": r2, "R3": r3, "R4": r4, "R5": r5, "R7": r7, "R8": r8,
                "K1": k1, "K2": k2, "K3": k3, "K4": k4, "K5": k5, "K6": k6, "L1": l1, "L2": l2, "L3": l3}


# ---------------------------------------------------------------------------------------------
# Definitions, slack and objectives
# ---------------------------------------------------------------------------------------------

def d1(inst: Instance, s: Solution) -> dict:
    return {f"s[{u}]": service(inst, s, u) for u in inst.visits}


def d2(inst: Instance, s: Solution) -> dict:
    return {f"dur[{v}]": s.ret[v] - s.dep[v] for v in inst.vans}


def d3(inst: Instance, s: Solution) -> dict:
    return {"redir": sum(1 for p, u in s.z if u[0] != inst.home[p])}


def r6(inst: Instance, s: Solution) -> dict | None:
    out = {}
    for v in inst.vans:
        if s.dep[v] < inst.start[v] or s.ret[v] - inst.end[v] > inst.ot_max:
            return None
        out[f"ot[{v}]"] = max(0, s.ret[v] - inst.end[v])
    return out


def o1(inst: Instance, s: Solution) -> int:
    return sum(inst.fixed[v] for v in s.used) + sum(inst.cost_km[v] * inst.dist[i][j] // 1000 for v, i, j in s.arcs)


def o2(inst: Instance, s: Solution) -> int:
    delivered = {}
    for p, _ in s.z:
        delivered[p] = delivered.get(p, 0) + 1
    return sum(inst.value[p] * (1 - delivered.get(p, 0)) for p in inst.parcels if p not in inst.express)


def o3(inst: Instance, s: Solution) -> int:
    return d3(inst, s)["redir"]


def o4(inst: Instance, s: Solution) -> int:
    durs = [s.ret[v] - s.dep[v] for v in inst.vans if v in s.used]
    return max(durs) - min(durs) if durs else 0


def o5(inst: Instance, s: Solution) -> int | None:
    ot = r6(inst, s)
    return None if ot is None else sum(ot.values())


def o6(inst: Instance, s: Solution, targets) -> int | None:
    values = {"O1": o1(inst, s), "O2": o2(inst, s), "O3": o3(inst, s), "O4": o4(inst, s), "O5": o5(inst, s)}
    if values["O5"] is None:
        return None
    z = 0
    for key, value in values.items():
        span = targets.nadir[key] - targets.ideal[key]
        if span > 0:
            z = max(z, (value - targets.ideal[key]) * (targets.scale // span))
    return z if z <= 100 * targets.scale else None


def check_solution(inst: Instance, s: Solution) -> dict[str, list[str]]:
    """Violations of every restriction, and of R6 (no admissible overtime)."""
    out = {k: fn(inst, s) for k, fn in RESTRICTIONS.items()}
    out["R6"] = [] if r6(inst, s) is not None else ["shift or overtime limit violated"]
    return out
