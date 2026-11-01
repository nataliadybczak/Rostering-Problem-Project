"""Every equation of the parcel-locker routing model as a separate function.

Contract of an equation function: ``fn(m: VrpModel) -> None`` (constraints) or
``-> linear expression`` (objectives). It reads only

* ``m.model`` - the CpModel to add constraints and variables to,
* the decision variables ``m.used, m.y, m.vis, m.a, m.T, m.dep, m.ret, m.z, m.w`` (vrp/model.py),
* ``m.inst`` - the instance (vrp/data.py, integer units),
* the outputs of the equations listed in ``requires``,

and stores its own outputs in the ``VrpModel`` fields named in ``outputs``. Each function can be
checked alone with ``python -m vrp.verify <ID> --impl file.py:function``.
The mathematical form of each equation is in its docstring and in docs/MODEL_VRP.md.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ortools.sat.python import cp_model

from .data import DAY, SIZES
from .model import VrpModel


def _sum(terms) -> cp_model.LinearExpr:
    return cp_model.LinearExpr.Sum(list(terms))


# =============================================================================================
# Routing
# =============================================================================================

def r1_one_van_per_visit(m: VrpModel) -> None:
    """sum_v y[v,u] <= 1 for every visit u: a visit is made by at most one van."""
    for u in m.inst.visits:
        m.model.Add(_sum(m.y[v, u] for v in m.inst.vans) <= 1)


def r2_tour(m: VrpModel) -> None:
    """AddCircuit per van over arcs a[v,i,j], with loop literals not y[v,u] (visit u) and not used[v] (depot)."""
    inst = m.inst
    for v in inst.vans:
        arcs = [(i, j, m.a[v, i, j]) for i in inst.nodes for j in inst.nodes if i != j]
        arcs += [(inst.node[u], inst.node[u], m.y[v, u].Not()) for u in inst.visits]
        arcs.append((0, 0, m.used[v].Not()))
        m.model.AddCircuit(arcs)


def r3_van_used(m: VrpModel) -> None:
    """y[v,u] <= used[v] for every u, and used[v] <= sum_u y[v,u]: a van is used iff it makes a visit."""
    for v in m.inst.vans:
        for u in m.inst.visits:
            m.model.Add(m.y[v, u] <= m.used[v])
        m.model.Add(m.used[v] <= _sum(m.y[v, u] for u in m.inst.visits))


def r4_time(m: VrpModel) -> None:
    """Time along the tour: a[v,0,j] => T[j] >= dep[v] + tau[0,j];  a[v,i,j] => T[j] >= T[i] + s[i] + tau[i,j];
    a[v,i,0] => ret[v] >= T[i] + s[i] + tau[i,0]  (i, j visits; s from D1)."""
    inst = m.inst
    at = {inst.node[u]: u for u in inst.visits}
    for v in inst.vans:
        for i in inst.nodes:
            for j in inst.nodes:
                if i == j:
                    continue
                lit = m.a[v, i, j]
                if i == 0:
                    m.model.Add(m.T[at[j]] >= m.dep[v] + inst.tau[0][j]).OnlyEnforceIf(lit)
                elif j == 0:
                    m.model.Add(m.ret[v] >= m.T[at[i]] + m.service[at[i]] + inst.tau[i][0]).OnlyEnforceIf(lit)
                else:
                    m.model.Add(m.T[at[j]] >= m.T[at[i]] + m.service[at[i]] + inst.tau[i][j]).OnlyEnforceIf(lit)


def r5_opening_hours(m: VrpModel) -> None:
    """vis[u] => open[l] <= T[u] and T[u] + s[u] <= close[l] for every visit u = (l, n)."""
    inst = m.inst
    for u in inst.visits:
        l = u[0]
        m.model.Add(m.T[u] >= inst.open[l]).OnlyEnforceIf(m.vis[u])
        m.model.Add(m.T[u] + m.service[u] <= inst.close[l]).OnlyEnforceIf(m.vis[u])


def r6_shift(m: VrpModel) -> None:
    """dep[v] >= start[v];  ret[v] <= end[v] + ot[v];  ot[v] in [0, OTmax]  (overtime slack, output ot)."""
    inst = m.inst
    for v in inst.vans:
        m.ot[v] = m.model.NewIntVar(0, inst.ot_max, f"ot_{v}")
        m.model.Add(m.dep[v] >= inst.start[v])
        m.model.Add(m.ret[v] <= inst.end[v] + m.ot[v])


def r7_visit_order(m: VrpModel) -> None:
    """vis[l,n+1] <= vis[l,n];  vis[l,n+1] => T[l,n+1] >= T[l,n] + s[l,n]: slots used in order, no overlap."""
    inst = m.inst
    for l in inst.lockers:
        for n in range(1, inst.max_visits[l]):
            prev, nxt = (l, n), (l, n + 1)
            m.model.Add(m.vis[nxt] <= m.vis[prev])
            m.model.Add(m.T[nxt] >= m.T[prev] + m.service[prev]).OnlyEnforceIf(m.vis[nxt])


def r8_symmetry(m: VrpModel) -> None:
    """used[v] >= used[v'] for consecutive vans v, v' of the same type (in the order of inst.vans)."""
    inst = m.inst
    for t in sorted(set(inst.vtype.values())):
        same = [v for v in inst.vans if inst.vtype[v] == t]
        for v, w in zip(same, same[1:]):
            m.model.Add(m.used[v] >= m.used[w])


# =============================================================================================
# Vehicle knapsack
# =============================================================================================

def k1_deliver_once(m: VrpModel) -> None:
    """sum_u z[p,u] <= 1 for every parcel p."""
    for p in m.inst.parcels:
        m.model.Add(_sum(m.z[p, u] for u in m.inst.visits) <= 1)


def k2_express(m: VrpModel) -> None:
    """sum_u z[p,u] = 1 for every express parcel p."""
    for p in sorted(m.inst.express):
        m.model.Add(_sum(m.z[p, u] for u in m.inst.visits) == 1)


def k3_visited(m: VrpModel) -> None:
    """z[p,u] <= vis[u]: a parcel is delivered only at a visit that takes place."""
    for p in m.inst.parcels:
        for u in m.inst.visits:
            m.model.Add(m.z[p, u] <= m.vis[u])


def _load_by_van(m: VrpModel, amount: dict[str, int], cap: dict[str, int], name: str) -> None:
    inst = m.inst
    for v in inst.vans:
        parts = []
        for u in inst.visits:
            at_u = _sum(amount[p] * m.z[p, u] for p in inst.parcels)
            q = m.model.NewIntVar(0, sum(amount.values()), f"{name}_{v}_{u[0]}_{u[1]}")
            m.model.Add(q >= at_u).OnlyEnforceIf(m.y[v, u])
            parts.append(q)
        m.model.Add(_sum(parts) <= cap[v])


def k4_volume(m: VrpModel) -> None:
    """sum_u y[v,u] * sum_p vol[p] z[p,u] <= Q[v] for every van v (linearised with q[v,u] >= load, if y[v,u])."""
    _load_by_van(m, m.inst.vol, m.inst.Q, "q")


def k5_payload(m: VrpModel) -> None:
    """sum_u y[v,u] * sum_p wt[p] z[p,u] <= W[v] for every van v (linearised as K4)."""
    _load_by_van(m, m.inst.wt, m.inst.W, "g")


def k6_no_empty_visit(m: VrpModel) -> None:
    """vis[u] <= sum_p z[p,u]: a visit that takes place delivers at least one parcel."""
    for u in m.inst.visits:
        m.model.Add(m.vis[u] <= _sum(m.z[p, u] for p in m.inst.parcels))


# =============================================================================================
# Locker knapsack
# =============================================================================================

def l1_compartment(m: VrpModel) -> None:
    """sum_{k >= size[p]} w[p,u,k] = z[p,u];  w[p,u,k] = 0 for k < size[p]."""
    inst = m.inst
    for p in inst.parcels:
        fits = inst.fits(p)
        for u in inst.visits:
            m.model.Add(_sum(m.w[p, u, k] for k in fits) == m.z[p, u])
            for k in SIZES:
                if k not in fits:
                    m.model.Add(m.w[p, u, k] == 0)


def l2_compartment_capacity(m: VrpModel) -> None:
    """vis[l,n] => H * sum_{n' <= n} sum_p w[p,(l,n'),k] <= H * free[l,k] + pick[l,k] * (T[l,n] - T0)."""
    inst = m.inst
    for l in inst.lockers:
        for n in range(1, inst.max_visits[l] + 1):
            for k in SIZES:
                filled = _sum(m.w[p, (l, j), k] for p in inst.parcels for j in range(1, n + 1))
                m.model.Add(inst.H * filled <= inst.H * inst.free[l, k] + inst.pick[l, k] * (m.T[l, n] - inst.T0)
                            ).OnlyEnforceIf(m.vis[l, n])


def l3_allowed_lockers(m: VrpModel) -> None:
    """z[p,(l,n)] = 0 unless l is the home locker of p or one of its alternatives."""
    inst = m.inst
    for p in inst.parcels:
        allowed = set(inst.locations(p))
        for u in inst.visits:
            if u[0] not in allowed:
                m.model.Add(m.z[p, u] == 0)


# =============================================================================================
# Definitions
# =============================================================================================

def d1_service_time(m: VrpModel) -> None:
    """s[u] = sigma0 * vis[u] + sigma1 * sum_p z[p,u]  (output service)."""
    inst = m.inst
    bound = inst.sigma0 + inst.sigma1 * len(inst.parcels)
    for u in inst.visits:
        s = m.model.NewIntVar(0, bound, f"s_{u[0]}_{u[1]}")
        m.model.Add(s == inst.sigma0 * m.vis[u] + inst.sigma1 * _sum(m.z[p, u] for p in inst.parcels))
        m.service[u] = s


def d2_duration(m: VrpModel) -> None:
    """dur[v] = ret[v] - dep[v]  (output dur)."""
    for v in m.inst.vans:
        d = m.model.NewIntVar(-DAY, DAY, f"dur_{v}")
        m.model.Add(d == m.ret[v] - m.dep[v])
        m.dur[v] = d


def d3_redirected(m: VrpModel) -> None:
    """redir = sum_p sum_{u = (l,n), l != home[p]} z[p,u]  (output redir)."""
    inst = m.inst
    r = m.model.NewIntVar(0, len(inst.parcels), "redir")
    m.model.Add(r == _sum(m.z[p, u] for p in inst.parcels for u in inst.visits if u[0] != inst.home[p]))
    m.redir = r


# =============================================================================================
# Objectives
# =============================================================================================

def o1_transport_cost(m: VrpModel):
    """sum_v fixed[v] used[v] + sum_v sum_{i != j} floor(cost_km[v] * dist[i,j] / 1000) a[v,i,j]  (grosze)."""
    inst = m.inst
    expr = _sum(inst.fixed[v] * m.used[v] for v in inst.vans) + _sum(
        (inst.cost_km[v] * inst.dist[i][j] // 1000) * m.a[v, i, j] for (v, i, j) in m.a)
    m.objectives["O1"] = expr
    return expr


def o2_lost_value(m: VrpModel):
    """sum_{p not express} value[p] * (1 - sum_u z[p,u])."""
    inst = m.inst
    expr = _sum(inst.value[p] * (1 - _sum(m.z[p, u] for u in inst.visits))
                for p in inst.parcels if p not in inst.express)
    m.objectives["O2"] = expr
    return expr


def o3_redirections(m: VrpModel):
    """redir (from D3)."""
    m.objectives["O3"] = m.redir
    return m.redir


def o4_balance(m: VrpModel):
    """max_{v used} dur[v] - min_{v used} dur[v]  (0 if no van is used)."""
    inst = m.inst
    hi = m.model.NewIntVar(-DAY, DAY, "dur_max")
    lo = m.model.NewIntVar(-DAY, DAY, "dur_min")
    for v in inst.vans:
        m.model.Add(hi >= m.dur[v]).OnlyEnforceIf(m.used[v])
        m.model.Add(lo <= m.dur[v]).OnlyEnforceIf(m.used[v])
    m.model.Add(hi >= lo)
    expr = hi - lo
    m.objectives["O4"] = expr
    return expr


def o5_overtime(m: VrpModel):
    """sum_v ot[v] (from R6)."""
    expr = _sum(m.ot[v] for v in m.inst.vans)
    m.objectives["O5"] = expr
    return expr


def o6_compromise(m: VrpModel):
    """Chebyshev compromise: minimise Z, Z >= 0, Z in [0, 100 S],
    Z >= (O_i - ideal_i) * floor(S / (nadir_i - ideal_i)) for i in O1..O5 with nadir_i > ideal_i
    (S = targets.scale; O1..O5 from the objective equations, targets = m.targets)."""
    t = m.targets
    Z = m.model.NewIntVar(0, 100 * t.scale, "Z")
    for key in ("O1", "O2", "O3", "O4", "O5"):
        span = t.nadir[key] - t.ideal[key]
        if span > 0:
            m.model.Add(Z >= (m.objectives[key] - t.ideal[key]) * (t.scale // span))
    return Z


# =============================================================================================
# Registry
# =============================================================================================

@dataclass(frozen=True)
class Equation:
    id: str
    name: str
    fn: Callable
    kind: str                                   # "constraint" or "objective"
    requires: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()

    @property
    def summary(self) -> str:
        return (self.fn.__doc__ or "").strip().splitlines()[0]


CONSTRAINTS: list[Equation] = [
    Equation("D1", "service time", d1_service_time, "constraint", outputs=("service",)),
    Equation("D2", "route duration", d2_duration, "constraint", outputs=("dur",)),
    Equation("D3", "redirected parcels", d3_redirected, "constraint", outputs=("redir",)),
    Equation("R1", "one van per visit", r1_one_van_per_visit, "constraint"),
    Equation("R2", "single tour per van", r2_tour, "constraint"),
    Equation("R3", "van used iff it visits", r3_van_used, "constraint"),
    Equation("R4", "time along the tour", r4_time, "constraint", requires=("D1",)),
    Equation("R5", "opening hours", r5_opening_hours, "constraint", requires=("D1",)),
    Equation("R6", "shift with overtime slack", r6_shift, "constraint", outputs=("ot",)),
    Equation("R7", "order of repeat visits", r7_visit_order, "constraint", requires=("D1",)),
    Equation("R8", "symmetry breaking", r8_symmetry, "constraint"),
    Equation("K1", "delivered at most once", k1_deliver_once, "constraint"),
    Equation("K2", "express delivered", k2_express, "constraint"),
    Equation("K3", "delivery at a visit that takes place", k3_visited, "constraint"),
    Equation("K4", "van volume", k4_volume, "constraint"),
    Equation("K5", "van payload", k5_payload, "constraint"),
    Equation("K6", "no empty visit", k6_no_empty_visit, "constraint"),
    Equation("L1", "compartment that fits", l1_compartment, "constraint"),
    Equation("L2", "free compartments over time", l2_compartment_capacity, "constraint"),
    Equation("L3", "home or alternative locker", l3_allowed_lockers, "constraint"),
]

OBJECTIVES: list[Equation] = [
    Equation("O1", "transport cost", o1_transport_cost, "objective", outputs=("objectives",)),
    Equation("O2", "value of undelivered parcels", o2_lost_value, "objective", outputs=("objectives",)),
    Equation("O3", "redirected parcels", o3_redirections, "objective", requires=("D3",), outputs=("objectives",)),
    Equation("O4", "balance of route durations", o4_balance, "objective", requires=("D2",), outputs=("objectives",)),
    Equation("O5", "overtime", o5_overtime, "objective", requires=("R6",), outputs=("objectives",)),
    Equation("O6", "Chebyshev compromise", o6_compromise, "objective", requires=("O1", "O2", "O3", "O4", "O5")),
]

EQUATIONS: dict[str, Equation] = {eq.id: eq for eq in CONSTRAINTS + OBJECTIVES}


def add_constraints(m: VrpModel, implementations: dict[str, Callable] | None = None) -> None:
    """Add all constraints (definitions first); ``implementations`` replaces chosen equations."""
    implementations = implementations or {}
    for eq in CONSTRAINTS:
        implementations.get(eq.id, eq.fn)(m)
