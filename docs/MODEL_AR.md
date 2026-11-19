# Aircraft recovery with reciprocal swaps - mathematical specification

Third case of the study, after rostering (`docs/MODEL.md`) and parcel-locker routing
(`docs/MODEL_VRP.md`). An airport is closed for a while; the airline recovers its day by delaying
flights and by exchanging aircraft between flights (*swaps*).

Unlike the other two cases the equations are **not ours**: they are the equations of the
original CP model of the aircraft-recovery benchmark (`ar-recovery/solvers/src/ar_model.py`,
class `AircraftRecovery`), in their original encoding (linear rows with big-M terms). We only
cut the model into one function per equation family and made the families that the benchmark
data do not exercise inactive (Sect. 7). The benchmark's own compact model
(`arbench/model.py`) and its adapter around the original (`arbench/legacy_adapter.py`) serve as
an independent cross-check (Sect. 8).

Implementation: `ar/data.py` (instances), `ar/model.py` (variables), `ar/equations.py` (one
function per equation), `ar/oracles.py` (independent oracles), `ar/verify.py` (isolated checks,
`uv run python -m ar.verify --all`), `ar/solve.py` (full model), tests in `tests/test_ar.py`.

## 1. Data

Synthetic instances of the benchmark, copied to `data/ar/instances/` (generator
`arbench/generate.py`, version 1.0.0; *not* airline observations):

| Family | Instances | Aircraft | Flights | Airports | Turnaround | Closure |
|---|---|---|---|---|---|---|
| small | 12 | 6 | 30 | 8 | 30 min | hub, 30/60/90/120 min |
| domestic | 50 | 15 | 105 | 26 | 30 min | hub, 30/60/90/120 min |
| international | 40 | 40 | 393 | 40 | 40 min | hub, 30/60/90/120 min |

Hub-and-spoke rotations (every aircraft alternates between the hub and a spoke), two aircraft
types (`A`, `B`), 180 seats, maximal delay 600 min per flight, swap window `delta = 60` min.
Each instance closes the airport of one randomly drawn flight (the *alerted* flight) for
30-120 min, starting at or up to 10 min before its departure or arrival. Times are integer
minutes from the start of the recovery window.

## 2. Events

The original model does not index flights but **events**. Aircraft `r` (a *route*) is a
sequence of events `(r, j)`:

| Event | Meaning | Airport | Scheduled time |
|---|---|---|---|
| `(r, 0)`, `(r, 1)` | anchor: departure and arrival of a zero-length boundary flight | initial airport | 0 |
| `(r, 2k+2)` | departure of the k-th flight of the aircraft | origin | STD |
| `(r, 2k+3)` | arrival of the k-th flight | destination | STD + duration |

An event is a departure iff `j` is even. A departure event is also a **slot**: the position of a
flight in the rotation of aircraft `r`. Swapping means that another flight is flown in this slot.

Parameters (`m.inst`):

