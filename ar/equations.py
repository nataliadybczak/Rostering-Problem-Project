"""Every equation of the aircraft-recovery model as a separate function.

The equations are those of the original model (solvers/src/ar_model.py of the aircraft-recovery
benchmark) that are active on its JSON instances, in the original encoding (rows with big-M
terms), see docs/MODEL_AR.md. Soft rows of the original are hard here, as in the benchmark.

Contract of an equation function: ``fn(m: ArModel) -> None`` (constraints) or
``-> linear expression`` (objectives). It reads only

* ``m.model`` - the CpModel to add constraints and variables to,
* the decision variables ``m.t, m.d, m.x`` (ar/model.py),
* ``m.inst`` - the instance (ar/data.py, integer minutes).

Each function can be checked alone with ``python -m ar.verify <ID> --impl file.py:function``.
The mathematical form of each equation is in its docstring and in docs/MODEL_AR.md.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .model import ArModel


# =============================================================================================
# Definitions
# =============================================================================================

def d1_delay_definition(m: ArModel) -> None:
    """d[e] = t[e] - sched[e] for every event e (departures, arrivals and the anchor events)."""
    for e in m.inst.events:
        m.model.Add(m.t[e] - m.d[e] == m.inst.sched[e])


def d2_flight_time(m: ArModel) -> None:
    """t[r, j+1] - t[r, j] = sched[r, j+1] - sched[r, j] for every departure event (r, j)
    (the flight keeps its scheduled duration; anchor: 0)."""
    inst = m.inst
    for e in inst.departures:
        a = inst.arrival(e)
        m.model.Add(m.t[a] - m.t[e] == inst.sched[a] - inst.sched[e])


# =============================================================================================
# Restrictions
# =============================================================================================

def r1_max_delay(m: ArModel) -> None:
    """d[e] <= max_delay[e] for every departure event e (max_delay of an anchor is 0)."""
    for e in m.inst.departures:
        m.model.Add(m.d[e] <= m.inst.max_delay[e])


def r2_one_swap(m: ArModel) -> None:
    """sum_{f in partners[e]} x[e, f] = 1 for every departure event e: exactly one flight takes
    the slot of e, either its own (x[e, e]) or a partner's."""
    for e in m.inst.departures:
        m.model.Add(sum(m.x[e, f] for f in m.inst.partners[e]) == 1)


def r3_swap_window(m: ArModel) -> None:
    """For every departure event e and every f in partners[e]:
    t[e] - t[f] + M x[e, f] <= delta + M  and  t[e] - t[f] - M x[e, f] >= -delta - M,
    i.e. two swapped flights depart at most delta minutes apart (M = inst.M)."""
    inst = m.inst
    for e in inst.departures:
        for f in inst.partners[e]:
            m.model.Add(m.t[e] - m.t[f] + inst.M * m.x[e, f] <= inst.delta + inst.M)
            m.model.Add(m.t[e] - m.t[f] - inst.M * m.x[e, f] >= -inst.delta - inst.M)


def _mgt(inst, i: int, f, g) -> int:
    """Minimum ground time between the flights f and g in consecutive slots of aircraft i."""
    mgt = inst.tat[i]
    gap = inst.sched[g] - inst.sched[inst.arrival(f)]
    if f[0] == g[0] and f[0] != inst.main and gap < mgt:
        mgt = gap                       # a tight connection of the original schedule is tolerated
    return mgt


def r4_ground_time(m: ArModel) -> None:
    """For every aircraft i, consecutive flight slots e = (i, j), e' = (i, j+2) with j >= 2, every
    f in partners[e] and g in partners[e'] (anchors excluded):
    t[g] - t[arr(f)] - M x[e, f] - M x[e', g] >= mgt - 2M,
    mgt = tat[i], except mgt = sched[g] - sched[arr(f)] if f and g belong to the same aircraft k,
    k != main and this scheduled gap is smaller than tat[i]."""
    inst = m.inst
    for i in inst.routes:
        for j in range(2, inst.n_events[i] - 2, 2):
            e, e2 = (i, j), (i, j + 2)
            for f in inst.partners[e]:
                for g in inst.partners[e2]:
                    if f[1] == 0 or g[1] == 0:
                        continue
                    m.model.Add(m.t[g] - m.t[inst.arrival(f)] - inst.M * m.x[e, f] - inst.M * m.x[e2, g]
                                >= _mgt(inst, i, f, g) - 2 * inst.M)


