The model recovers one day of an airline's schedule after an airport closure.
- Every aircraft (a *route* `r = 0, 1, ...`) flies a fixed sequence of flights. The model works on
  *events* `e = (r, j)`: `(r, 0)` and `(r, 1)` are the departure and arrival of a zero-length
  *anchor* flight at the aircraft's initial airport at time 0; `(r, 2k+2)` and `(r, 2k+3)` are the
  departure and arrival of the k-th flight of the aircraft. An event is a departure iff `j` is even.
- A departure event is also a *slot*: the position of a flight in the rotation of its aircraft.
  Two flights of different aircraft may exchange their aircraft (a reciprocal *swap*); a flight
  is then flown in the slot of the other flight.
- Times are integer minutes from the start of the recovery window. Times belong to flights: `m.t[f]`
  is when flight `f` departs, whichever aircraft flies it.

The function receives `m`, an object with the following fields. Treat every field except `m.model` as read-only.

| Field | Meaning |
|---|---|
| `m.model` | `cp_model.CpModel` to which variables and constraints are added |
| `m.t[e]` | IntVar: actual time of event `e`, domain `[inst.sched[e], inst.horizon]` |
| `m.d[e]` | IntVar: delay of event `e`, domain `[0, inst.D]` |
| `m.x[(e, f)]` | BoolVar for every departure event `e` and `f` in `inst.partners[e]`: the flight of `f` is flown in slot `e`. `m.x[(e, f)]` and `m.x[(f, e)]` are the same variable; `m.x[(e, e)]` means the flight of `e` keeps its aircraft |
| `m.inst` | the instance (below) |

| Instance field | Meaning |
|---|---|
| `inst.routes` | list of aircraft (routes) `0 .. R-1` |
| `inst.tail[r]`, `inst.atype[r]`, `inst.capacity[r]` | registration, type and seats of aircraft `r` |
| `inst.tat[r]` | minimum ground time (turnaround) of aircraft `r`, min |
| `inst.initial[r]` | initial airport of aircraft `r` |
| `inst.n_events[r]` | number of events of route `r` (anchor included; always even) |
| `inst.events` | list of all events `(r, j)` |
| `inst.departures` | list of all departure events (`j` even), anchors included |
| `inst.airport[e]`, `inst.sched[e]` | airport and scheduled time of event `e` |
| `inst.flight[e]` | flight id of departure event `e`; `None` for an anchor |
| `inst.max_delay[e]` | maximal delay of the flight of departure event `e` (0 for an anchor) |
| `inst.pax[e]` | booked passengers of departure event `e` |
| `inst.arrival(e)` | arrival event `(r, j+1)` of departure event `e = (r, j)` |
| `inst.origin(e)`, `inst.destination(e)` | departure and arrival airport of the flight of departure event `e` |
| `inst.duration(e)` | scheduled duration of the flight of departure event `e` |
| `inst.partners[e]` | sorted list of departure events that may take slot `e`, `e` itself included: flights of other aircraft of the same type from the same airport, scheduled at most `inst.delta` apart, with enough seats both ways |
| `inst.pairs` | list of all pairs `(e, f)` of different partners, each pair once |
| `inst.airports` | list of airports |
| `inst.delta` | swap window, min |
| `inst.closures` | list of closures, dicts `{"airport": A, "start": s, "end": t}`: airport `A` is closed in `[s, t)` |
| `inst.main` | aircraft (route) of the alerted flight, the *main route* |
| `inst.alert_time` | scheduled departure of the alerted flight |
| `inst.M` | big-M constant of the model (5 000 000 000) |
| `inst.D`, `inst.horizon` | upper bounds of the delay and time variables |
| `inst.delay_weight`, `inst.swap_weight`, `inst.high_priority_weight` | weights of the objective: 10, 1 and 100 |
