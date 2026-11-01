# Set s1_intent - the intent in the words of a dispatcher

One or two sentences per equation: what the rule is for, without the exact sets, numbers of the
encoding, variable domains or formulas. The model has to infer the details.

## D1
Each stop at a locker takes time: a fixed time for stopping plus some time per parcel put in.

## D2
We want to know how long each van is out of the depot.

## D3
Count how many parcels end up in a locker other than the one the customer chose.

## R1
Two vans never do the same stop.

## R2
Every van drives one closed round trip from the depot through the stops it makes.

## R3
A van counts as used exactly when it has stops.

## R4
Driving and unloading take time, so the stop times along a van's route must be consistent.

## R5
A locker can only be served while it is open.

## R6
Vans leave after the start of the driver's shift and return by its end, with limited overtime.

## R7
A second visit to a locker comes after the first one.

## R8
Identical vans are interchangeable; use them in a fixed order.

## K1
A parcel is delivered only once.

## K2
Express parcels must all be delivered today.

## K3
Parcels can only be dropped at stops that actually happen.

## K4
A van cannot carry more volume than fits in it.

## K5
A van cannot carry more weight than its payload.

## K6
There is no point in stopping at a locker without delivering anything.

## L1
Every delivered parcel goes into one compartment that is big enough for it.

## L2
A locker can only take as many parcels as it has free compartments, and compartments free up
during the day as customers collect their parcels.

## L3
A parcel may only go to the customer's locker or to one of its alternative lockers.

## O1
Keep the cost of the vans and of the kilometres driven low.

## O2
Leave as little value undelivered as possible.

## O3
Redirect as few parcels as possible.

## O4
Routes of the drivers should be about equally long.

## O5
Keep overtime low.

## O6
Find a balanced compromise between all the objectives.
