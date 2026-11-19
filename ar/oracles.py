"""Independent oracles of the aircraft-recovery equations: plain Python on a fixed solution.

A ``Solution`` fixes every decision variable of ar/model.py: the time and the delay of every
event and the set of active swap literals (unordered pairs, ``(e, e)`` for a kept flight). The
oracles are written from the rules in docs/MODEL_AR.md, not from the CP-SAT rows. For each
equation they return

* restriction - the list of violations (empty = satisfied),
* objective   - the value of the objective with the decisions fixed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .data import Event, Instance

Pair = tuple[Event, Event]


def pair(e: Event, f: Event) -> Pair:
    return (e, f) if e <= f else (f, e)


@dataclass
class Solution:
    t: dict[Event, int] = field(default_factory=dict)
    d: dict[Event, int] = field(default_factory=dict)
    x: set[Pair] = field(default_factory=set)                 # active swaps, normalised by pair()
    label: str = ""

    def copy(self, label: str | None = None) -> "Solution":
        return Solution(dict(self.t), dict(self.d), set(self.x), self.label if label is None else label)

    def on(self, e: Event, f: Event) -> bool:
        return pair(e, f) in self.x

    def in_slot(self, inst: Instance, e: Event) -> list[Event]:
        """Flights (departure events) with an active swap literal for slot e."""
        return [f for f in inst.partners[e] if self.on(e, f)]

    def to_json(self) -> dict:
        return {"t": sorted([r, j, v] for (r, j), v in self.t.items()),
                "d": sorted([r, j, v] for (r, j), v in self.d.items()),
                "x": sorted([e[0], e[1], f[0], f[1]] for e, f in self.x)}

    @classmethod
    def from_json(cls, data: dict, label: str = "") -> "Solution":
        return cls({(r, j): v for r, j, v in data["t"]}, {(r, j): v for r, j, v in data["d"]},
                   {((a, b), (c, d)) for a, b, c, d in data["x"]}, label)


# ---------------------------------------------------------------------------------------------
# Restrictions
# ---------------------------------------------------------------------------------------------

def d1(inst: Instance, s: Solution) -> list[str]:
    return [f"delay of {e} is {s.d[e]}, time - schedule = {s.t[e] - inst.sched[e]}"
            for e in inst.events if s.d[e] != s.t[e] - inst.sched[e]]


def d2(inst: Instance, s: Solution) -> list[str]:
    out = []
    for e in inst.departures:
        a = inst.arrival(e)
        if s.t[a] - s.t[e] != inst.duration(e):
            out.append(f"flight {e} takes {s.t[a] - s.t[e]} min instead of {inst.duration(e)}")
    return out


def r1(inst: Instance, s: Solution) -> list[str]:
    return [f"delay {s.d[e]} of {e} above {inst.max_delay[e]}" for e in inst.departures if s.d[e] > inst.max_delay[e]]


def r2(inst: Instance, s: Solution) -> list[str]:
    out = []
    for e in inst.departures:
        n = len(s.in_slot(inst, e))
        if n != 1:
            out.append(f"slot {e} holds {n} flights")
    return out


def r3(inst: Instance, s: Solution) -> list[str]:
    return [f"swap {e}-{f}: departures {s.t[e]} and {s.t[f]} more than {inst.delta} apart"
            for e, f in s.x if e != f and abs(s.t[e] - s.t[f]) > inst.delta]


def r4(inst: Instance, s: Solution) -> list[str]:
    """Consecutive real-flight slots of an aircraft: the next flight leaves at least the ground
    time after the previous one arrived, for every combination of active literals."""
    out = []
    for i in inst.routes:
        slots = list(range(2, inst.n_events[i], 2))
        for j, j2 in zip(slots, slots[1:]):
            for f in s.in_slot(inst, (i, j)):
                for g in s.in_slot(inst, (i, j2)):
                    if f[1] == 0 or g[1] == 0:
                        continue
                    need = inst.tat[i]
                    gap = inst.sched[g] - inst.sched[inst.arrival(f)]
                    if f[0] == g[0] and f[0] != inst.main and gap < need:
                        need = gap
                    have = s.t[g] - s.t[inst.arrival(f)]
                    if have < need:
                        out.append(f"aircraft {i}: {g} leaves {have} min after {f} arrived, needs {need}")
    return out


def r5(inst: Instance, s: Solution) -> list[str]:
    out = []
    for i in inst.routes:
        slots = list(range(0, inst.n_events[i], 2))
        for j, j2 in zip(slots, slots[1:]):
            e, e2 = (i, j), (i, j2)
            if i != inst.main and inst.destination(e) != inst.origin(e2):
                continue
            arrive = sorted(inst.destination(f) for f in s.in_slot(inst, e))
            leave = sorted(inst.origin(g) for g in s.in_slot(inst, e2))
            if arrive != leave:
                out.append(f"aircraft {i}: slot {e} arrives at {arrive}, slot {e2} leaves from {leave}")
    return out


def r6(inst: Instance, s: Solution) -> list[str]:
    """An event at a closed airport lies outside [start, end) if one counted literal of its slot
    is on; two or more counted literals cannot be satisfied at all (both sides of the closure)."""
    out = []
    for cl in inst.closures:
        for i in inst.routes:
            for j in range(2, inst.n_events[i]):
                e = (i, j)
                if inst.airport[e] != cl["airport"]:
                    continue
                slot = (i, j - j % 2)
                inside = cl["start"] <= inst.sched[e] < cl["end"]
                counted = [f for f in inst.partners[slot]
                           if not (i != inst.main and f[0] != inst.main and inside)]
                n = sum(s.on(slot, f) for f in counted)
                if n >= 2:
                    out.append(f"{e}: {n} counted literals for the closure of {cl['airport']}")
                elif n == 1 and cl["start"] <= s.t[e] < cl["end"]:
                    out.append(f"{e} at {s.t[e]} inside the closure {cl['start']}-{cl['end']} of {cl['airport']}")
    return out


RESTRICTIONS = {"D1": d1, "D2": d2, "R1": r1, "R2": r2, "R3": r3, "R4": r4, "R5": r5, "R6": r6}


# ---------------------------------------------------------------------------------------------
# Objectives
# ---------------------------------------------------------------------------------------------

def o1(inst: Instance, s: Solution) -> int:
    total = 0
    for e in inst.events:
        total += (10 if e[0] == inst.main else 1000) * s.d[e]
    for e, f in s.x:
        if e == f:
            continue
        if inst.main in (e[0], f[0]):
            c = max(abs(inst.sched[e] - inst.alert_time), abs(inst.sched[f] - inst.alert_time)) + 1
        else:
            c = 100
        total += 2 * c
    return total


def o2(inst: Instance, s: Solution) -> int:
    return sum(s.t[e] - inst.sched[e] for e in inst.departures if inst.flight[e] is not None)


OBJECTIVES = {"O1": o1, "O2": o2}


def check_solution(inst: Instance, s: Solution) -> dict[str, list[str]]:
    """Violations of every hard constraint (D1-D2, R1-R6) of the reference model."""
    return {k: fn(inst, s) for k, fn in RESTRICTIONS.items()}
