"""Download all InPost parcel lockers in Poland from the public ShipX points API.

    uv run python scripts/fetch_inpost_points.py        # writes data/vrp/inpost_points.csv

The API is public (no key). Lockers carry coordinates and addresses only: slot counts and
demand are not published and are generated later from a seed.
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

import pandas as pd

URL = "https://api-shipx-pl.easypack24.net/v1/points?type=parcel_locker&per_page=500&page={page}"
OUT = Path(__file__).resolve().parents[1] / "data" / "vrp" / "inpost_points.csv"


def fetch(page: int) -> dict:
    for attempt in range(5):
        try:
            with urllib.request.urlopen(URL.format(page=page), timeout=60) as resp:
                return json.load(resp)
        except Exception:                              # transient network/API errors
            time.sleep(2 ** attempt)
    raise RuntimeError(f"page {page} failed")


def main() -> None:
    first = fetch(1)
    items = list(first["items"])
    for page in range(2, first["total_pages"] + 1):
        items += fetch(page)["items"]
        time.sleep(0.3)                                # be polite to a public API
    rows = [{
        "name": p["name"],
        "status": p.get("status"),
        "lat": p["location"]["latitude"],
        "lon": p["location"]["longitude"],
        "location_type": p.get("location_type"),
        "location_247": p.get("location_247"),
        "opening_hours": p.get("opening_hours"),
        "city": (p.get("address_details") or {}).get("city"),
        "province": (p.get("address_details") or {}).get("province"),
        "post_code": (p.get("address_details") or {}).get("post_code"),
        "is_next": p.get("is_next"),
        "alternatives": ";".join(p.get("recommended_low_interest_box_machines_list") or []),
    } for p in items]
    df = pd.DataFrame(rows).drop_duplicates("name")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"{len(df)} lockers -> {OUT}")
    print(df.status.value_counts().to_string())
    print(df.province.value_counts().to_string())


if __name__ == "__main__":
    main()
