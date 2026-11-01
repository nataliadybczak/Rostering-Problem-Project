# Parcel-locker routing with loading - mathematical specification (v3)

Second case of the study, after rostering (`docs/MODEL.md`). One day of last-mile delivery from
one depot to the InPost parcel lockers of Kraków. Three coupled decisions:

1. **routing** - which vans visit which lockers, how many times, in which order, within opening
   hours and shifts;
2. **vehicle knapsack** - which parcels are loaded, since the fleet cannot carry everything;
3. **locker knapsack** - which compartment (A/B/C) each delivered parcel takes, with size dominance
   (a parcel fits a compartment of its size or larger); compartments are freed during the day by
   customers collecting parcels, so a full locker can be visited again later, or the parcel is
   redirected to an alternative locker.

Decisions taken (2026-11-01): a locker may be visited several times and by several vans
(when it is short of space); express parcels must be delivered (hard); returns / pickups at
lockers are left for the next stage.

Data: `data/vrp/krakow/` (`uv run python -m vrp.instance`, see `data/vrp/README.md`).
Seed 0, 2026-12-01: 781 lockers (291 short of space at dispatch), 23 371 parcels (259 m³,
3 481 express), 35 vans (236 m³).

Implementation: one function per equation in `vrp/equations.py`, an independent oracle per
equation in `vrp/oracles.py`, isolated checks in `vrp/verify.py` (`uv run python -m vrp.verify --all`),
the monolithic solver for small instances in `vrp/solve.py`, tests in `tests/test_vrp.py`.
Units in the code: seconds, metres, decilitres, hectograms, grosze (`vrp/data.py`).

## 1. Sets

| Symbol | Meaning |
|---|---|
| `V` | vans |
| `L` | lockers |
| `M_l = {1..m_l}` | visit slots of locker `l` (`m_l = 3` if short of space at dispatch, else 1) |
| `U = {(l, n) : l ∈ L, n ∈ M_l}` | visit nodes; node `0` is the depot, `N = {0} ∪ U` |
| `P` | parcels; home locker `h(p)` |
| `P^E ⊆ P` | express parcels |
| `K = {A, B, C}` | compartment sizes, ordered `A < B < C` |
| `K_p = {k ∈ K : k ≥ size_p}` | compartments that fit parcel `p` |
| `Alt_l ⊆ L` | alternative lockers of `l` (InPost API) |
| `Loc_p = {h(p)} ∪ Alt_{h(p)}` | lockers where `p` may be delivered |
| `U_p = {(l, n) ∈ U : l ∈ Loc_p}` | visits at which `p` may be delivered |

## 2. Parameters

| Symbol | Meaning |
|---|---|
| `τ_ij, δ_ij` | travel time (s, rounded up) and distance (m) by car, OSRM; between visits of the same locker `τ = δ = 0` |
| `[open_l, close_l]` | opening window of `l` on the day (24/7 → `[0, 1440]`) |
| `[start_v, end_v]` | shift of van `v`; `OTmax` maximal overtime; `T0` start of the day's shifts |
| `Q_v, W_v` | usable volume (l) and payload (kg) |
| `vol_p, wt_p, val_p` | parcel volume, weight, value (express > standard) |
| `free_lk` | free compartments of size `k` at locker `l` at `T0` |
| `pick_lk` | compartments of size `k` emptied by customers during the shift, released uniformly over `[T0, T0 + H]` |
| `σ0, σ1` | service time per stop and per parcel |
| `F_v, c_v` | fixed cost of using `v`, cost per km |

## 3. Variables

| Variable | Domain | Meaning |
|---|---|---|
| `used_v` | {0,1} | van `v` leaves the depot |
| `y_vu` | {0,1} | van `v` makes visit `u = (l, n)` |
| `vis_u` | {0,1} | `vis_u = max_v y_vu` (defined with the variables, not an equation) |
| `a_vij` | {0,1} | van `v` drives from node `i` to node `j` |
| `T_u` | [0, 1440] | start of visit `u` |
| `d_v, r_v` | [0, 1440] | departure from / return to the depot of `v` |
| `z_pu` | {0,1} | parcel `p` is delivered at visit `u` (all `u ∈ U`; L3 restricts to `U_p`) |
| `w_puk` | {0,1} | ... into a compartment of size `k` (all `k ∈ K`; L1 restricts to `K_p`) |

Auxiliary variables created by single equations: `ot_v` (R6), `q_vu, g_vu` (K4, K5), `s_u, dur_v,
redir` (D1-D3), `Z` (O6).

## 4. Constraints

### Routing

| Id | Equation | Meaning |
|---|---|---|
| R1 | `Σ_v y_vu ≤ 1  ∀u` | each visit made by at most one van (a locker may still get several vans through several visits) |
| R2 | `AddCircuit(a_v·· ∪ {loop_vu = ¬y_vu} ∪ {loop_v0 = ¬used_v})  ∀v` | each used van makes one tour from the depot (no subtours) |
| R3 | `y_vu ≤ used_v`, `used_v ≤ Σ_u y_vu` | a van is used iff it visits something |
| R4 | `a_vij ⇒ T_j ≥ T_i + s_i + τ_ij`; `a_v0j ⇒ T_j ≥ d_v + τ_0j`; `a_vi0 ⇒ r_v ≥ T_i + s_i + τ_i0` | time along the tour |
| R5 | `vis_u ⇒ open_l ≤ T_u`, `T_u + s_u ≤ close_l` | visit inside opening hours (`vis_u = Σ_v y_vu`) |
| R6 | `d_v ≥ start_v`, `r_v ≤ end_v + ot_v` | shift; overtime as slack |
| R7 | `vis_(l,n+1) ≤ vis_(l,n)`, `vis_(l,n+1) ⇒ T_(l,n+1) ≥ T_(l,n) + s_(l,n)` | visit slots used in order, visits do not overlap |
| R8 | `used_v ≥ used_v'` for consecutive identical vans | symmetry breaking |

