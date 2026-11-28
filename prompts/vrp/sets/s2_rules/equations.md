# Set s2_rules - the exact rules, without the CP-SAT encoding

Who is concerned, what is counted and the numbers of the rules are given. The variable domains,
the encoding of the constraints and the formulas of the objectives are not.

## D1
The service time of a visit is `inst.sigma0` if the visit takes place, plus `inst.sigma1` for every
parcel delivered at it.

## D2
The route duration of a van is its return time minus its departure time; it is defined for every
van.

## D3
The number of redirected parcels counts the parcels delivered at a visit of a locker that is not
their home locker.

## R1
Every visit is made by at most one van.

## R2
For every van, the nodes it is involved in - the depot if the van is used, and every visit it makes -
form exactly one cycle of the arcs the van drives. The van drives no arc touching another node.
An unused van without visits drives no arc.

## R3
A van that makes a visit is used, and a used van makes at least one visit.

## R4
When a van drives from the depot to a visit, the visit starts no earlier than the departure plus
the travel time. When it drives from visit `i` to visit `j`, `j` starts no earlier than the start
of `i` plus its service time plus the travel time. When it drives from a visit back to the depot,
it returns no earlier than the start of the visit plus its service time plus the travel time.

## R5
A visit that takes place starts no earlier than its locker opens and ends (start plus service
time) no later than the locker closes.

## R6
Every van departs no earlier than the start of its shift. It returns by the end of its shift plus
its overtime, and the overtime of a van is at most `inst.ot_max`.

## R7
Visit slot `n + 1` of a locker is used only if slot `n` is used, and it starts no earlier than the
end of slot `n` (start plus service time).

## R8
Among the vans of the same type, taken in the order of `inst.vans`, a van is used whenever the next
van of that type is used.

## K1
Every parcel is delivered at most once.

## K2
Every express parcel is delivered exactly once.

## K3
A parcel can only be delivered at a visit that takes place.

## K4
The total volume of the parcels delivered at the visits a van makes does not exceed the volume
capacity of the van.

## K5
The total weight of the parcels delivered at the visits a van makes does not exceed the payload of
the van.

## K6
A visit that takes place delivers at least one parcel.

## L1
A parcel delivered at a visit takes exactly one compartment of a size that fits it (its own size or
larger); it takes no compartment where it is not delivered.

## L2
At every visit slot `n` of locker `l` that takes place and for every size `k`: the number of
compartments of size `k` filled at slots `1 .. n` of the locker is at most the number of free ones
at `inst.T0` plus those emptied by the start of slot `n`, i.e. `inst.pick[(l, k)]` times the time
elapsed since `inst.T0` divided by `inst.H`. Do not round: compare after multiplying by `inst.H`.

## L3
A parcel may only be delivered at a visit of its home locker or of one of its alternative lockers.

## O1
Transport cost: the fixed cost of every used van plus, for every arc a van drives, the cost per km
of the van times the distance in km, rounded down to whole grosze for each arc.

## O2
The total value of the standard (not express) parcels that are not delivered.

## O3
The number of redirected parcels.

## O4
The difference between the longest and the shortest route duration among the used vans; 0 if no
van is used.

## O5
The total overtime of the vans.

## O6
Chebyshev compromise of O1 to O5: the largest normalised excess of an objective over its ideal
value, where the excess of objective `i` is multiplied by `scale` integer-divided by
`nadir_i - ideal_i`. Objectives with `nadir_i <= ideal_i` are ignored, the compromise is never below
0 and never above 100 times the scale.
