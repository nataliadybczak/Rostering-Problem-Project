"""Build the Kraków instance: real InPost lockers, a road matrix from OSRM, generated demand.

    uv run python -m vrp.instance                      # writes data/vrp/krakow/
    uv run python -m vrp.instance --seed 1 --date 2026-12-01

Real data: locker positions and opening hours (InPost ShipX API, scripts/fetch_inpost_points.py),
travel times and distances by car (OSRM on the OpenStreetMap extract of Małopolska, see
data/vrp/README.md). Everything else is generated from the seed and documented below as an
assumption, because InPost does not publish slot counts, occupancy or parcel flows.

Compartment sizes (InPost, public): A 8x38x64 cm, B 19x38x64 cm, C 41x38x64 cm, at most 25 kg.
A parcel of size k fits a compartment of size k or larger.
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.request
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
POINTS = ROOT / "data" / "vrp" / "inpost_points.csv"
OSRM = "http://localhost:5050"

SIZES = ["A", "B", "C"]
HEIGHT_CM = {"A": (2, 8), "B": (8.1, 19), "C": (19.1, 41)}     # parcel height range per size
WIDTH_CM, LENGTH_CM, MAX_KG = 38, 64, 25

# --- assumptions (not published by InPost) ---------------------------------------------------
DEPOT = {"name": "DEPOT", "lat": 50.0275, "lon": 20.0245}        # synthetic depot, Rybitwy industrial zone
SLOTS_OUTDOOR, SLOTS_INDOOR = (60, 140), (30, 70)                  # compartments per locker (uniform)
SLOT_MIX = {"A": 0.30, "B": 0.45, "C": 0.25}                        # share of compartments per size
FREE_SHARE = (0.15, 0.60)                                           # free compartments at dispatch
PICKUP_SHARE = (0.30, 0.70)       # share of occupied compartments emptied by customers during the shift,
                                  # released uniformly in time (enables a second visit to a full locker)
MAX_VISITS = 3                                                      # visits to a locker short of space
DEMAND_FACTOR = (0.5, 1.3)                                          # parcels / free compartments
PARCEL_MIX = {"A": 0.50, "B": 0.35, "C": 0.15}
EXPRESS_SHARE = 0.15                                                # must be delivered today
VALUE = {"standard": 10, "express": 40}                             # profit of delivering a parcel
VAN_TYPES = [                                                       # usable volume after a 0.8 fill factor
    {"type": "small", "volume_l": 0.8 * 6000, "payload_kg": 800, "cost_km": 0.9, "fixed": 250},
    {"type": "large", "volume_l": 0.8 * 11000, "payload_kg": 1200, "cost_km": 1.2, "fixed": 320},
]
FLEET_VOLUME_RATIO = 0.9                                            # fleet volume / demand volume
SHIFT = (7 * 60, 17 * 60)                                           # courier shift, minutes from midnight
SERVICE_STOP_S, SERVICE_PARCEL_S = 120, 12                          # stop overhead and per parcel


def opening_window(text: str | float, weekday: int) -> tuple[int, int]:
    """Opening window (minutes from midnight) on a weekday (0 = Monday); (0, 0) when closed."""
    if not isinstance(text, str) or text.strip() in ("", "24/7"):
        return 0, 24 * 60
    days = ["PN", "WT", "SR", "CZ", "PT", "SB", "ND"]
    norm = text.upper().replace("Ś", "S")
    for span, start, end in re.findall(r"([A-Z]{2}(?:-[A-Z]{2})?)\s+(\d{1,2}(?::\d{2})?)-(\d{1,2}(?::\d{2})?)",
                                        norm):
        first, _, last = span.partition("-")
        lo, hi = days.index(first), days.index(last or first)
        if lo <= weekday <= hi:
            def minutes(t: str) -> int:
                h, _, m = t.partition(":")
                return int(h) * 60 + int(m or 0)
            return minutes(start), min(minutes(end), 24 * 60)
    return 0, 0


def osrm_table(coords: list[tuple[float, float]], chunk: int = 400) -> tuple[np.ndarray, np.ndarray]:
    """Durations (s) and distances (m) between all pairs, by car."""
    n = len(coords)
    dur, dist = np.zeros((n, n)), np.zeros((n, n))
    path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in coords)
    for i in range(0, n, chunk):
        for j in range(0, n, chunk):
            src = ";".join(map(str, range(i, min(i + chunk, n))))
            dst = ";".join(map(str, range(j, min(j + chunk, n))))
            url = f"{OSRM}/table/v1/driving/{path}?sources={src}&destinations={dst}&annotations=duration,distance"
            with urllib.request.urlopen(url, timeout=300) as resp:
                out = json.load(resp)
            if out.get("code") != "Ok":
                raise RuntimeError(out)
            dur[i:i + chunk, j:j + chunk] = out["durations"]
            dist[i:i + chunk, j:j + chunk] = out["distances"]
    return dur, dist


def build(seed: int, day: date, city: str = "Kraków") -> dict[str, pd.DataFrame | np.ndarray | dict]:
    rng = np.random.default_rng(seed)
    pts = pd.read_csv(POINTS)
    lockers = pts[(pts.city == city) & (pts.status == "Operating")].sort_values("name").reset_index(drop=True)
    names = set(lockers.name)

    windows = [opening_window(None if a else h, day.weekday()) for a, h in
               zip(lockers.location_247.astype(bool), lockers.opening_hours)]
    lockers["open_min"] = [w[0] for w in windows]
    lockers["close_min"] = [w[1] for w in windows]
    lockers["alternatives"] = [";".join(a for a in str(s).split(";") if a in names) if isinstance(s, str) else ""
                               for s in lockers.alternatives]

    outdoor = lockers.location_type.eq("Outdoor").to_numpy()
    total = np.where(outdoor, rng.integers(*SLOTS_OUTDOOR, endpoint=True, size=len(lockers)),
                     rng.integers(*SLOTS_INDOOR, endpoint=True, size=len(lockers)))
    for k in SIZES:
        lockers[f"slots_{k}"] = np.maximum(1, np.round(total * SLOT_MIX[k])).astype(int)
        lockers[f"free_{k}"] = np.round(lockers[f"slots_{k}"] * rng.uniform(*FREE_SHARE, len(lockers))).astype(int)

    for k in SIZES:
        occupied = lockers[f"slots_{k}"] - lockers[f"free_{k}"]
        lockers[f"pickup_{k}"] = np.round(occupied * rng.uniform(*PICKUP_SHARE, len(lockers))).astype(int)

    free_total = lockers[[f"free_{k}" for k in SIZES]].sum(axis=1).to_numpy()
    closed = lockers.close_min.to_numpy() <= lockers.open_min.to_numpy()
    counts = rng.poisson(free_total * rng.uniform(*DEMAND_FACTOR, len(lockers)))
    counts[closed] = 0                                     # no deliveries planned to a closed locker
    rows = []
    for i, (name, c) in enumerate(zip(lockers.name, counts)):
        for _ in range(int(c)):
            k = rng.choice(SIZES, p=list(PARCEL_MIX.values()))
            h = rng.uniform(*HEIGHT_CM[k])
            w, l = rng.uniform(10, WIDTH_CM), rng.uniform(15, LENGTH_CM)
            kind = "express" if rng.random() < EXPRESS_SHARE else "standard"
            rows.append({"locker": name, "size": k, "height_cm": round(h, 1), "width_cm": round(w, 1),
                         "length_cm": round(l, 1), "volume_l": round(h * w * l / 1000, 2),
                         "weight_kg": round(float(min(MAX_KG, rng.lognormal(0.6, 0.8))), 2),
                         "priority": kind, "value": VALUE[kind]})
    parcels = pd.DataFrame(rows)
    # express parcels must be delivered: keep only as many as fit the free compartments at dispatch
    # (largest first, a parcel takes the smallest free compartment that fits), the rest become standard
    free = lockers.set_index("name")[[f"free_{k}" for k in SIZES]].copy()
    order = parcels[parcels.priority == "express"].sort_values("size", ascending=False)
    for idx, r in order.iterrows():
        fit = [k for k in SIZES[SIZES.index(r["size"]):] if free.at[r.locker, f"free_{k}"] > 0]
        if fit:
            free.at[r.locker, f"free_{fit[0]}"] -= 1
        else:
            parcels.loc[idx, ["priority", "value"]] = ["standard", VALUE["standard"]]
    parcels.insert(0, "id", [f"P{i:05d}" for i in range(len(parcels))])

    target = FLEET_VOLUME_RATIO * parcels.volume_l.sum()
    vans, volume = [], 0.0
    while volume < target:
        t = VAN_TYPES[len(vans) % 2]
        vans.append({"id": f"V{len(vans):02d}", **t, "start_min": SHIFT[0], "end_min": SHIFT[1]})
        volume += t["volume_l"]
    vehicles = pd.DataFrame(vans)

    demand = parcels.groupby(["locker", "size"]).size().unstack(fill_value=0).reindex(
        index=lockers.name, columns=SIZES, fill_value=0)
    short = np.zeros(len(lockers), dtype=bool)                    # demand of a size above what fits at dispatch
    for i, k in enumerate(SIZES):
        need = demand[SIZES[i:]].sum(axis=1).to_numpy()           # parcels of size >= k need compartments >= k
        have = lockers[[f"free_{j}" for j in SIZES[i:]]].sum(axis=1).to_numpy()
        short |= need > have
    lockers["max_visits"] = np.where(short, MAX_VISITS, 1)

    nodes = pd.concat([pd.DataFrame([{**DEPOT, "kind": "depot"}]),
                       lockers[["name", "lat", "lon"]].assign(kind="locker")], ignore_index=True)
    dur, dist = osrm_table(list(zip(nodes.lat, nodes.lon)))
    meta = {"city": city, "date": day.isoformat(), "seed": seed, "depot": DEPOT, "shift_min": SHIFT,
            "service_stop_s": SERVICE_STOP_S, "service_parcel_s": SERVICE_PARCEL_S, "sizes": SIZES,
            "fits": {k: SIZES[SIZES.index(k):] for k in SIZES}, "osrm_profile": "car",
            "assumptions": {"slots_outdoor": SLOTS_OUTDOOR, "slots_indoor": SLOTS_INDOOR, "slot_mix": SLOT_MIX,
                            "free_share": FREE_SHARE, "pickup_share": PICKUP_SHARE,
                            "max_visits": MAX_VISITS, "demand_factor": DEMAND_FACTOR, "parcel_mix": PARCEL_MIX,
                            "express_share": EXPRESS_SHARE, "value": VALUE, "van_types": VAN_TYPES,
                            "fleet_volume_ratio": FLEET_VOLUME_RATIO}}
    return {"lockers": lockers, "parcels": parcels, "vehicles": vehicles, "nodes": nodes,
            "duration_s": dur, "distance_m": dist, "meta": meta}


def save(inst: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for key in ("lockers", "parcels", "vehicles", "nodes"):
        inst[key].to_csv(out / f"{key}.csv", index=False)
    np.savez_compressed(out / "matrix.npz", duration_s=inst["duration_s"].astype(np.float32),
                        distance_m=inst["distance_m"].astype(np.float32))
    (out / "meta.json").write_text(json.dumps(inst["meta"], indent=2, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--date", default="2026-12-01")
    ap.add_argument("--out", default=str(ROOT / "data" / "vrp" / "krakow"))
    args = ap.parse_args()
    inst = build(args.seed, date.fromisoformat(args.date))
    save(inst, Path(args.out))
    lk, pc, vh, dur = inst["lockers"], inst["parcels"], inst["vehicles"], inst["duration_s"]
    print(f"lockers {len(lk)} (closed that day: {(lk.close_min <= lk.open_min).sum()}, "
          f"not 24h: {((lk.open_min > 0) | (lk.close_min < 1440)).sum()})")
    print(f"parcels {len(pc)}: {pc['size'].value_counts().to_dict()}, express {(pc.priority == 'express').sum()}, "
          f"volume {pc.volume_l.sum() / 1000:.1f} m3, weight {pc.weight_kg.sum() / 1000:.1f} t")
    free = lk[[f"free_{k}" for k in SIZES]].sum()
    print(f"free compartments {free.to_dict()}")
    demand = pc.groupby(["locker", "size"]).size().unstack(fill_value=0).reindex(lk.name, fill_value=0)
    short = sum(int((demand[k] > lk.set_index("name")[f"free_{k}"]).sum()) for k in SIZES)
    print(f"locker x size cells where demand exceeds free compartments of that size: {short}")
    print(f"lockers short of space at dispatch (max_visits > 1): {(lk.max_visits > 1).sum()}, "
          f"compartments released during the shift: {lk[[f'pickup_{k}' for k in SIZES]].sum().to_dict()}")
    print(f"vehicles {len(vh)}: {vh.type.value_counts().to_dict()}, volume {vh.volume_l.sum() / 1000:.1f} m3")
    print(f"travel time depot->locker: median {np.median(dur[0, 1:]) / 60:.1f} min, max {dur[0, 1:].max() / 60:.1f}; "
          f"unreachable pairs {(~np.isfinite(dur)).sum()}")


if __name__ == "__main__":
    main()
