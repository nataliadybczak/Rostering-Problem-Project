"""Instances of the aircraft-recovery case (docs/MODEL_AR.md, Sect. 2).

The data are the synthetic instances of the aircraft-recovery benchmark (data/ar/instances,
three families: small, domestic, international). The original model does not work on flights but
on *events*: every aircraft (route) is a sequence of departure and arrival events,

    (r, 0), (r, 1)              boundary anchor: departure and arrival at the initial airport, time 0
    (r, 2k + 2), (r, 2k + 3)    departure and arrival of the k-th flight of the aircraft

so an event ``e = (r, j)`` is a departure iff ``j`` is even. All times are integer minutes from
the start of the recovery window.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTANCES = ROOT / "data" / "ar" / "instances"

Event = tuple[int, int]

# weights of the original objective (solvers/src/ar_model.py)
DELAY_WEIGHT = 10
SWAP_WEIGHT = 1
HIGH_PRIORITY_WEIGHT = 100
BIG_M = 5_000_000_000


@dataclass
class Instance:
    name: str
    family: str
    tail: list[str]                                   # aircraft id of route r
    atype: list[str]                                  # aircraft type
    capacity: list[int]                               # seats
    tat: list[int]                                    # minimum ground time (turnaround), min
    available: list[int]                              # earliest departure of the aircraft, min
    initial: list[str]                                # initial airport
    n_events: list[int]                               # events of route r (anchor included)
    airport: dict[Event, str]                         # airport of the event
    sched: dict[Event, int]                           # scheduled time of the event
    flight: dict[Event, str | None]                   # flight id of a departure event (None: anchor)
    max_delay: dict[Event, int]                       # maximal delay of a departure event (anchor: 0)
    pax: dict[Event, int]                             # booked passengers of a departure event
    delta: int                                        # swap window, min
    closures: list[dict]                              # {"airport", "start", "end"}: closed in [start, end)
    main: int                                         # route of the alerted flight ("main route")
    alert_time: int                                   # scheduled departure of the alerted flight
    alert_flight: str
    D: int                                            # upper bound of every delay variable
    horizon: int                                      # upper bound of every time variable
    M: int = BIG_M
    delay_weight: int = DELAY_WEIGHT
    swap_weight: int = SWAP_WEIGHT
    high_priority_weight: int = HIGH_PRIORITY_WEIGHT
    partners: dict[Event, list[Event]] = field(default_factory=dict)
    pairs: list[tuple[Event, Event]] = field(default_factory=list)

    @property
    def routes(self) -> list[int]:
        return list(range(len(self.tail)))

    @property
    def events(self) -> list[Event]:
        return [(r, j) for r in self.routes for j in range(self.n_events[r])]

    @property
    def departures(self) -> list[Event]:
        return [(r, j) for r in self.routes for j in range(0, self.n_events[r], 2)]

    @property
    def airports(self) -> list[str]:
        return sorted(set(self.airport.values()))

    def arrival(self, e: Event) -> Event:
        """Arrival event of the departure event ``e``."""
        return (e[0], e[1] + 1)

    def origin(self, e: Event) -> str:
        return self.airport[e]

    def destination(self, e: Event) -> str:
        return self.airport[(e[0], e[1] + 1)]

    def duration(self, e: Event) -> int:
        return self.sched[(e[0], e[1] + 1)] - self.sched[e]


def _alerted(case: dict) -> dict:
    """The flight the generator disrupted: the first draw of Random(scenario_seed)."""
    return random.Random(case["scenario_seed"]).choice(case["flights"])


def from_case(case: dict) -> Instance:
    aircraft = case["aircraft"]
    index = {a["id"]: r for r, a in enumerate(aircraft)}
    legs: list[list[dict]] = [[] for _ in aircraft]
    for f in case["flights"]:
        legs[index[f["tail"]]].append(f)
    airport, sched, flight, max_delay, pax, n_events = {}, {}, {}, {}, {}, []
    for r, a in enumerate(aircraft):
        airport[r, 0] = airport[r, 1] = a["initial_airport"]
        sched[r, 0] = sched[r, 1] = 0
        flight[r, 0], max_delay[r, 0], pax[r, 0] = None, 0, 0
        for k, f in enumerate(sorted(legs[r], key=lambda f: f["std"])):
            j = 2 * k + 2
            airport[r, j], airport[r, j + 1] = f["origin"], f["destination"]
            sched[r, j], sched[r, j + 1] = f["std"], f["std"] + f["duration"]
            flight[r, j], max_delay[r, j], pax[r, j] = f["id"], f["max_delay"], f["pax"]
        n_events.append(2 * len(legs[r]) + 2)
    alert = _alerted(case)
    D = max(f["max_delay"] for f in case["flights"])
    inst = Instance(
        name=case["id"], family=case["family"], tail=[a["id"] for a in aircraft],
        atype=[a["type"] for a in aircraft], capacity=[a["capacity"] for a in aircraft],
        tat=[a["tat"] for a in aircraft], available=[a["available"] for a in aircraft],
        initial=[a["initial_airport"] for a in aircraft], n_events=n_events, airport=airport, sched=sched,
        flight=flight, max_delay=max_delay, pax=pax, delta=case["delta"], closures=list(case["closures"]),
        main=index[alert["tail"]], alert_time=alert["std"], alert_flight=alert["id"], D=D,
        horizon=max(sched.values()) + D)
    _screen(inst)
    return inst


def _screen(inst: Instance) -> None:
    """Swap candidates: departure events of real flights of different aircraft of the same type,
    leaving the same airport, scheduled at most ``delta`` apart, each aircraft able to seat the
    passengers of the other flight. Every departure event is also its own partner (keep)."""
    deps = inst.departures
    inst.partners = {e: [e] for e in deps}
    inst.pairs = []
    for a, e in enumerate(deps):
        for f in deps[a + 1:]:
            if inst.flight[e] is None or inst.flight[f] is None or e[0] == f[0]:
                continue
            if (inst.atype[e[0]] == inst.atype[f[0]] and inst.origin(e) == inst.origin(f)
                    and abs(inst.sched[e] - inst.sched[f]) <= inst.delta
                    and inst.pax[e] <= inst.capacity[f[0]] and inst.pax[f] <= inst.capacity[e[0]]):
                inst.pairs.append((e, f))
                inst.partners[e].append(f)
                inst.partners[f].append(e)
    for e in deps:
        inst.partners[e].sort()


def load(name: str) -> Instance:
    return from_case(json.loads((INSTANCES / f"{name}.json").read_text()))


def names(family: str | None = None) -> list[str]:
    out = sorted(p.stem for p in INSTANCES.glob("*_s*_c*.json"))
    return [n for n in out if family is None or n.startswith(family + "_")]
