# Set s3_spec - full specification in natural language

Every `## <ID>` section is the description inserted into the prompt of that equation.
- It states the exact rules, the variable domains and where the outputs are stored, but contains no code.
- `python -m rostering.prompting --case vrp prompts --set s3_spec` shows the resulting prompts.

## D1
For every visit `u`, define an integer variable for its service time with domain 0 to
`inst.sigma0 + inst.sigma1 * len(inst.parcels)`. It equals `inst.sigma0` times `m.vis[u]` plus
`inst.sigma1` times the number of parcels delivered at `u` (the sum of `m.z[(p, u)]` over all
parcels). Store it in `m.service[u]`.

## D2
For every van (used or not), define an integer variable with domain -86400 to 86400 equal to the
return time minus the departure time of the van. Store it in `m.dur[v]`.

## D3
Define one integer variable with domain 0 to the number of parcels, equal to the sum of
`m.z[(p, u)]` over all parcels `p` and all visits `u = (l, n)` whose locker `l` is not the home
locker of `p`. Store it in `m.redir`.

## R1
For every visit, the sum over all vans of `m.y[(v, u)]` is at most 1.

## R2
For every van, add one `AddCircuit` constraint over the nodes `inst.nodes`: an arc `(i, j)` with the
literal `m.a[(v, i, j)]` for every pair of different nodes, a self-loop `(n, n)` with the literal
"not `m.y[(v, u)]`" for the node `n = inst.node[u]` of every visit, and a self-loop `(0, 0)` with the
literal "not `m.used[v]`" for the depot. Then the depot (if the van is used) and the visits the van
makes form exactly one cycle of the arcs it drives, and nodes with a true self-loop are skipped.

## R3
For every van and visit, `m.y[(v, u)]` is at most `m.used[v]`. For every van, `m.used[v]` is at most
the sum of `m.y[(v, u)]` over all visits.

## R4
For every van `v` and every pair of different nodes `i`, `j`, enforce only when `m.a[(v, i, j)]` is
true (the visit at a node is the `u` with `inst.node[u]` equal to that node; `m.service` comes from
the service-time equation):
- if `i` is the depot: start of the visit at `j` >= `m.dep[v] + inst.tau[0][j]`;
- if `j` is the depot: `m.ret[v]` >= start of the visit at `i` + its service time + `inst.tau[i][0]`;
- otherwise: start of the visit at `j` >= start of the visit at `i` + its service time +
  `inst.tau[i][j]`.

## R5
For every visit `u = (l, n)`, enforced only when `m.vis[u]` is true: `m.T[u] >= inst.open[l]` and
`m.T[u] + m.service[u] <= inst.close[l]`.

## R6
For every van (used or not), define an integer overtime variable with domain 0 to `inst.ot_max` and
store it in `m.ot[v]`. Require `m.dep[v] >= inst.start[v]` and `m.ret[v] <= inst.end[v] + m.ot[v]`.

## R7
For every locker `l` and every pair of consecutive slots `n`, `n + 1` (with `n + 1` at most
`inst.max_visits[l]`): `m.vis[(l, n + 1)] <= m.vis[(l, n)]`, and, enforced only when
`m.vis[(l, n + 1)]` is true, `m.T[(l, n + 1)] >= m.T[(l, n)] + m.service[(l, n)]`.

## R8
For every van type, take the vans of that type in the order of `inst.vans`. For every two
consecutive vans `v`, `v'` of this list: `m.used[v] >= m.used[v']`.

## K1
For every parcel, the sum of `m.z[(p, u)]` over all visits is at most 1.

## K2
For every express parcel, the sum of `m.z[(p, u)]` over all visits equals 1.

## K3
For every parcel and visit, `m.z[(p, u)] <= m.vis[u]`.

## K4
For every van `v`: the sum over the visits `u` it makes (`m.y[(v, u)]` true) of the volume delivered
at `u` (the sum of `inst.vol[p] * m.z[(p, u)]`) is at most `inst.Q[v]`. Linearise the product: for
every van and visit an integer variable with domain 0 to the total volume of all parcels that is at
least the volume delivered at `u`, enforced only when `m.y[(v, u)]` is true; the sum of these
variables over the visits is at most `inst.Q[v]`. Parcels delivered at visits of other vans do not
count.

## K5
As the volume constraint, with weights `inst.wt[p]` and the payload `inst.W[v]`: for every van, the
total weight of the parcels delivered at the visits it makes is at most `inst.W[v]` (linearised with
one integer variable per van and visit, at least the weight delivered at the visit when
`m.y[(v, u)]` is true).

## K6
For every visit, `m.vis[u]` is at most the sum of `m.z[(p, u)]` over all parcels.

## L1
For every parcel `p` and visit `u`: the sum of `m.w[(p, u, k)]` over the sizes `k` in
`inst.fits(p)` equals `m.z[(p, u)]`, and `m.w[(p, u, k)] == 0` for the sizes not in `inst.fits(p)`.

## L2
For every locker `l`, every slot `n` from 1 to `inst.max_visits[l]` and every size `k`, enforced
only when `m.vis[(l, n)]` is true:
`inst.H * F <= inst.H * inst.free[(l, k)] + inst.pick[(l, k)] * (m.T[(l, n)] - inst.T0)`, where `F`
is the sum of `m.w[(p, (l, j), k)]` over all parcels and all slots `j = 1 .. n` (cumulative, not only
slot `n`). Keep this integer form; the term with `m.T` may be negative.

## L3
For every parcel `p` and visit `u = (l, n)` with `l` not in `inst.locations(p)`: `m.z[(p, u)] == 0`.

## O1
Return the transport cost in grosze: the sum over vans of `inst.fixed[v] * m.used[v]` plus the sum
over all arcs `(v, i, j)` of `(inst.cost_km[v] * inst.dist[i][j] // 1000) * m.a[(v, i, j)]` (integer
division per arc, before multiplying by the arc literal).

## O2
Return the sum over the parcels that are not express of `inst.value[p] * (1 - S_p)`, where `S_p` is
the sum of `m.z[(p, u)]` over all visits.

## O3
Return `m.redir`.

## O4
Define two integer variables `hi` and `lo` with domain -86400 to 86400. For every van, enforced
only when `m.used[v]` is true: `hi >= m.dur[v]` and `lo <= m.dur[v]`. Add `hi >= lo`. Return
`hi - lo`. When minimised this is the longest minus the shortest duration of the used vans, and 0 if
no van is used.

## O5
Return the sum of `m.ot[v]` over all vans.

## O6
Define an integer variable `Z` with domain 0 to `100 * m.targets.scale`. For every key in "O1" to
"O5" with `span = m.targets.nadir[key] - m.targets.ideal[key] > 0`, require
`Z >= (m.objectives[key] - m.targets.ideal[key]) * (m.targets.scale // span)`. Skip keys with
`span <= 0`. Return `Z`.
