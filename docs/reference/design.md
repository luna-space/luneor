# The design case: `kind: design`

<!-- Made by scripts/gen_reference.py; do not edit. -->

A quantity is written with its unit (`500 km`, `300 mN`), in any unit of its dimension; the units column lists the usual ones.

## Design

A design case: a many-revolution low-thrust transfer from a start orbit to a target.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `name` | text |  |  |  | Its name; none: the file's. |
| `body` | one of `earth`, `moon` |  | `earth` |  | The body the transfer is about. About the Moon its gm, radius, J2 and J3 are the flight universe's (`flight.model`, a universe with dynamics about the Moon and its field), the transfer's frame the Moon's equator at the start. |
| `start` | [Start](#start) |  | required |  | The orbit the transfer starts from, in mean elements. |
| `target` | [Target](#target) |  | required |  | The orbit to reach. Its size, eccentricity and inclination each a value, free, or a range of min and max; the node and the argument of perigee left out where free. |
| `spacecraft` | [Spacecraft](#spacecraft) |  | required |  | Constant thrust and specific impulse. |
| `operations` | [Operations](#operations) |  |  |  | How much of each revolution the thruster is on, where the coasts go, and whether it thrusts in the Earth's shadow. |
| `attitude` | [Attitude](#attitude) |  |  |  | The body turned so that its +Z, the thrust, follows the law, and its solar array (about the body's Y) is as close to the Sun as the rate and acceleration limits let it. |
| `objective` | [Objective](#objective) |  |  |  | The fastest transfer, or the least propellant for a given duration (the fraction then free). |
| `forces` | [Forces](#forces) |  |  |  | The averaged dynamics: the central body, its J2, and J3, the Sun and the Moon (about the Moon the Sun and the Earth) averaged over each revolution. |
| `path` | [Path](#path) |  |  |  | Bounds held along the whole transfer on the mean elements, at every point of the mesh and, by refining it, between them. |
| `settings` | [Settings](#settings) |  |  |  | The collocation: the law's nodes, the mesh, the averaging's points. |
| `flight` | [Flight](#flight) |  |  |  | The designed law flown in a model's full dynamics, from the osculating start. |

## Start

The orbit the transfer starts from, in mean elements.

One of: `altitude`, or `perigee_altitude` and `apogee_altitude`, or `semi_major_axis` and `eccentricity`.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `altitude` | quantity | km, m |  | > 0 km | A circle's altitude. |
| `perigee_altitude` | quantity | km, m |  | > 0 km | The perigee's altitude. |
| `apogee_altitude` | quantity | km, m |  | > 0 km | The apogee's altitude, at least the perigee's. |
| `semi_major_axis` | quantity | km, m |  | > 0 km | The semi-major axis, above the body's radius. |
| `eccentricity` | number |  | `0` | ≥ 0, ≤ 0.95 | The eccentricity, with the semi-major axis. |
| `inclination` | quantity | deg, rad | required | ≥ 0 deg, ≤ 179 deg | The inclination. |
| `node` | quantity or `free` | deg, rad | `0 deg` |  | The node (RAAN); free: the design chooses it. |
| `argument_of_perigee` | quantity | deg, rad | `0 deg` |  | The argument of perigee. |
| `epoch` | epoch (TDB) |  |  |  | The transfer's start (TDB): where the Sun and the Moon are; the flight starts there. |

## Target

The orbit to reach. Its size, eccentricity and inclination each a value, free, or a range of min and max; the node and the argument of perigee left out where free.

One of: `altitude` and `eccentricity`, or `perigee_altitude` and `apogee_altitude`, or `semi_major_axis` and `eccentricity`.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `altitude` | quantity, `free` or a range of `min` and `max` | km, m |  | > 0 km | A circle's altitude (an eccentricity with it free or a range). |
| `perigee_altitude` | quantity | km, m |  | > 0 km | The perigee's altitude. |
| `apogee_altitude` | quantity | km, m |  | > 0 km | The apogee's altitude, at least the perigee's. |
| `semi_major_axis` | quantity, `free` or a range of `min` and `max` | km, m |  | > 0 km | The semi-major axis, above the body's radius. |
| `eccentricity` | number, `free` or a range of `min` and `max` |  | `0` | ≥ 0, ≤ 0.95 | The eccentricity. |
| `inclination` | quantity, `free` or a range of `min` and `max` | deg, rad | required | ≥ 0 deg, ≤ 179 deg | The inclination. |
| `node` | quantity or `free` | deg, rad |  |  | The target plane's node at the start; left out or free: free. |
| `drift` | one of `j2`, `none` |  | `j2` |  | How a given node moves: at the target's own J2 rate, or not. |
| `argument_of_perigee` | quantity | deg, rad |  |  | The argument of perigee; left out: free. |
| `tolerances` | [Tolerances](#tolerances) |  |  |  | How close the end must be to the target. |

## Tolerances

How close the end must be to the target.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `semi_major_axis` | quantity | m, km | `1 m` | > 0 m | The semi-major axis's. |
| `eccentricity` | number |  | `1e-06` | > 0 | The eccentricity's. |
| `inclination` | quantity | deg, rad | `5.729577951308232e-05 deg` | > 0 deg | The inclination's. |

## Spacecraft

Constant thrust and specific impulse.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `mass` | quantity | kg, g | required | > 0 kg | The mass at the start. |
| `thrust` | quantity | mN, N | required | > 0 mN | The thrust. |
| `specific_impulse` | quantity | s | required | > 0 s | The specific impulse. |

## Operations

How much of each revolution the thruster is on, where the coasts go, and whether it thrusts in the Earth's shadow.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `thrust_fraction` | percentage |  | `100 %` | > 0 %, ≤ 100 % | The thrust's share of each revolution. |
| `coasts` | one of `nodes`, `effectivity` |  | `nodes` |  | Where the coasts go. |
| `thrust_fraction_min` | percentage |  | `5 %` | ≥ 0 %, ≤ 100 % | The fraction's least, where it is free. |
| `thrust_fraction_max` | percentage |  | `95 %` | ≥ 0 %, ≤ 100 % | The fraction's most, where it is free. |
| `eclipses` | one of `thrust`, `coast` |  | `coast` |  | In the Earth's shadow: coast (the engine off) or thrust. |
| `sun_exclusion` | quantity | deg, rad | `0 deg` | ≥ 0 deg, ≤ 60 deg | The thrust's line held at least this angle off the Sun's, either way, with the engine on (0: none). |

## Attitude

The body turned so that its +Z, the thrust, follows the law, and its solar array (about the body's Y) is as close to the Sun as the rate and acceleration limits let it.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `option` | one of `profile`, `joint` |  | `profile` |  | profile: after the transfer; joint: with it. |
| `rate_limit` | quantity | deg/s, rad/s | `0.5 deg/s` | > 0 rad/s | Each body axis's rate limit. |
| `acceleration_limit` | quantity | deg/s^2, rad/s^2 | `0.01 deg/s^2` | > 0 rad/s^2 | Each body axis's acceleration limit. |
| `intervals` | integer |  | `128` | ≥ 4 | The attitude's mesh over each revolution. |
| `points` | integer |  | `121` | ≥ 2 | The design points whose revolutions the run keeps, evenly spread. |
| `power_weight` | number |  | `1` | ≥ 0 | Joint only: the power lost's weight in the objective. |

## Objective

The fastest transfer, or the least propellant for a given duration (the fraction then free).

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `minimise` | one of `time`, `propellant` |  | `time` |  | What is minimised. |
| `duration` | quantity | d, h |  | > 0 d | The duration, with the least propellant only. |
| `fraction` | one of `one`, `nodes` |  | `nodes` |  | The free fraction: one for the transfer, or one per node. |

## Forces

The averaged dynamics: the central body, its J2, and J3, the Sun and the Moon (about the Moon the Sun and the Earth) averaged over each revolution.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `j2` | true or false |  | `true` |  | The body's J2. |
| `j3` | true or false |  | `false` |  | The body's J3: the frozen eccentricity's forcing. |
| `sun` | true or false |  | `false` |  | The Sun, at the start's epoch on. |
| `moon` | true or false |  | `false` |  | The Moon, at the start's epoch on (about the Earth). |
| `earth` | true or false |  | `false` |  | The Earth, at the start's epoch on (about the Moon). |
| `drag` | [Drag](#drag) |  |  |  | Drag averaged over each revolution: an exponential atmosphere rotating with the Earth. |

## Drag

Drag averaged over each revolution: an exponential atmosphere rotating with the Earth.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `cd` | number |  | required | > 0 | The drag coefficient. |
| `area` | quantity | m^2 | required | > 0 m^2 | The area. |
| `reference_height` | quantity | km, m | `500 km` |  | The atmosphere's reference height. |
| `reference_density` | quantity | kg/m^3 | `6.967e-13 kg/m^3` | > 0 kg/m^3 | The density at the reference height. |
| `scale_height` | quantity | km, m | `63.822 km` | > 0 km | The scale height. |

## Path

Bounds held along the whole transfer on the mean elements, at every point of the mesh and, by refining it, between them.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `perigee_altitude` | a range: `min`, `max`, or both (quantity) | km, m |  | ≥ 0 km | The perigee's altitude. |
| `apogee_altitude` | a range: `min`, `max`, or both (quantity) | km, m |  | ≥ 0 km | The apogee's altitude. |
| `semi_major_axis` | a range: `min`, `max`, or both (quantity) | km, m |  | > 0 km | The semi-major axis. |
| `eccentricity` | a range: `min`, `max`, or both (number) |  |  | ≥ 0, ≤ 0.999999 | The eccentricity. |
| `inclination` | a range: `min`, `max`, or both (quantity) | deg, rad |  | ≥ 0 deg, ≤ 179 deg | The inclination. |

## Settings

The collocation: the law's nodes, the mesh, the averaging's points.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `nodes` | integer |  | `10` | ≥ 2 | The law's nodes. |
| `intervals` | integer |  | `0` | ≥ 0 | The mesh's intervals, a multiple of nodes - 1 (0: chosen). |
| `refine` | true or false |  | `true` |  | The mesh refined until the law flown agrees. |
| `samples` | integer |  | `0` | ≥ 0 | The averaging's points a revolution, at least 8 (0: chosen). |
| `switch_width` | number |  | `0.05` | > 0 | The thrust switch's width. |
| `max_iterations` | integer |  | `200` | ≥ 1 | Each solve's iterations, at most. |
| `time_limit` | quantity | min, s, h |  | > 0 s | Each solve's time limit; it then answers with the best point met that meets the target. |
| `place_rounds` | integer |  | `12` | ≥ 0 | Rounds of places added where the thrust crosses into the Sun exclusion between them. |
| `threads` | integer |  | `0` | ≥ 0 | The threads (0: all). |
| `device` | one of `cpu`, `gpu` |  | `cpu` |  | Where the points' partials and curvature are computed. |
| `mesh_tolerances` | [MeshTolerances](#meshtolerances) |  |  |  | The mesh is refined until the law flown by an integrator arrives this close to where the collocation says. |

## MeshTolerances

The mesh is refined until the law flown by an integrator arrives this close to where the collocation says.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `semi_major_axis` | quantity | m, km | `100 m` | > 0 m | The semi-major axis's. |
| `eccentricity` | number |  | `1e-05` | > 0 | The eccentricity's. |
| `inclination` | quantity | deg, rad | `0.001 deg` | > 0 deg | The inclination's. |

## Flight

The designed law flown in a model's full dynamics, from the osculating start.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `model` | text |  | `j2` |  | j2 (built in), or a model file relative to the case file. |
| `epoch` | epoch (TDB) |  |  |  | Where the flight starts (TDB); none: the start's, or 2027-01-01T00:00:00 TDB. |
| `true_longitude` | quantity | deg, rad | `0 deg` |  | Where the thrust starts. |
| `dynamics` | text |  |  |  | Where the model file is a universe (lunorbit's `kind: universe`): the one of its dynamics that is the model; none: its first about the body. |
| `axes` | text |  |  |  | Where the model file is a universe: its axes that are the transfer's frame, taken at the start; none: its equator of the body. |
| `resolve` | [Resolve](#resolve) |  |  |  | The design as the first guess of a multiple shooting in the flight's model: the fastest, the arcs at the nodes, the engine on through eclipses. |

## Resolve

The design as the first guess of a multiple shooting in the flight's model: the fastest, the arcs at the nodes, the engine on through eclipses.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `segment` | quantity | d, h | `1 d` | > 0 d | Each shooting segment's length. |
| `stages` | integer |  | `8` | ≥ 1 | The target approached in steps from where the design arrives. |
| `max_iterations` | integer |  | `200` | ≥ 1 | The iterations, at most. |
| `time_limit` | quantity | min, s, h |  | > 0 s | The time limit. |
| `tolerance` | number |  | `1e-11` | > 0 | The integrator's tolerance. |
