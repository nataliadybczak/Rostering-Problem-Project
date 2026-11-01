The model plans one day of parcel deliveries from one depot to the parcel lockers of a city.
- Vans leave the depot, visit lockers and return; each used van makes a single tour.
- A locker may be visited several times during the day, by the same or by different vans. Its
  visits are slots `u = (l, 1), (l, 2), ...`; each slot is a node of the routing graph.
- A delivered parcel takes one locker compartment. Compartments have sizes `"A" < "B" < "C"`.
  Customers empty compartments during the day, so more of them are free at a later visit.
- All data are integers: times in seconds from midnight, distances in metres, volumes in
  decilitres, weights in hectograms, money in grosze.

The function receives `m`, an object with the following fields. Treat every field except `m.model` and the output fields as read-only.

| Field | Meaning |
|---|---|
| `m.model` | `cp_model.CpModel` to which variables and constraints are added |
| `m.used[v]` | BoolVar: van `v` is used (leaves the depot) |
| `m.y[(v, u)]` | BoolVar: van `v` makes visit `u` (for every van and visit) |
| `m.vis[u]` | BoolVar: visit `u` takes place; already constrained to `max_v m.y[(v, u)]` |
| `m.a[(v, i, j)]` | BoolVar: van `v` drives from node `i` to node `j` (every pair of nodes `i != j`) |
| `m.T[u]` | IntVar in [0, 86400]: start time of visit `u` |
| `m.dep[v]`, `m.ret[v]` | IntVar in [0, 86400]: departure from / return to the depot of van `v` |
| `m.z[(p, u)]` | BoolVar: parcel `p` is delivered at visit `u` (every parcel and visit) |
| `m.w[(p, u, k)]` | BoolVar: parcel `p` is put into a compartment of size `k` at visit `u` (every parcel, visit and size) |
| `m.targets` | targets of the compromise objective: dicts `m.targets.ideal[key]`, `m.targets.nadir[key]` for keys `"O1"` ... `"O5"`, and the integer `m.targets.scale` |
| `m.inst` | the instance (below) |

| Instance field | Meaning |
|---|---|
| `inst.vans` | list of van ids |
| `inst.vtype[v]` | type of the van (`"small"`, `"large"`) |
| `inst.Q[v]`, `inst.W[v]` | volume capacity (dl) and payload (hg) |
| `inst.start[v]`, `inst.end[v]` | shift of the van (s) |
| `inst.ot_max` | maximal overtime of a van (s) |
| `inst.fixed[v]`, `inst.cost_km[v]` | cost of using the van (grosze) and cost per km (grosze) |
| `inst.lockers` | list of locker ids |
| `inst.open[l]`, `inst.close[l]` | opening hours of the locker on that day (s) |
| `inst.free[(l, k)]` | compartments of size `k` free at time `inst.T0` |
| `inst.pick[(l, k)]` | compartments of size `k` emptied by customers during `[inst.T0, inst.T0 + inst.H]`, at a constant rate |
| `inst.alt[l]` | list of alternative lockers of `l` |
| `inst.max_visits[l]` | number of visit slots of `l` |
| `inst.visits` | list of visits `(l, n)`, `n = 1 .. inst.max_visits[l]` |
| `inst.node[u]` | node of visit `u` (1, 2, ...); node `0` is the depot |
| `inst.nodes` | list of all nodes: `[0] + [inst.node[u] for u in inst.visits]` |
| `inst.tau[i][j]`, `inst.dist[i][j]` | travel time (s) and distance (m) between nodes; 0 between two visits of the same locker |
| `inst.parcels` | list of parcel ids |
| `inst.home[p]` | locker the parcel is addressed to |
| `inst.size[p]` | size of the parcel (`"A"`, `"B"`, `"C"`) |
| `inst.vol[p]`, `inst.wt[p]` | volume (dl) and weight (hg) |
| `inst.express` | set of express parcels |
| `inst.value[p]` | value of delivering the parcel |
| `inst.sigma0`, `inst.sigma1` | service time per stop and per parcel (s) |
| `inst.T0`, `inst.H` | start and length of the period in which compartments are emptied (s) |
| `inst.locations(p)` | list: home locker of `p` followed by its alternatives |
| `inst.fits(p)` | list of compartment sizes that fit `p`: its size and the larger ones |

Output fields filled by other equations (available only when listed as already available):
- `m.service[u]` - service time of visit `u`
- `m.dur[v]` - route duration of van `v`
- `m.redir` - number of redirected parcels
- `m.ot[v]` - overtime of van `v`
- `m.objectives["O1"]` ... `m.objectives["O5"]` - the objectives
