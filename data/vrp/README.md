# VRP data: Kraków parcel lockers

| File | Source |
|---|---|
| `inpost_points.csv` | all InPost parcel lockers in Poland, public ShipX API (`uv run python scripts/fetch_inpost_points.py`) |
| `krakow/` | instance built by `uv run python -m vrp.instance` (needs the OSRM server below) |
| `osm/` | OpenStreetMap extract and OSRM graph, not in git (613 MB) |

## Road matrix (OSRM, car profile)

```bash
cd data/vrp/osm
curl -LO https://download.geofabrik.de/europe/poland/malopolskie-latest.osm.pbf
IMG=ghcr.io/project-osrm/osrm-backend
docker run --rm -v "$PWD:/data" $IMG osrm-extract -p /opt/car.lua /data/malopolskie-latest.osm.pbf
docker run --rm -v "$PWD:/data" $IMG osrm-partition /data/malopolskie-latest.osrm
docker run --rm -v "$PWD:/data" $IMG osrm-customize /data/malopolskie-latest.osrm
docker run -d --name osrm-krk -p 5050:5000 -v "$PWD:/data" $IMG \
    osrm-routed --algorithm mld --max-table-size 2000 /data/malopolskie-latest.osrm
```

## Real vs generated

Real: locker positions, indoor/outdoor, opening hours, alternative lockers, road times and distances.
Generated from the seed (InPost does not publish them): depot position, compartments per locker and
their occupancy, parcels (size, dimensions, weight, priority), fleet. All assumptions are constants
at the top of `vrp/instance.py` and are copied into `krakow/meta.json`.
