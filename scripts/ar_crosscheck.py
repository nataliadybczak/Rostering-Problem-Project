"""Cross-check the aircraft-recovery model with the benchmark solvers on all three families.

    uv run python scripts/ar_crosscheck.py /path/to/ar-recovery [--seconds 120] > data/ar/crosscheck.csv

For every instance: optimal total departure delay of the benchmark reference (closures for every
flight), of our model with the original closure rule R6 and of our model with R6 replaced by a
closure for every flight (must equal the benchmark), and the number of events that the original
rule lets operate inside the closure.
"""
import argparse
import json
import logging
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ar import equations as E  # noqa: E402
from ar.data import INSTANCES, load, names  # noqa: E402
from ar.solve import solve  # noqa: E402


def r6_all_flights(m):
    inst = m.inst
    for cl in inst.closures:
        for i in inst.routes:
            for j in range(2, inst.n_events[i]):
                e = (i, j)
                if inst.airport[e] == cl["airport"]:
                    b = m.model.NewBoolVar("")
                    m.model.Add(m.t[e] <= cl["start"] - 1).OnlyEnforceIf(b)
                    m.model.Add(m.t[e] >= cl["end"]).OnlyEnforceIf(b.Not())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arbench_root")
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--family", action="append")
    args = ap.parse_args()
    sys.path.insert(0, args.arbench_root)
    warnings.filterwarnings("ignore")
    logging.disable(logging.CRITICAL)
    from arbench.model import solve as ab_solve
    print("instance,family,flights,benchmark,benchmark_status,original,original_status,all_flights,"
          "all_status,inside_closure,swaps_original")
    original = E.CONSTRAINTS[7]
    for fam in args.family or ["small", "domestic", "international"]:
        for name in names(fam):
            case = json.loads((INSTANCES / f"{name}.json").read_text())
            ref = ab_solve(case, seconds=args.seconds, workers=8, engine="reference")
            inst = load(name)
            E.CONSTRAINTS[7] = original
            ours = solve(inst, "O2", args.seconds)
            E.CONSTRAINTS[7] = E.Equation("R6", "closed airport", r6_all_flights, "constraint")
            allf = solve(inst, "O2", args.seconds)
            E.CONSTRAINTS[7] = original
            inside = 0
            if ours.solution:
                cl = inst.closures[0]
                inside = sum(1 for e in inst.events if e[1] >= 2 and inst.airport[e] == cl["airport"]
                             and cl["start"] <= ours.solution.t[e] < cl["end"])
            print(f"{name},{fam},{len(case['flights'])},{ref['objective']},{ref['status']},{ours.objective},"
                  f"{ours.status},{allf.objective},{allf.status},{inside},{ours.swaps}", flush=True)


if __name__ == "__main__":
    main()
