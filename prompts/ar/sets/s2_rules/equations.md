# Set s2_rules - the exact rules, without the CP-SAT encoding

Who is concerned, what is counted and the numbers of the rules are given. The encoding of the
constraints and the details of the formulas are not.

## D1
For every event (departures and arrivals), the delay is the actual time minus the scheduled time.

## D2
For every flight, the arrival time minus the departure time equals the scheduled duration of the flight.

## R1
The delay of every departure is at most the maximal delay of its flight (`inst.max_delay`).

## R2
For every slot (departure event), exactly one of its swap literals is set: either the flight keeps its slot, or exactly one partner flight takes it.

## R3
If two flights swap their aircraft, their actual departure times differ by at most `inst.delta` minutes.

## R4
For every aircraft and two consecutive flight slots of its rotation, the flight flown in the second slot departs at least `inst.tat` of that aircraft after the flight flown in the first slot arrived.

## R5
For every aircraft and two consecutive slots of its rotation, the flight flown in the second slot departs from the airport where the flight flown in the first slot arrives. The first flight of an aircraft leaves from its initial airport.

## R6
For every closure, no departure or arrival of a flight takes place at the closed airport during the closure `[start, end)`.

## O1
Minimise the weighted delays of all events plus a cost for every swap. Delays of the main aircraft (`inst.main`) are weighted by `inst.delay_weight`, those of other aircraft 100 times more. A swap involving the main aircraft costs more the further its flights are scheduled from the alerted departure; any other swap costs a fixed amount.

## O2
Minimise the sum of the departure delays of all flights.
