"""Decision variables of the parcel-locker routing model (docs/MODEL_VRP.md, Sect. 3).

``VrpModel`` holds the CpModel, the instance and the decision variables shared by all equations.
Variables introduced by one equation only (slacks, linearisation helpers, outputs) are created
by that equation and stored in the output fields below.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from .data import DAY, SIZES, Instance

Visit = tuple[str, int]


@dataclass
class Targets:
    """Ideal and nadir of O1-O5 for the Chebyshev compromise O6."""
    ideal: dict[str, int]
    nadir: dict[str, int]
    scale: int = 1_000_000


@dataclass
class VrpModel:
    model: cp_model.CpModel
    inst: Instance
    used: dict[str, cp_model.IntVar]                      # used[v]
    y: dict[tuple[str, Visit], cp_model.IntVar]           # y[v, u]: van v makes visit u
    vis: dict[Visit, cp_model.IntVar]                     # vis[u] = max_v y[v, u]
    a: dict[tuple[str, int, int], cp_model.IntVar]        # a[v, i, j]: van v drives node i -> node j
    T: dict[Visit, cp_model.IntVar]                       # start of visit u, s
    dep: dict[str, cp_model.IntVar]                       # departure from the depot, s
    ret: dict[str, cp_model.IntVar]                       # return to the depot, s
    z: dict[tuple[str, Visit], cp_model.IntVar]           # z[p, u]: parcel p delivered at visit u
    w: dict[tuple[str, Visit, str], cp_model.IntVar]      # w[p, u, k]: ... into a compartment of size k
    # outputs of equations
    service: dict[Visit, object] = field(default_factory=dict)      # D1
    dur: dict[str, object] = field(default_factory=dict)            # D2
    redir: object = None                                            # D3
    ot: dict[str, object] = field(default_factory=dict)             # R6
    objectives: dict[str, object] = field(default_factory=dict)     # O1-O5 (read by O6)
    targets: Targets | None = None


def new_model(inst: Instance) -> VrpModel:
    """Empty model with the decision variables of Sect. 3 (``vis`` is defined here)."""
    model = cp_model.CpModel()
    V, U, N = inst.vans, inst.visits, inst.nodes
    used = {v: model.NewBoolVar(f"used_{v}") for v in V}
    y = {(v, u): model.NewBoolVar(f"y_{v}_{u[0]}_{u[1]}") for v in V for u in U}
    vis = {u: model.NewBoolVar(f"vis_{u[0]}_{u[1]}") for u in U}
    for u in U:
        model.AddMaxEquality(vis[u], [y[v, u] for v in V])
    a = {(v, i, j): model.NewBoolVar(f"a_{v}_{i}_{j}") for v in V for i in N for j in N if i != j}
    T = {u: model.NewIntVar(0, DAY, f"T_{u[0]}_{u[1]}") for u in U}
    dep = {v: model.NewIntVar(0, DAY, f"dep_{v}") for v in V}
    ret = {v: model.NewIntVar(0, DAY, f"ret_{v}") for v in V}
    z = {(p, u): model.NewBoolVar(f"z_{p}_{u[0]}_{u[1]}") for p in inst.parcels for u in U}
    w = {(p, u, k): model.NewBoolVar(f"w_{p}_{u[0]}_{u[1]}_{k}") for p in inst.parcels for u in U for k in SIZES}
    return VrpModel(model=model, inst=inst, used=used, y=y, vis=vis, a=a, T=T, dep=dep, ret=ret, z=z, w=w)
