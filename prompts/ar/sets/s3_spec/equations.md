# Set s3_spec - full specification

Every decision that determines the equation: the scope, the exact arithmetic, the encoding of
conditional constraints and the special cases.

## D1
For every event `e` in `inst.events` - departures, arrivals and the anchor events - add `m.d[e] = m.t[e] - inst.sched[e]`.

## D2
For every departure event `e` in `inst.departures` (anchors included), add `m.t[inst.arrival(e)] - m.t[e] = inst.sched[inst.arrival(e)] - inst.sched[e]`. For an anchor the difference is 0.

## R1
For every departure event `e` in `inst.departures` (anchors included, their maximal delay is 0), add `m.d[e] <= inst.max_delay[e]`. Arrival events are not constrained.

## R2
For every departure event `e` in `inst.departures`, anchors included: the sum of `m.x[(e, f)]` over `f` in `inst.partners[e]` (which contains `e` itself) equals 1.

## R3
For every departure event `e` and every `f` in `inst.partners[e]` (including `f = e`), with `M = inst.M`, add the two rows of the original model `m.t[e] - m.t[f] + M * m.x[(e, f)] <= inst.delta + M` and `m.t[e] - m.t[f] - M * m.x[(e, f)] >= -inst.delta - M`. If the literal is set, the departures of the two flights differ by at most `inst.delta`; otherwise the rows are void.

## R4
For every aircraft `i` and every pair of consecutive flight slots `e = (i, j)`, `e2 = (i, j + 2)` with `j >= 2` and `j + 2 < inst.n_events[i]` (the anchor slot is not concerned), and for every `f` in `inst.partners[e]` and `g` in `inst.partners[e2]`, add with `M = inst.M`: `m.t[g] - m.t[inst.arrival(f)] - M * m.x[(e, f)] - M * m.x[(e2, g)] >= mgt - 2 * M`. The required ground time is `mgt = inst.tat[i]` (the aircraft of the slots), except that if `f` and `g` belong to the same aircraft `k` (`f[0] == g[0]`), `k != inst.main`, and the scheduled gap `inst.sched[g] - inst.sched[inst.arrival(f)]` is smaller than `inst.tat[i]`, then `mgt` is that scheduled gap (a tight connection of the original schedule is tolerated). The row is binding only if both literals are set.

## R5
For every aircraft `i` and every pair of consecutive slots `e = (i, j)`, `e2 = (i, j + 2)` with `j >= 0` and `j + 2 < inst.n_events[i]` - the anchor slot `(i, 0)` included, whose flight arrives at the initial airport - and for every airport `A` among the destinations of `inst.partners[e]` and the origins of `inst.partners[e2]`: the sum of `m.x[(e2, g)]` over `g` in `inst.partners[e2]` with `inst.origin(g) == A` equals the sum of `m.x[(e, f)]` over `f` in `inst.partners[e]` with `inst.destination(f) == A`. Skip the pair if `i != inst.main` and `inst.destination(e) != inst.origin(e2)` (scheduled airports).

## R6
For every closure `c` (airport `A`, interval `[start, end)`) and every flight event `e = (i, j)` with `j >= 2` (departures and arrivals, anchors excluded) and `inst.airport[e] == A`: let the slot be `s = (i, j)` for a departure and `s = (i, j - 1)` for an arrival. The counted partners are the `f` in `inst.partners[s]`, except that if `i != inst.main` and the event is scheduled inside the closure (`start <= inst.sched[e] < end`), only partners with `f[0] == inst.main` count. If no partner counts, add nothing. Otherwise let `S` be the sum of `m.x[(s, f)]` over the counted partners, create a BoolVar `b` and add, with `M = inst.M`, `m.t[e] + M * b + M * S <= start - 1 + 2 * M` and `m.t[e] + M * b - M * S >= end - M`. With `S = 1` the event lies before the closure (`b = 1`) or at or after its end (`b = 0`); with `S = 0` the rows are void, so a flight of another aircraft scheduled during the closure that keeps its aircraft is exempt; `S >= 2` is infeasible.

## O1
Return `sum_e w[e] * m.d[e] + sum_{(e, f) in inst.pairs} 2 * c[e, f] * m.x[(e, f)]`. The first sum runs over every event in `inst.events` (departures, arrivals and anchors) with `w[e] = inst.delay_weight` (10) if `e[0] == inst.main` and `inst.high_priority_weight * inst.delay_weight` (1000) otherwise. In the second sum every pair of different partners appears once with the coefficient doubled (the original counts both orders); `c[e, f] = max(abs(inst.sched[e] - inst.alert_time), abs(inst.sched[f] - inst.alert_time)) + inst.swap_weight` if `e[0] == inst.main` or `f[0] == inst.main`, and `inst.high_priority_weight * inst.swap_weight` (100) otherwise. Keep literals `m.x[(e, e)]` cost nothing.

## O2
Return the sum of `m.t[e] - inst.sched[e]` over the departure events `e` of real flights (`inst.flight[e] is not None`, anchors excluded). Arrivals are not counted.