| Symbol | Field | Meaning |
|---|---|---|
| `sched[e]` | `inst.sched[e]` | scheduled time of event `e` |
| `airport[e]` | `inst.airport[e]` | airport of event `e` |
| `origin(e)`, `destination(e)` | `inst.origin(e)`, `inst.destination(e)` | airports of the flight of departure event `e` |
| `arr(e)` | `inst.arrival(e)` | arrival event `(r, j+1)` of departure event `(r, j)` |
| `maxdelay[e]` | `inst.max_delay[e]` | maximal delay of the flight of `e` (anchor: 0) |
| `tat[r]` | `inst.tat[r]` | minimum ground time of aircraft `r` |
| `delta` | `inst.delta` | swap window (60 min) |
| `M` | `inst.M` | big-M of the original model, 5 000 000 000 |
| `main` | `inst.main` | route of the alerted flight (the original's *main route*) |
| `alert` | `inst.alert_time` | scheduled departure of the alerted flight |
| `partners[e]` | `inst.partners[e]` | departure events that may take slot `e`, `e` itself included |
| closures | `inst.closures` | `{"airport", "start", "end"}`: closed in `[start, end)` |

**Swap candidates** (`partners`, screened once from the data, as in the benchmark): two
departure events of real flights of *different* aircraft of the *same type*, leaving from the
*same airport*, scheduled at most `delta` apart, each aircraft able to seat the booked passengers
of the other flight. A swap is reciprocal: if flight `f` takes slot `e`, flight `e` takes slot `f`.

## 3. Variables (original `load_variables`)

| Variable | Domain | Meaning |
|---|---|---|
| `t[e]` | `[sched[e], horizon]` | actual time of event `e`; `horizon = max sched + max delay` |
| `d[e]` | `[0, D]` | delay of event `e`, `D = 600` |
| `x[e, f]` | {0, 1} | for `f ∈ partners[e]`: the flight of `f` is flown in slot `e`. `x[e, f]` and `x[f, e]` are the same literal (reciprocity), `x[e, e]` = the flight keeps its aircraft |

Times belong to flights, not to slots: `t[f]` is when flight `f` departs, whichever aircraft
flies it.

## 4. Definitions

| Id | Original | Equation |
|---|---|---|
| D1 | `delay_definition`, DELAY_DEFINITION | `d[e] = t[e] − sched[e]` for **every** event: departures, arrivals and anchors |
| D2 | `flight_time_rules`, FLIGHT_TIME | `t[arr(e)] − t[e] = sched[arr(e)] − sched[e]` for every departure event (the flight keeps its scheduled duration; anchor: 0) |

## 5. Restrictions

| Id | Original | Equation |
|---|---|---|
| R1 | `max_delay_rule`, MAX_DELAY | `d[e] ≤ maxdelay[e]` for every departure event; the anchor has `maxdelay = 0`, which pins it to time 0 |
| R2 | `one_at_time_swap_rules`, ONE_SWAP | `Σ_{f ∈ partners[e]} x[e, f] = 1` for every departure event (anchors included): exactly one flight per slot |
| R3 | `swap_in_delta_time_range_rule`, SOFT_DELTA (hard) | for every `e` and `f ∈ partners[e]`: `t[e] − t[f] + M x[e,f] ≤ delta + M` and `t[e] − t[f] − M x[e,f] ≥ −delta − M`: swapped flights depart at most `delta` apart (also after delays) |
| R4 | `mgt_rules`, MGT / SOFT_MGT (hard) | for every aircraft `i` and consecutive **flight** slots `e = (i, j)`, `e' = (i, j+2)`, `j ≥ 2`, every `f ∈ partners[e]`, `g ∈ partners[e']`: `t[g] − t[arr(f)] − M x[e,f] − M x[e',g] ≥ mgt − 2M`, `mgt = tat[i]`; **except** `mgt = sched[g] − sched[arr(f)]` if `f` and `g` belong to the same aircraft `k ≠ main` and this scheduled gap is below `tat[i]` |
| R5 | `airport_rule`, SOFT_AIRPORT (hard) | for every aircraft `i`, consecutive slots `e = (i, j)`, `e' = (i, j+2)` with `j ≥ 0` (the anchor slot included) and every airport `A`: `Σ_{g ∈ partners[e'], origin(g)=A} x[e',g] = Σ_{f ∈ partners[e], destination(f)=A} x[e,f]` — the next flight leaves from where the previous one arrived; with the anchor this places the first flight at the initial airport. Skipped for `i ≠ main` if the scheduled destination of `e` differs from the scheduled origin of `e'` (never in the data) |
| R6 | `closed_airport_rule`, SOFT_CLOSED_AIRPORT (hard) | for every closure `(A, [start, end))` and every flight event `e = (i, j)`, `j ≥ 2`, at airport `A`: slot `s = (i, j)` or `(i, j−1)` for an arrival; `S = Σ x[s, f]` over the **counted** partners `f`; if no partner counts, no rows. With a new BoolVar `b`: `t[e] + M b + M S ≤ start − 1 + 2M` and `t[e] + M b − M S ≥ end − M` |

**Counted partners in R6.** If `i ≠ main` and the event is *scheduled* inside the closure
(`start ≤ sched[e] < end`), only partners `f` of the main aircraft count. Consequences:

- `S = 1` (one counted literal on): the event is before the closure (`b = 1`) or at/after its end (`b = 0`);
- `S = 0`: the rows are void. **A flight of another aircraft that is scheduled during the
  closure and keeps its aircraft is exempt from the closure** (Sect. 9);
- `S ≥ 2`: infeasible (both sides at once).

## 6. Objectives

| Id | Original | Objective |
|---|---|---|
| O1 | `build_objective` | `Σ_e w[e] d[e] + Σ_{e≠f partners} 2 c[e,f] x[e,f]` (each unordered pair once, coefficient doubled because the original adds every ordered pair), `w[e] = 10` if `e` belongs to the main aircraft else `1000` (`DELAY_WEIGHT`, `HIGH_PRIORITY_WEIGHT · DELAY_WEIGHT`), over **every** event (arrivals and anchors too); `c[e,f] = max(|sched[e] − alert|, |sched[f] − alert|) + 1` if `e` or `f` belongs to the main aircraft, else `100` |
| O2 | benchmark KPI (`arbench`) | total departure delay of real flights `Σ_{e departure, j ≥ 2} (t[e] − sched[e])` |

O1 is the original objective (the switches of soft rows are dropped because all rows are hard).
It protects the other aircraft: their delays cost 100 times more, swaps far from the alert cost
more. O2 is the measure used by the benchmark to compare methods.

## 7. What is not used, and what was changed

- **Inactive families** (no data in the benchmark instances): optional and mandatory
  maintenance (`unassign_event`, `maintenance_reschedule`, `*_optional_maintenance_*`), minimum
  connection times (`mct_rules`), fixed links, closed sectors, curfew dispensation and closures
  restricted to tails or aircraft types. With these data their rows are empty or void.
- **Soft rows are hard.** The original adds a switch literal with coefficient `10^8` to every
  `SOFT_*` row and pays for it in the objective; the benchmark fixes every switch to 0. We do
  not create switches.
- **Swap literals** exist only for departure events of real flights that pass the screening
  (Sect. 2) and for the keep literal `x[e, e]`; the original also creates literals for arrival
  events and unscreened pairs, which the benchmark fixes to 0.
- **Closures** are passed to R6 as curfews without tail/type restrictions; the original's
  `range(start, stop − 1)` conversion is replaced by the half-open interval `[start, end)` of the
  benchmark, so that `start − 1` and `end` are the last minute before and the first minute after.
- **MGT** is the turnaround `tat` of the slot's aircraft (the benchmark replaces the
  proprietary MGT database in the same way).
