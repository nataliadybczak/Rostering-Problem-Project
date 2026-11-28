"""Parcel-locker model: every reference equation passes, typical wrong implementations fail."""
from __future__ import annotations

import pytest

from vrp import oracles
from vrp.data import SIZES
from vrp.equations import EQUATIONS, _sum
from vrp.verify import check_equation, reference


@pytest.mark.parametrize("eq_id", list(EQUATIONS))
def test_reference_passes(eq_id):
    result = check_equation(eq_id, samples=30)
    assert result.passed, result.failures[:3]


def test_reference_solution_is_admissible():
    inst, sol, _ = reference()
    assert not {k: v for k, v in oracles.check_solution(inst, sol).items() if v}


# --- wrong implementations (pitfalls of docs/MODEL_VRP.md, Sect. 7) ---------------------------

def r2_no_depot_loop(m):
    for v in m.inst.vans:
        arcs = [(i, j, m.a[v, i, j]) for i in m.inst.nodes for j in m.inst.nodes if i != j]
        arcs += [(m.inst.node[u], m.inst.node[u], m.y[v, u].Not()) for u in m.inst.visits]
        m.model.AddCircuit(arcs)


def r4_no_service(m):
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
                    m.model.Add(m.ret[v] >= m.T[at[i]] + inst.tau[i][0]).OnlyEnforceIf(lit)
                else:
                    m.model.Add(m.T[at[j]] >= m.T[at[i]] + inst.tau[i][j]).OnlyEnforceIf(lit)


def r5_no_service(m):
    for u in m.inst.visits:
        m.model.Add(m.T[u] >= m.inst.open[u[0]]).OnlyEnforceIf(m.vis[u])
        m.model.Add(m.T[u] <= m.inst.close[u[0]]).OnlyEnforceIf(m.vis[u])


def k2_at_most_once(m):
    for p in m.inst.express:
        m.model.Add(_sum(m.z[p, u] for u in m.inst.visits) <= 1)


def k4_unconditional(m):
    for v in m.inst.vans:
        m.model.Add(_sum(m.inst.vol[p] * m.z[p, u] for p in m.inst.parcels for u in m.inst.visits) <= m.inst.Q[v])


def l1_reversed(m):
    for p in m.inst.parcels:
        smaller = list(SIZES[: SIZES.index(m.inst.size[p]) + 1])
        for u in m.inst.visits:
            m.model.Add(_sum(m.w[p, u, k] for k in smaller) == m.z[p, u])
            for k in SIZES:
                if k not in smaller:
                    m.model.Add(m.w[p, u, k] == 0)


def l2_per_visit(m):
    inst = m.inst
    for l in inst.lockers:
        for n in range(1, inst.max_visits[l] + 1):
            for k in SIZES:
                filled = _sum(m.w[p, (l, n), k] for p in inst.parcels)
                m.model.Add(inst.H * filled <= inst.H * inst.free[l, k] + inst.pick[l, k] * (m.T[l, n] - inst.T0)
                            ).OnlyEnforceIf(m.vis[l, n])


def l2_no_release(m):
    inst = m.inst
    for l in inst.lockers:
        for n in range(1, inst.max_visits[l] + 1):
            for k in SIZES:
                filled = _sum(m.w[p, (l, j), k] for p in inst.parcels for j in range(1, n + 1))
                m.model.Add(filled <= inst.free[l, k]).OnlyEnforceIf(m.vis[l, n])


def o1_rounded_total(m):
    inst = m.inst
    return _sum(inst.fixed[v] * m.used[v] for v in inst.vans) + _sum(
        round(inst.cost_km[v] * inst.dist[i][j] / 1000) * m.a[v, i, j] for (v, i, j) in m.a)


def o2_includes_express(m):
    inst = m.inst
    return _sum(inst.value[p] * (1 - _sum(m.z[p, u] for u in inst.visits)) for p in inst.parcels)


def o4_all_vans(m):
    hi = m.model.NewIntVar(-86400, 86400, "hi")
    lo = m.model.NewIntVar(-86400, 86400, "lo")
    m.model.AddMaxEquality(hi, list(m.dur.values()))
    m.model.AddMinEquality(lo, list(m.dur.values()))
    return hi - lo


@pytest.mark.parametrize("eq_id, impl", [
    ("R2", r2_no_depot_loop), ("R4", r4_no_service), ("R5", r5_no_service), ("K2", k2_at_most_once),
    ("K4", k4_unconditional), ("L1", l1_reversed), ("L2", l2_per_visit), ("L2", l2_no_release),
    ("O1", o1_rounded_total), ("O2", o2_includes_express), ("O4", o4_all_vans),
])
def test_wrong_implementation_fails(eq_id, impl):
    assert not check_equation(eq_id, impl, samples=40).passed
