"""Decision variables of the aircraft-recovery model (docs/MODEL_AR.md, Sect. 3).

As in the original model (solvers/src/ar_model.py, ``load_variables``) the decisions are the
actual time and the delay of every event and one swap literal per pair of departure events that
may exchange aircraft. ``x[(e, f)]`` and ``x[(f, e)]`` are the same BoolVar: the swap is
reciprocal. ``x[(e, e)]`` means that the flight of ``e`` keeps its aircraft.
"""
from __future__ import annotations

from dataclasses import dataclass

from ortools.sat.python import cp_model

from .data import Event, Instance


@dataclass
class ArModel:
    model: cp_model.CpModel
    inst: Instance
    t: dict[Event, cp_model.IntVar]                     # actual time of event e, in [sched[e], horizon]
    d: dict[Event, cp_model.IntVar]                     # delay of event e, in [0, D]
    x: dict[tuple[Event, Event], cp_model.IntVar]       # swap literal of two partner departure events


def new_model(inst: Instance) -> ArModel:
    model = cp_model.CpModel()
    t = {e: model.NewIntVar(inst.sched[e], inst.horizon, f"t_{e[0]}_{e[1]}") for e in inst.events}
    d = {e: model.NewIntVar(0, inst.D, f"d_{e[0]}_{e[1]}") for e in inst.events}
    x = {}
    for e in inst.departures:
        x[e, e] = model.NewBoolVar(f"keep_{e[0]}_{e[1]}")
    for e, f in inst.pairs:
        x[e, f] = x[f, e] = model.NewBoolVar(f"swap_{e[0]}_{e[1]}_{f[0]}_{f[1]}")
    return ArModel(model=model, inst=inst, t=t, d=d, x=x)