### Vehicle knapsack

| Id | Equation | Meaning |
|---|---|---|
| K1 | `Σ_{u ∈ U_p} z_pu ≤ 1  ∀p` | a parcel is delivered at most once |
| K2 | `Σ_{u ∈ U_p} z_pu = 1  ∀p ∈ P^E` | express parcels must be delivered (hard) |
| K3 | `z_pu ≤ vis_u` | delivery only at a visit that takes place |
| K4 | `Σ_u y_vu · Σ_p vol_p z_pu ≤ Q_v  ∀v`; linearised: `y_vu ⇒ q_vu ≥ Σ_p vol_p z_pu`, `Σ_u q_vu ≤ Q_v` | van volume (single tour, no reload) |
| K5 | as K4 with `wt_p, g_vu, W_v` | van payload |
| K6 | `vis_u ≤ Σ_p z_pu` | a visit delivers at least one parcel |

### Locker knapsack

| Id | Equation | Meaning |
|---|---|---|
| L1 | `Σ_{k ∈ K_p} w_puk = z_pu`, `w_puk = 0` for `k ∉ K_p` | a delivered parcel takes exactly one compartment that fits it |
| L2 | `vis_(l,n) ⇒ H · Σ_{n' ≤ n} Σ_p w_p(l,n')k ≤ H · free_lk + pick_lk · (T_(l,n) - T0)  ∀l, n, k` | compartments of size `k` filled up to visit `n` ≤ free at dispatch + released by then (integer form, `H` = shift length in minutes) |
| L3 | `z_pu = 0` for `u ∉ U_p` (by domain) | redirection only to listed alternatives |

### Definitions

| Id | Equation |
|---|---|
| D1 | `s_u = σ0 · vis_u + σ1 · Σ_p z_pu` (service time; `s_0 = 0`) |
| D2 | `dur_v = r_v - d_v` (route duration) |
| D3 | `redir = Σ_p Σ_{(l,n) ∈ U_p, l ≠ h(p)} z_p(l,n)` (redirected parcels) |

## 5. Objectives

| Id | Objective |
|---|---|
| O1 | transport cost: `Σ_v F_v used_v + Σ_v Σ_ij ⌊c_v δ_ij / 1000⌋ a_vij` (grosze) |
| O2 | value of undelivered standard parcels: `Σ_{p ∉ P^E} val_p (1 - Σ_u z_pu)` |
| O3 | redirected parcels `redir` |
| O4 | balance: `max_v dur_v - min_{v: used_v} dur_v` |
| O5 | overtime `Σ_v ot_v` |
| O6 | Chebyshev: `min Z`, `Z ≥ 0`, `Z ≤ 100 S`, `Z ≥ (O_i - ideal_i) · ⌊S / (nadir_i - ideal_i)⌋` for `i` with `nadir_i > ideal_i`, `S = 10^6` |

Repeat visits are not penalised directly: they cost time (O4, O5) and need parcels (K6), so they
are used only when compartments run out. Solving (`vrp/solve.py`): each of O1-O5 alone, then the
other objectives with the first one bounded (payoff table, lexicographic secondary) -> ideal and
nadir; then O6, then with `Z` bounded the weighted sum of O1-O5 plus total route time
(augmented Chebyshev, removes idle waiting).

## 6. Solving the full instance

With visit slots there are 1 363 visit nodes, so the monolithic model has `|V| · |N|²` ≈ 65 M
arc variables: CP-SAT is used on small instances (verification, per-cluster subproblems). The full
instance is solved by decomposition: (1) assignment of visits and parcels with a routing-time
estimate per cluster, (2) one `AddCircuit` TSPTW per van, (3) local repair. OR-Tools Routing is
the baseline. The equation-level benchmark does not depend on this: each equation is checked in
isolation on generated instances with 5-10 lockers.

## 7. Expected pitfalls for generated code (to compare with rostering defects)

- depot index and the `loop` literals of `AddCircuit` (unused van, unused visit slot);
- `OnlyEnforceIf` direction in R4, R5, L2; the departure and return arcs;
- size dominance direction in L1 (`k ≥ size_p`, not `≤`);
- L2: cumulative over visits `n' ≤ n` (not per visit), release proportional to time, integer scaling;
- K4 linearisation (product `y_vu · Σ vol_p z_pu`), mixing per-van and per-visit sums;
- units: OSRM seconds/metres vs minutes/km, rounding of `τ`, `vol_p`, `wt_p`;
- O2 over express parcels (they are hard), O4 over unused vans (`min` must skip them).

`tests/test_vrp.py` contains such wrong implementations (11 mutants); the verifier rejects all of them.

## 8. Open questions

- release model: uniform in time (now) vs peaks after work hours;
- whether the release counts only for compartments of the same size (now) or a freed C can be
  reported as free B (no - physical compartments keep their size);
- returns / pickup at lockers - next stage (pickup-and-delivery, frees van volume and compartments);
- volume knapsack vs 3D packing (`fill factor 0.8` in the data) - keep 1D for the benchmark.
