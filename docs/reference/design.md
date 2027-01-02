# The design case: `kind: design`

<!-- Made by scripts/gen_reference.py. Do not edit. -->

Write each quantity with its unit, for example `500 km` or `300 mN`. The column Units shows the usual units. You can use all other units of the same dimension too.

In the column Default, `required` means that you must give the key. If you omit a section, luneor uses the defaults of its keys, or does what its description says.

## Design

A low-thrust transfer with many revolutions, from an initial orbit to a target orbit.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `name` | text |  |  |  | The name of the transfer in the results. The default is the name of the file. |
| `body` | one of `earth`, `moon` |  | `earth` |  | The central body of the transfer. For the Moon, `flight.model` must be a universe document with dynamics about the Moon. luneor takes the constants of the Moon from this file. |
| `start` | [Start](#start) |  | required |  | The initial orbit of the transfer, as mean elements. |
| `target` | [Target](#target) |  | required |  | The orbit at the end of the transfer, as mean elements. The altitude or the semi-major axis, the eccentricity and the inclination can each be a value, `free` or a range. The node and the argument of perigee are free if you do not give them. |
| `spacecraft` | [Spacecraft](#spacecraft) |  | required |  | The mass and the engine. The thrust and the specific impulse are constant. |
| `operations` | [Operations](#operations) |  |  |  | When the engine is on: the part of each revolution with thrust, the place of the coasts, the eclipses and the angle to the Sun. |
| `attitude` | [Attitude](#attitude) |  |  |  | The attitude of the spacecraft during the transfer. The +Z axis of the body has the direction of the thrust, and the solar array rotates about the Y axis. luneor finds the attitude with the most power within the limits for the rate and the acceleration. Without this section, luneor does not calculate the attitude. |
| `objective` | [Objective](#objective) |  |  |  | What the solver minimises: the duration, or the propellant for a given duration. |
| `forces` | [Forces](#forces) |  |  |  | The forces of the averaged dynamics. They always include the gravity of the body as a point mass. |
| `path` | [Path](#path) |  |  |  | Limits for the mean elements during the full transfer. Give `min`, `max` or both for each element. |
| `settings` | [Settings](#settings) |  |  |  | The settings of the mesh and of the solver. |
| `flight` | [Flight](#flight) |  |  |  | The propagation of the thrust law in a model with all its forces. Without this section, luneor does not propagate the thrust law. |

## Start

The initial orbit of the transfer, as mean elements.

Give the keys of only one of these groups:

- `altitude`
- `perigee_altitude` and `apogee_altitude`
- `semi_major_axis` and `eccentricity`

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `altitude` | quantity | km, m |  | > 0 km | The altitude of a circular orbit, above the equatorial radius of the body. |
| `perigee_altitude` | quantity | km, m |  | > 0 km | The altitude of the perigee. |
| `apogee_altitude` | quantity | km, m |  | > 0 km | The altitude of the apogee. It must not be less than the altitude of the perigee. |
| `semi_major_axis` | quantity | km, m |  | > 0 km | The semi-major axis. It must be larger than the radius of the body. |
| `eccentricity` | number |  | `0` | ≥ 0, ≤ 0.95 | The eccentricity. Use it with `semi_major_axis`. |
| `inclination` | quantity | deg, rad | required | ≥ 0 deg, ≤ 179 deg | The inclination. |
| `node` | quantity or `free` | deg, rad | `0 deg` |  | The right ascension of the ascending node. With `free`, luneor selects it. |
| `argument_of_perigee` | quantity | deg, rad | `0 deg` |  | The argument of perigee. |
| `epoch` | epoch (TDB) |  |  |  | The epoch of the start. It sets the positions of the Sun, the Moon and the Earth. The default is `flight.epoch`, or 2027-01-01T00:00:00 TDB if the case has no flight. |

## Target

The orbit at the end of the transfer, as mean elements. The altitude or the semi-major axis, the eccentricity and the inclination can each be a value, `free` or a range. The node and the argument of perigee are free if you do not give them.

Give the keys of only one of these groups:

- `altitude` and `eccentricity`
- `perigee_altitude` and `apogee_altitude`
- `semi_major_axis` and `eccentricity`

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `altitude` | quantity, `free` or a range of `min` and `max` | km, m |  | > 0 km | The altitude of a circular orbit, above the equatorial radius of the body. If you also give `eccentricity`, it must be `free` or a range. Then `altitude` is the semi-major axis minus the radius. |
| `perigee_altitude` | quantity | km, m |  | > 0 km | The altitude of the perigee. |
| `apogee_altitude` | quantity | km, m |  | > 0 km | The altitude of the apogee. It must not be less than the altitude of the perigee. |
| `semi_major_axis` | quantity, `free` or a range of `min` and `max` | km, m |  | > 0 km | The semi-major axis. It must be larger than the radius of the body. |
| `eccentricity` | number, `free` or a range of `min` and `max` |  | `0` | ≥ 0, ≤ 0.95 | The eccentricity. |
| `inclination` | quantity, `free` or a range of `min` and `max` | deg, rad | required | ≥ 0 deg, ≤ 179 deg | The inclination. |
| `node` | quantity or `free` | deg, rad |  |  | The right ascension of the ascending node of the target at the start of the transfer. Without this key, it is free. |
| `drift` | one of `j2`, `none` |  | `j2` |  | The motion of a given node during the transfer. `j2`: the node moves at the J2 rate of the target orbit. `none`: the node does not move. |
| `argument_of_perigee` | quantity | deg, rad |  |  | The argument of perigee at the end of the transfer. Without this key, it is free. |
| `tolerances` | [Tolerances](#tolerances) |  |  |  | The maximum difference between the end of the transfer and the target. |

## Tolerances

The maximum difference between the end of the transfer and the target.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `semi_major_axis` | quantity | m, km | `1 m` | > 0 m | The tolerance of the semi-major axis. |
| `eccentricity` | number |  | `1e-06` | > 0 | The tolerance of the eccentricity. |
| `inclination` | quantity | deg, rad | `5.729577951308232e-05 deg` | > 0 deg | The tolerance of the inclination. The default is 1e-6 rad. |

## Spacecraft

The mass and the engine. The thrust and the specific impulse are constant.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `mass` | quantity | kg, g | required | > 0 kg | The mass at the start of the transfer. |
| `thrust` | quantity | mN, N | required | > 0 mN | The thrust of the engine. |
| `specific_impulse` | quantity | s | required | > 0 s | The specific impulse of the engine. |

## Operations

When the engine is on: the part of each revolution with thrust, the place of the coasts, the eclipses and the angle to the Sun.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `thrust_fraction` | percentage |  | `100 %` | > 0 %, ≤ 100 % | The part of the time of each revolution with the engine on. If `eclipses` is `coast`, it is the part of the time in the light. |
| `coasts` | one of `nodes`, `effectivity` |  | `nodes` |  | The place of the coasts in each revolution. `nodes`: halfway between the nodes of the orbit, so each thrust arc has its centre at a node. `effectivity`: where the thrust has the smallest effect. |
| `thrust_fraction_min` | percentage |  | `5 %` | ≥ 0 %, ≤ 100 % | The minimum of a free thrust fraction. It must be more than 0 %. The fraction is free with `objective.minimise: propellant`. |
| `thrust_fraction_max` | percentage |  | `95 %` | ≥ 0 %, ≤ 100 % | The maximum of a free thrust fraction. It must be less than 100 %, and not less than `thrust_fraction_min`. |
| `eclipses` | one of `thrust`, `coast` |  | `coast` |  | The engine in the shadow of the body. `coast`: it is off. `thrust`: it stays on. |
| `sun_exclusion` | quantity | deg, rad | `0 deg` | ≥ 0 deg, ≤ 60 deg | The minimum angle between the thrust and the line to the Sun when the engine is on. It applies to a thrust towards the Sun and away from the Sun. With 0, there is no limit. |

## Attitude

The attitude of the spacecraft during the transfer. The +Z axis of the body has the direction of the thrust, and the solar array rotates about the Y axis. luneor finds the attitude with the most power within the limits for the rate and the acceleration. Without this section, luneor does not calculate the attitude.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `option` | one of `profile`, `joint` |  | `profile` |  | `profile`: calculate the attitude after the design. `joint`: solve the transfer and the attitude together. |
| `rate_limit` | quantity | deg/s, rad/s | `0.5 deg/s` | > 0 rad/s | The maximum angular rate about each body axis. |
| `acceleration_limit` | quantity | deg/s^2, rad/s^2 | `0.01 deg/s^2` | > 0 rad/s^2 | The maximum angular acceleration about each body axis. |
| `intervals` | integer |  | `128` | ≥ 4 | The number of mesh intervals for the attitude in one revolution. |
| `points` | integer |  | `121` | ≥ 2 | The maximum number of points along the transfer for which the results contain the attitude during one revolution. |
| `power_weight` | number |  | `1` | ≥ 0 | The weight of the lost power in the objective. Only `joint` uses it. |

## Objective

What the solver minimises: the duration, or the propellant for a given duration.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `minimise` | one of `time`, `propellant` |  | `time` |  | `time`: find the fastest transfer. `propellant`: find the transfer with the least propellant for the given `duration`. Then the thrust fraction is a free value. |
| `duration` | quantity | d, h |  | > 0 d | The duration of the transfer. `minimise: propellant` needs it, and `minimise: time` does not accept it. |
| `fraction` | one of `one`, `nodes` |  | `nodes` |  | The form of the free thrust fraction. `one`: one value for the full transfer. `nodes`: one value for each costate node, so the fraction can change during the transfer. |

## Forces

The forces of the averaged dynamics. They always include the gravity of the body as a point mass.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `j2` | true or false |  | `true` |  | The secular effect of J2 of the body: the orbit plane and the perigee turn. |
| `j3` | true or false |  | `false` |  | The effect of J3 of the body. It changes the eccentricity, for example of a frozen orbit. |
| `sun` | true or false |  | `false` |  | The gravity of the Sun, averaged over each revolution. |
| `moon` | true or false |  | `false` |  | The gravity of the Moon, averaged over each revolution. Use it only for a transfer about the Earth. |
| `earth` | true or false |  | `false` |  | The gravity of the Earth, averaged over each revolution. Use it only for a transfer about the Moon. |
| `drag` | [Drag](#drag) |  |  |  | Drag, averaged over each revolution. The density decreases exponentially with the height, and the atmosphere rotates with the Earth. Use it only for a transfer about the Earth. Without this section, the design has no drag. |

## Drag

Drag, averaged over each revolution. The density decreases exponentially with the height, and the atmosphere rotates with the Earth. Use it only for a transfer about the Earth. Without this section, the design has no drag.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `cd` | number |  | required | > 0 | The drag coefficient. |
| `area` | quantity | m^2 | required | > 0 m^2 | The area for the drag. |
| `reference_height` | quantity | km, m | `500 km` |  | The height at which the atmosphere has `reference_density`. |
| `reference_density` | quantity | kg/m^3 | `6.967e-13 kg/m^3` | > 0 kg/m^3 | The density at the reference height. |
| `scale_height` | quantity | km, m | `63.822 km` | > 0 km | The height difference over which the density decreases by the factor e. |

## Path

Limits for the mean elements during the full transfer. Give `min`, `max` or both for each element.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `perigee_altitude` | a range: `min`, `max`, or both (quantity) | km, m |  | ≥ 0 km | The altitude of the perigee. |
| `apogee_altitude` | a range: `min`, `max`, or both (quantity) | km, m |  | ≥ 0 km | The altitude of the apogee. |
| `semi_major_axis` | a range: `min`, `max`, or both (quantity) | km, m |  | > 0 km | The semi-major axis. |
| `eccentricity` | a range: `min`, `max`, or both (number) |  |  | ≥ 0, ≤ 0.999999 | The eccentricity. |
| `inclination` | a range: `min`, `max`, or both (quantity) | deg, rad |  | ≥ 0 deg, ≤ 179 deg | The inclination. |

## Settings

The settings of the mesh and of the solver.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `nodes` | integer |  | `10` | ≥ 2 | The number of costate nodes. The costates of the thrust law are linear in time between them. |
| `intervals` | integer |  | `0` | ≥ 0 | The number of mesh intervals. It must be a multiple of `nodes` minus 1. With 0, luneor selects it. |
| `refine` | true or false |  | `true` |  | Refine the mesh until its error is less than `mesh_tolerances`. luneor doubles the number of intervals a maximum of three times. |
| `samples` | integer |  | `0` | ≥ 0 | The number of points for the average over one revolution, 8 or more. With 0, luneor selects 64, or 256 if there are coasts, eclipses or a Sun exclusion. |
| `switch_width` | number |  | `0.05` | > 0 | The width of the smooth change between thrust and coast, as a part of the standard deviation of the value that selects the coasts. |
| `max_iterations` | integer |  | `200` | ≥ 1 | The maximum number of iterations of each solve. |
| `time_limit` | quantity | min, s, h |  | > 0 s | The maximum duration of each solve. At the limit, the solver returns the best point that reaches the target, if it found one. |
| `place_rounds` | integer |  | `12` | ≥ 0 | The maximum number of times that luneor adds places for the Sun exclusion and solves again. With 0, the limit applies at the costate nodes only. |
| `threads` | integer |  | `0` | ≥ 0 | The number of CPU threads. With 0, luneor uses all of them. |
| `device` | one of `cpu`, `gpu` |  | `cpu` |  | Where luneor calculates the derivatives at the mesh points: on the CPU, or on an NVIDIA GPU with a driver for CUDA 13. |
| `mesh_tolerances` | [MeshTolerances](#meshtolerances) |  |  |  | The accuracy of the mesh. luneor propagates the thrust law in the averaged dynamics, and compares the end with the last point of the mesh. If a difference is larger than its tolerance, luneor refines the mesh. |

## MeshTolerances

The accuracy of the mesh. luneor propagates the thrust law in the averaged dynamics, and compares the end with the last point of the mesh. If a difference is larger than its tolerance, luneor refines the mesh.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `semi_major_axis` | quantity | m, km | `100 m` | > 0 m | The tolerance of the semi-major axis. |
| `eccentricity` | number |  | `1e-05` | > 0 | The tolerance of the eccentricity. |
| `inclination` | quantity | deg, rad | `0.001 deg` | > 0 deg | The tolerance of the inclination. |

## Flight

The propagation of the thrust law in a model with all its forces. Without this section, luneor does not propagate the thrust law.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `model` | text |  | `j2` |  | The model for the propagation. `j2` is built in: a point mass and J2. You can also give the path of a model file or of a universe document of lunorbit, relative to the case file. |
| `epoch` | epoch (TDB) |  |  |  | The epoch of the start. The default is `start.epoch`, or 2027-01-01T00:00:00 TDB. If you give both epochs, they must be the same. |
| `true_longitude` | quantity | deg, rad | `0 deg` |  | The position on the initial orbit at which the thrust starts: the node plus the argument of perigee plus the true anomaly. |
| `dynamics` | text |  |  |  | The name of the dynamics, if `model` is a universe document. The default is the first dynamics about the body of the transfer. |
| `axes` | text |  |  |  | The name of the axes for the elements of the transfer, if `model` is a universe document. luneor uses their directions at the start. The default is the equator of the body. For a transfer about the Moon, you cannot change it. |
| `resolve` | [Resolve](#resolve) |  |  |  | With this section, luneor solves the transfer again in the model of the flight. It uses multiple shooting, and the design is the first guess. It finds only the fastest transfer, and the thrust arcs have their centres at the nodes of the orbit. |

## Resolve

With this section, luneor solves the transfer again in the model of the flight. It uses multiple shooting, and the design is the first guess. It finds only the fastest transfer, and the thrust arcs have their centres at the nodes of the orbit.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `segment` | quantity | d, h | `1 d` | > 0 d | The duration of each segment of the multiple shooting. |
| `stages` | integer |  | `8` | ≥ 1 | The number of steps in which the target moves from the end of the first guess to the true target. |
| `max_iterations` | integer |  | `200` | ≥ 1 | The maximum number of iterations. |
| `time_limit` | quantity | min, s, h |  | > 0 s | The maximum duration of the solve. At the limit, the solver returns the best point that reaches the target, if it found one. |
| `tolerance` | number |  | `1e-11` | > 0 | The relative and the absolute tolerance of the integrator. |
