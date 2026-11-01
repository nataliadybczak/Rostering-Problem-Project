"""Instances of the parcel-locker routing model in integer units.

Units: time in seconds from midnight, distance in metres, volume in decilitres, weight in
hectograms (0.1 kg), money in grosze (0.01 PLN). Node 0 is the depot; visit ``u = (l, n)`` is
node ``inst.node[u]`` (1-based, in the order of ``inst.visits``).

* ``load(path)``   - the full instance written by ``python -m vrp.instance`` (Kraków);
* ``small(seed)``  - a few neighbouring Kraków lockers with generated parcels, for verification.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
KRAKOW = ROOT / "data" / "vrp" / "krakow"
SIZES = ("A", "B", "C")
DAY = 24 * 3600


@dataclass
class Instance:
    name: str
    lockers: list[str]
    open: dict[str, int]                      # opening window [open, close] in s from midnight
    close: dict[str, int]
    free: dict[tuple[str, str], int]          # (locker, size) -> free compartments at T0
    pick: dict[tuple[str, str], int]          # (locker, size) -> compartments emptied during [T0, T0 + H]
    alt: dict[str, list[str]]                 # alternative lockers
    max_visits: dict[str, int]
    parcels: list[str]
    home: dict[str, str]
    size: dict[str, str]
    vol: dict[str, int]                       # dl
    wt: dict[str, int]                        # hg
    express: set[str]
    value: dict[str, int]
    vans: list[str]
    vtype: dict[str, str]
    Q: dict[str, int]                         # dl
    W: dict[str, int]                         # hg
    start: dict[str, int]                     # shift [start, end], s
    end: dict[str, int]
    fixed: dict[str, int]                     # grosze per used van
    cost_km: dict[str, int]                   # grosze per km
    ot_max: int                               # s
    tau: list[list[int]]                      # node x node travel time, s (0 between visits of one locker)
    dist: list[list[int]]                     # node x node distance, m
    sigma0: int = 120                         # service time per stop, s
    sigma1: int = 12                          # service time per parcel, s
    T0: int = 7 * 3600                        # start of the release of compartments
    H: int = 10 * 3600                        # release period
    visits: list[tuple[str, int]] = field(init=False)
    node: dict[tuple[str, int], int] = field(init=False)

    def __post_init__(self) -> None:
        self.visits = [(l, n) for l in self.lockers for n in range(1, self.max_visits[l] + 1)]
        self.node = {u: i + 1 for i, u in enumerate(self.visits)}

    @property
    def nodes(self) -> list[int]:
        return [0] + [self.node[u] for u in self.visits]

    def locations(self, p: str) -> list[str]:
        """Lockers where parcel p may be delivered: its home locker and the alternatives."""
        return [self.home[p]] + [l for l in self.alt[self.home[p]] if l != self.home[p]]

    def fits(self, p: str) -> list[str]:
        """Compartment sizes that fit parcel p (its size or larger)."""
        return list(SIZES[SIZES.index(self.size[p]):])

    def summary(self) -> str:
        return (f"{self.name}: {len(self.lockers)} lockers, {len(self.visits)} visits, {len(self.parcels)} parcels "
                f"({len(self.express)} express), {len(self.vans)} vans")


def _visit_matrix(lockers: list[str], max_visits: dict[str, int], index: dict[str, int],
                  mat: np.ndarray) -> list[list[int]]:
    """Expand a (depot + lockers) matrix to (depot + visits); visits of one locker are 0 apart."""
    order = [0] + [index[l] for l in lockers for _ in range(max_visits[l])]
    out = mat[np.ix_(order, order)]
    return [[int(math.ceil(x)) for x in row] for row in out]


def _from_frames(name: str, lockers: pd.DataFrame, parcels: pd.DataFrame, vans: pd.DataFrame,
                 dur: np.ndarray, dist: np.ndarray, index: dict[str, int], meta: dict, ot_max: int) -> Instance:
    names = list(lockers.name)
    max_visits = dict(zip(lockers.name, lockers.max_visits.astype(int)))
    in_set = set(names)
    return Instance(
        name=name,
        lockers=names,
        open={r.name: int(r.open_min) * 60 for r in lockers.itertuples()},
        close={r.name: int(r.close_min) * 60 for r in lockers.itertuples()},
        free={(r.name, k): int(getattr(r, f"free_{k}")) for r in lockers.itertuples() for k in SIZES},
        pick={(r.name, k): int(getattr(r, f"pickup_{k}")) for r in lockers.itertuples() for k in SIZES},
        alt={r.name: [a for a in str(r.alternatives).split(";") if a in in_set and a != r.name]
             if isinstance(r.alternatives, str) else [] for r in lockers.itertuples()},
        max_visits=max_visits,
        parcels=list(parcels.id),
        home=dict(zip(parcels.id, parcels.locker)),
        size=dict(zip(parcels.id, parcels["size"])),
        vol={p: int(math.ceil(v * 10)) for p, v in zip(parcels.id, parcels.volume_l)},
        wt={p: int(math.ceil(w * 10)) for p, w in zip(parcels.id, parcels.weight_kg)},
        express=set(parcels.id[parcels.priority == "express"]),
        value={p: int(v) for p, v in zip(parcels.id, parcels.value)},
        vans=list(vans.id),
        vtype=dict(zip(vans.id, vans.type)),
        Q={v: int(q * 10) for v, q in zip(vans.id, vans.volume_l)},
        W={v: int(w * 10) for v, w in zip(vans.id, vans.payload_kg)},
        start={v: int(s) * 60 for v, s in zip(vans.id, vans.start_min)},
        end={v: int(e) * 60 for v, e in zip(vans.id, vans.end_min)},
        fixed={v: int(round(f * 100)) for v, f in zip(vans.id, vans.fixed)},
        cost_km={v: int(round(c * 100)) for v, c in zip(vans.id, vans.cost_km)},
        ot_max=ot_max,
        tau=_visit_matrix(names, max_visits, index, dur),
        dist=_visit_matrix(names, max_visits, index, dist),
        sigma0=int(meta["service_stop_s"]),
        sigma1=int(meta["service_parcel_s"]),
        T0=int(meta["shift_min"][0]) * 60,
        H=(int(meta["shift_min"][1]) - int(meta["shift_min"][0])) * 60,
    )


def _read(path: Path):
    lockers = pd.read_csv(path / "lockers.csv")
    parcels = pd.read_csv(path / "parcels.csv")
    vans = pd.read_csv(path / "vehicles.csv")
    mat = np.load(path / "matrix.npz")
    meta = json.loads((path / "meta.json").read_text())
    return lockers, parcels, vans, mat["duration_s"].astype(float), mat["distance_m"].astype(float), meta


def load(path: Path = KRAKOW, ot_max: int = 3600) -> Instance:
    lockers, parcels, vans, dur, dist, meta = _read(path)
    index = {name: i + 1 for i, name in enumerate(lockers.name)}       # matrix row 0 is the depot
    return _from_frames(path.name, lockers, parcels, vans, dur, dist, index, meta, ot_max)


def small(seed: int = 0, n_lockers: int = 6, n_vans: int = 3, path: Path = KRAKOW) -> Instance:
    """Neighbouring real lockers (one of them not open 24 h) with a small generated demand.

    Compartments are scarce on purpose (repeat visits, redirections and size dominance matter),
    the fleet carries about 80 % of the demand, shifts last 2.5-3.5 h.
    """
    rng = np.random.default_rng(seed)
    lockers, _, _, dur, dist, meta = _read(path)
    index = {name: i + 1 for i, name in enumerate(lockers.name)}
    limited = lockers[(lockers.open_min > 0) | (lockers.close_min < 1440)]
    centre = limited.name.iloc[int(rng.integers(len(limited)))]
    near = np.argsort(dur[index[centre], 1:])[:n_lockers]
    sub = lockers.iloc[near].copy().reset_index(drop=True)
    names = list(sub.name)

    alts = []
    for r in sub.itertuples():                 # real alternatives in the subset, else the nearest other locker
        real = [a for a in str(r.alternatives).split(";") if a in names and a != r.name] \
            if isinstance(r.alternatives, str) else []
        if not real:
            others = sorted((n for n in names if n != r.name), key=lambda n: dur[index[r.name], index[n]])
            real = others[:1]
        alts.append(";".join(real))
    sub["alternatives"] = alts
    for k in SIZES:
        sub[f"free_{k}"] = rng.integers(0, 3, len(sub))
        sub[f"pickup_{k}"] = rng.integers(0, 7, len(sub))

    rows = []
    for name in names:
        for _ in range(int(rng.integers(2, 6))):
            k = str(rng.choice(SIZES, p=[0.5, 0.35, 0.15]))
            h = {"A": rng.uniform(2, 8), "B": rng.uniform(8.1, 19), "C": rng.uniform(19.1, 41)}[k]
            vol = h * rng.uniform(10, 38) * rng.uniform(15, 64) / 1000
            express = rng.random() < 0.25
            rows.append({"locker": name, "size": k, "volume_l": round(vol, 2),
                         "weight_kg": round(float(min(25, rng.lognormal(0.6, 0.8))), 2),
                         "priority": "express" if express else "standard", "value": 40 if express else 10})
    parcels = pd.DataFrame(rows)
    parcels.insert(0, "id", [f"P{i:02d}" for i in range(len(parcels))])
    free = sub.set_index("name")[[f"free_{k}" for k in SIZES]].copy()
    for idx, r in parcels[parcels.priority == "express"].sort_values("size", ascending=False).iterrows():
        fit = [k for k in SIZES[SIZES.index(r["size"]):] if free.at[r.locker, f"free_{k}"] > 0]
        if fit:
            free.at[r.locker, f"free_{fit[0]}"] -= 1
        else:
            parcels.loc[idx, ["priority", "value"]] = ["standard", 10]

    short = []
    for name in names:
        mine = parcels[parcels.locker == name]
        short.append(any((mine["size"].map(SIZES.index) >= i).sum() >
                         sum(int(sub.loc[sub.name == name, f"free_{j}"].iloc[0]) for j in SIZES[i:])
                         for i in range(len(SIZES))))
    sub["max_visits"] = np.where(short, 2, 1)

    start = 7 * 60
    vans = pd.DataFrame([{
        "id": f"V{i}", "type": "small" if i % 2 == 0 else "large",
        "volume_l": round(0.8 * parcels.volume_l.sum() / n_vans * (0.8 if i % 2 == 0 else 1.2), 1),
        "payload_kg": round(0.8 * parcels.weight_kg.sum() / n_vans * (0.8 if i % 2 == 0 else 1.2), 1),
        "cost_km": 0.9 if i % 2 == 0 else 1.2, "fixed": 250 if i % 2 == 0 else 320,
        "start_min": start, "end_min": start + int(rng.integers(150, 211)),
    } for i in range(n_vans)])
    sub_index = {name: i + 1 for i, name in enumerate(names)}
    order = [0] + [index[n] for n in names]
    return _from_frames(f"small_s{seed}", sub, parcels, vans, dur[np.ix_(order, order)],
                        dist[np.ix_(order, order)], sub_index, meta, ot_max=1800)