- **Main route.** The original takes the route of the alerted leg; the benchmark adapter
  uses flight 0. We recover the alerted flight from the generator: it is the first draw of
  `Random(scenario_seed)` from the flights.
- The availability constraint of the adapter (`t ≥ available` for the first slot) is redundant
  on these data (`available = 0`) and omitted.

## 8. Cross-check with the benchmark (`scripts/ar_crosscheck.py`, `data/ar/crosscheck.csv`)

With R6 replaced by a closure for **every** flight, the optimal total departure delay (O2) of our
model equals the benchmark reference (`arbench/model.py`) on all 102 instances (12 small, 50
domestic, 40 international, all optimal, 120 s limit). With the original R6 it is lower on 52 of
them:

| Family | Instances | Lower with original R6 | Total delay, benchmark | Total delay, original R6 | Events inside the closure (mean) |
|---|---|---|---|---|---|
| small | 12 | 5 | 4 860 | 2 270 (−53 %) | 1.8 |
| domestic | 50 | 24 | 38 135 | 8 030 (−79 %) | 6.0 |
| international | 40 | 23 | 94 020 | 8 165 (−91 %) | 15.0 |

## 9. Hidden decisions of the original encoding

What a model of the rules "an aircraft flies one flight after another, swaps within an hour,
no movements at a closed airport" would not say, and what the original encodes:

1. **Closure exemption (R6).** Flights of other aircraft scheduled inside the closure are exempt
   unless they are swapped with the main aircraft. The original evidently treats a closure as
   the problem of one alerted aircraft; on the benchmark data this lets up to half of the
   hub's movements operate during the closure and lowers the total delay by 53-91 %.
2. **Tolerance of tight connections (R4).** A ground time below `tat` is accepted between two
   flights of the same non-main aircraft if the schedule already had it.
3. **Big-M with `M = 5·10^9`** and the one-sided activation by *two* literals (R4) or by a sum of
   literals (R6, where two literals make the rows infeasible).
4. **Anchor events.** A zero-length boundary flight per aircraft carries the initial airport into
   R5 and is pinned to time 0 by R1 and D2.
5. **Delays of arrivals and anchors** enter D1 and O1 (each delayed flight is counted twice in O1,
   once at departure and once at arrival), unlike the benchmark KPI O2.
6. **Doubled swap costs** in O1 (ordered pairs) and the cost `max(|sched − alert|) + 1` measured
   from the alerted departure.
7. **Weights 10 / 1000** make every minute of delay of another aircraft as expensive as 100
   minutes of the main aircraft.

## 10. Verification

`ar/verify.py` fixes `t`, `d` and `x` to 30 solutions of `small_s2027_c1006_d90` (main aircraft
2, hub closed 470-560): the optimal solution for O2 (one swap), its re-timed version and
mutations (12 operators: shifted flights or arrivals, wrong delays, swaps switched on or off,
extra or missing literals, events moved into the closure, delays above the maximum, short
ground times, swaps outside the window, moved anchors), half of them re-timed or synchronised.
Restrictions are checked by feasibility, objectives by the optimum with all decisions fixed.
All ten reference functions pass; seven wrong variants (closure for all flights, closure only
at departures, at most one flight per slot, strict swap window, delays of departures only, swap
costs counted once, arrival delays in O2) are rejected (`tests/test_ar.py`).