def r5_airport_balance(m: ArModel) -> None:
    """For every aircraft i, consecutive departure slots e = (i, j), e' = (i, j+2) (j >= 0, the
    anchor included) and every airport A:
    sum_{g in partners[e'], origin(g) = A} x[e', g] = sum_{f in partners[e], destination(f) = A} x[e, f]
    (the flight in slot e' leaves from where the flight in slot e arrived). Skipped for i != main
    if the scheduled arrival airport of e differs from the scheduled departure airport of e'."""
    inst = m.inst
    for i in inst.routes:
        for j in range(0, inst.n_events[i] - 2, 2):
            e, e2 = (i, j), (i, j + 2)
            if i != inst.main and inst.destination(e) != inst.origin(e2):
                continue
            ports = {inst.origin(g) for g in inst.partners[e2]} | {inst.destination(f) for f in inst.partners[e]}
            for a in sorted(ports):
                m.model.Add(sum(m.x[e2, g] for g in inst.partners[e2] if inst.origin(g) == a)
                            - sum(m.x[e, f] for f in inst.partners[e] if inst.destination(f) == a) == 0)


def r6_closed_airport(m: ArModel) -> None:
    """For every closure c = (airport A, [start, end)) and every flight event e = (i, j), j >= 2,
    with airport[e] = A: let s = (i, j) if j is even else (i, j-1) be its slot and
    S = sum of x[s, f] over f in partners[s], where for i != main and start <= sched[e] < end only
    partners f of the main aircraft count. If some partner counts, with a new BoolVar b:
    t[e] + M b + M S <= start - 1 + 2M  and  t[e] + M b - M S >= end - M,
    i.e. the event lies before the closure (b = 1) or at/after its end (b = 0)."""
    inst = m.inst
    for c, cl in enumerate(inst.closures):
        for i in inst.routes:
            for j in range(2, inst.n_events[i]):
                e = (i, j)
                if inst.airport[e] != cl["airport"]:
                    continue
                s = (i, j if j % 2 == 0 else j - 1)
                inside = cl["start"] <= inst.sched[e] < cl["end"]
                fs = [f for f in inst.partners[s] if not (i != inst.main and f[0] != inst.main and inside)]
                if not fs:
                    continue
                b = m.model.NewBoolVar(f"closure_{c}_{i}_{j}")
                S = sum(m.x[s, f] for f in fs)
                m.model.Add(m.t[e] + inst.M * b + inst.M * S <= cl["start"] - 1 + 2 * inst.M)
                m.model.Add(m.t[e] + inst.M * b - inst.M * S >= cl["end"] - inst.M)


# =============================================================================================
# Objectives
# =============================================================================================

def o1_original_objective(m: ArModel):
    """sum_e w[e] d[e] + sum_{e != f partners} 2 c[e, f] x[e, f]  (each unordered pair once), with
    w[e] = 10 if e belongs to the main aircraft else 1000, for every event e, and
    c[e, f] = max(|sched[e] - alert_time|, |sched[f] - alert_time|) + 1 if e or f belongs to the
    main aircraft else 100."""
    inst = m.inst
    terms = []
    for e in inst.events:
        w = inst.delay_weight if e[0] == inst.main else inst.high_priority_weight * inst.delay_weight
        terms.append(w * m.d[e])
    for e, f in inst.pairs:
        if inst.main in (e[0], f[0]):
            c = max(abs(inst.sched[e] - inst.alert_time), abs(inst.sched[f] - inst.alert_time)) + inst.swap_weight
        else:
            c = inst.high_priority_weight * inst.swap_weight
        terms.append(2 * c * m.x[e, f])
    return sum(terms)


def o2_total_delay(m: ArModel):
    """sum over the departure events e of real flights (anchors excluded) of t[e] - sched[e]."""
    inst = m.inst
    return sum(m.t[e] - inst.sched[e] for e in inst.departures if inst.flight[e] is not None)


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
    Equation("D1", "delay definition", d1_delay_definition, "constraint"),
    Equation("D2", "flight time", d2_flight_time, "constraint"),
    Equation("R1", "maximum delay", r1_max_delay, "constraint"),
    Equation("R2", "one flight per slot", r2_one_swap, "constraint"),
    Equation("R3", "swap time window", r3_swap_window, "constraint"),
    Equation("R4", "minimum ground time", r4_ground_time, "constraint"),
    Equation("R5", "airport continuity", r5_airport_balance, "constraint"),
    Equation("R6", "closed airport", r6_closed_airport, "constraint"),
]

OBJECTIVES: list[Equation] = [
    Equation("O1", "weighted delays and swaps", o1_original_objective, "objective"),
    Equation("O2", "total departure delay", o2_total_delay, "objective"),
]

EQUATIONS: dict[str, Equation] = {eq.id: eq for eq in CONSTRAINTS + OBJECTIVES}


def add_constraints(m: ArModel, implementations: dict[str, Callable] | None = None) -> None:
    implementations = implementations or {}
    for eq in CONSTRAINTS:
        implementations.get(eq.id, eq.fn)(m)
