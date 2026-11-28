"""Aircraft-recovery case: reference equations pass their oracles, plausible wrong ones fail."""
import json

import pytest

from ar import oracles
from ar.data import load
from ar.equations import EQUATIONS
from ar.solve import solve
from ar.verify import REFERENCE_FILE, check_equation, reference


@pytest.mark.parametrize("eq_id", sorted(EQUATIONS))
def test_reference_passes(eq_id):
    assert check_equation(eq_id, samples=30).passed


def test_reference_solution_satisfies_all_oracles():
    inst, s = reference()
    for name, fn in oracles.RESTRICTIONS.items():
        assert fn(inst, s) == [], name
    assert oracles.o1(inst, s) == json.loads(REFERENCE_FILE.read_text())["O1"]


def test_instance_structure():
    inst = load("small_s2027_c1006_d90")
    assert len(inst.routes) == 6 and sum(inst.n_events) == 2 * 30 + 2 * 6
    assert inst.alert_flight == "F0011"
    for e, f in inst.pairs:
        assert e[0] != f[0] and inst.origin(e) == inst.origin(f)


def test_small_family_matches_benchmark_when_closures_hold_for_all_flights():
    # optimal total departure delay of the colleague's arbench reference (closures for all flights)
    expected = {"small_s2027_c1000_d30": 20, "small_s2027_c1001_d60": 165, "small_s2027_c1002_d90": 275,
                "small_s2027_c1007_d120": 285, "small_s2027_c1008_d30": 30, "small_s2027_c1009_d60": 95,
                "small_s2027_c1011_d120": 355}
    for name, value in expected.items():
        assert solve(load(name), "O2", 30).objective == value


# --- wrong implementations ---------------------------------------------------------------------

def r6_all_flights(m):
    inst = m.inst
    for c, cl in enumerate(inst.closures):
        for i in inst.routes:
            for j in range(2, inst.n_events[i]):
                e = (i, j)
                if inst.airport[e] != cl["airport"]:
                    continue
                b = m.model.NewBoolVar("")
                m.model.Add(m.t[e] <= cl["start"] - 1).OnlyEnforceIf(b)
                m.model.Add(m.t[e] >= cl["end"]).OnlyEnforceIf(b.Not())


def r6_departures_only(m):
    inst = m.inst
    for cl in inst.closures:
        for i in inst.routes:
            for j in range(2, inst.n_events[i], 2):
                e = (i, j)
                inside = cl["start"] <= inst.sched[e] < cl["end"]
                if inst.airport[e] != cl["airport"] or (i != inst.main and inside):
                    continue
                b = m.model.NewBoolVar("")
                m.model.Add(m.t[e] <= cl["start"] - 1).OnlyEnforceIf(b)
                m.model.Add(m.t[e] >= cl["end"]).OnlyEnforceIf(b.Not())


def r2_at_most_one(m):
    for e in m.inst.departures:
        m.model.Add(sum(m.x[e, f] for f in m.inst.partners[e]) <= 1)


def r3_strict(m):
    for e, f in m.inst.pairs:
        m.model.Add(m.t[e] - m.t[f] < m.inst.delta).OnlyEnforceIf(m.x[e, f])
        m.model.Add(m.t[f] - m.t[e] < m.inst.delta).OnlyEnforceIf(m.x[e, f])


def r5_without_anchor(m):  # contextually equivalent (partners share the origin), not detected
    inst = m.inst
    for i in inst.routes:
        for j in range(2, inst.n_events[i] - 2, 2):
            e, e2 = (i, j), (i, j + 2)
            for a in inst.airports:
                m.model.Add(sum(m.x[e2, g] for g in inst.partners[e2] if inst.origin(g) == a)
                            == sum(m.x[e, f] for f in inst.partners[e] if inst.destination(f) == a))


def d1_departures_only(m):
    for e in m.inst.departures:
        m.model.Add(m.d[e] == m.t[e] - m.inst.sched[e])


def o1_pairs_once(m):
    inst = m.inst
    w = lambda e: 10 if e[0] == inst.main else 1000
    c = lambda e, f: (max(abs(inst.sched[e] - inst.alert_time), abs(inst.sched[f] - inst.alert_time)) + 1
                      if inst.main in (e[0], f[0]) else 100)
    return sum(w(e) * m.d[e] for e in inst.events) + sum(c(e, f) * m.x[e, f] for e, f in inst.pairs)


def o2_with_arrivals(m):
    return sum(m.t[e] - m.inst.sched[e] for e in m.inst.events if e[1] >= 2)


@pytest.mark.parametrize("eq_id, fn", [
    ("R6", r6_all_flights), ("R6", r6_departures_only), ("R2", r2_at_most_one), ("R3", r3_strict),
    ("D1", d1_departures_only), ("O1", o1_pairs_once), ("O2", o2_with_arrivals),
])
def test_wrong_implementations_fail(eq_id, fn):
    assert not check_equation(eq_id, fn, samples=30).passed
