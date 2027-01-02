# Design a transfer

luneor designs low-thrust transfers: an electric engine changes the orbit during many revolutions. You give the start
orbit, the target orbit and the spacecraft. luneor calculates the fastest transfer, or the transfer with the least
propellant for a given duration.

The command `luneor design` has up to four steps:

1. It designs the transfer with averaged dynamics. This usually takes some seconds.
2. If the case has an `attitude` section, it calculates the attitude of the spacecraft.
3. If the case has a `flight` section, it propagates the thrust law in the full dynamics of a model.
4. If the section `flight` contains `resolve`, it solves the transfer again in these full dynamics.

| Task | Section |
|---|---|
| Design the example and read its results | [Design the first transfer](#design-the-first-transfer) |
| Write your own case | [The case file](#the-case-file) |
| Describe the start orbit and the target orbit | [The orbits](#the-orbits) |
| Find the transfer with the least propellant | [The objective](#the-objective) |
| Switch the engine off during a part of each revolution | [Coasts and eclipses](#coasts-and-eclipses) |
| Keep the thrust away from the Sun line | [The Sun exclusion](#the-sun-exclusion) |
| Select the forces of the design | [The forces](#the-forces) |
| Limit the altitude or the inclination during the transfer | [Path constraints](#path-constraints) |
| Calculate the attitude and the power | [The attitude](#the-attitude) |
| Examine the design in the full dynamics | [Propagate the thrust law](#propagate-the-thrust-law) |
| Reach the target in the full dynamics | [Solve the transfer again in the full dynamics](#solve-the-transfer-again-in-the-full-dynamics) |
| Design a transfer about the Moon | [Transfers about the Moon](#transfers-about-the-moon) |
| Use luneor from a Python program | [Use luneor from Python](#use-luneor-from-python) |
| Find why the solver does not converge | [If the solver does not converge](#if-the-solver-does-not-converge) |

## Design the first transfer

The example `cases/gto-geo.yaml` is a satellite with an electric engine. It starts in a geostationary transfer orbit
(GTO) of 250 km × 35786 km with an inclination of 6 degrees. It goes to the geostationary orbit (GEO). The satellite
has a mass of 1000 kg, a thrust of 300 mN and a specific impulse of 1600 s.

```bash
luneor design cases/gto-geo.yaml
```

```
Solve: 45 intervals
 iter        objective  infeasible  stationary      step     alpha  regularised  H  evals     time
    0   6.55738178e+06    6.61e+06    1.30e+00  1.12e+00  1.0000 h     1.32e-02  *      2    0.12 s
    1   6.58194595e+06    2.23e+08    8.15e+01  3.31e-01  1.0000 h     1.00e+00  *      3    0.17 s
  ...
   10   7.00065016e+06    1.16e+02    2.76e-06  1.75e-06  1.0000 h     0.00e+00        15    0.63 s
   11   7.00065023e+06    9.65e-04    2.19e-11  0.00e+00  0.0000       0.00e+00        15    0.63 s

GTO to GEO: 81.026 days, Δv 2173.018 m/s, propellant 129.329 kg, 115.3 revolutions.
Start orbit: a 24396.1 km, e 0.7283, i 6.000 deg.
End orbit: a 42164.1 km, e 0.0000, i 0.000 deg.
The engine is off in eclipses.
The solver converged in 11 iterations on 45 intervals.

Propagation in point mass and J2 with the Earth's shadow (built in): 114 revolutions.
The last revolution minus the design: a +2438.2 m, e +4.83e-04, i +7.81e-03 deg.
The end orbit minus the target: a +104967.5 m, e +1.57e-03, i +8.59e-03 deg.
The engine is off in the shadow. It is on for 96.6% of the time.
results: results/gto-geo/ (report.html, transfer.json, history.csv, law.csv, iterations.csv, thrust.csv, flight.csv)
```

The output has these parts:

- **The log of the solver**, with one line for each iteration. [The log of the solver](#the-log-of-the-solver)
  explains the columns. The option `-q` removes the log.
- **The summary of the design**: the duration, the Δv, the propellant and the change of the orbit. Before you use
  these numbers, make sure that the summary says "The solver converged" and not "did NOT converge".
- **The summary of the propagation**: the differences between the full dynamics and the design. [Propagate the thrust
  law](#propagate-the-thrust-law) explains them.
- **The folder with the results.**

Then open `results/gto-geo/report.html` in a browser. The report shows the numbers, the case, the orbit and the mass
during the transfer, the thrust law and the propagation. You can read it without a network. [The files of the
results](#the-files-of-the-results) describes the other files.

The exit status is 0 if the design converged and reaches the target. It is 3 if the design does not. With
`flight.resolve`, the status is also 3 if the second solve does not reach the target. It is 2 if the case has an error
or if a calculation failed.

### Terms

| Term | Meaning |
|---|---|
| Mean elements | The averages of the osculating elements over the revolution before and the revolution after an epoch |
| Averaged dynamics | The rates of the mean elements, averaged over each revolution |
| Thrust law | The direction of the thrust at each point of each revolution. Five numbers, the costates, set it. |
| Costate node | One of the epochs at which the thrust law gives the costates. The costates are linear in time between the nodes. |
| Thrust fraction | The part of the time of each revolution with the engine on |
| Thrust arc, coast | The parts of a revolution with the engine on and with the engine off |
| Sun line | The line from the spacecraft to the Sun |
| Design | The result of the first step: the thrust law, the duration and the mean elements during the transfer |

"Node" alone is the ascending node of an orbit.

## The case file

A case file is a YAML file in block style:

```yaml
kind: design
name: GTO to GEO
start:
  perigee_altitude: 250 km
  apogee_altitude: 35786 km
  inclination: 6 deg
  argument_of_perigee: 178 deg
target:
  semi_major_axis: 42164.137 km
  inclination: 0 deg
spacecraft:
  mass: 1000 kg
  thrust: 300 mN
  specific_impulse: 1600 s
forces:
  j2: true
flight:
  model: j2
  epoch: 2027-01-01T00:00:00 TDB
  true_longitude: 0 deg
```

Write the unit with each value that has one. A value without its unit is an error. You can use all units of the same
type, for example `0.3 N` for `300 mN`:

| Type | Units |
|---|---|
| Length | `m`, `cm`, `mm`, `km`, `au` |
| Duration | `s`, `min`, `h`, `d` |
| Mass | `kg`, `g` |
| Force | `N`, `mN`, `kN` |
| Angle | `rad`, `deg` |

Three sections are necessary: `start`, `target` and `spacecraft`. The reference lists all keys of each section, with
their units, defaults and limits:

| Section | Content |
|---|---|
| [`start`](../reference/design.md#start) | The start orbit and the epoch of the start |
| [`target`](../reference/design.md#target) | The target orbit and its tolerances |
| [`spacecraft`](../reference/design.md#spacecraft) | The mass at the start, the thrust and the specific impulse. The thrust and the specific impulse are constant. |
| [`operations`](../reference/design.md#operations) | When the engine is on |
| [`objective`](../reference/design.md#objective) | What the design minimises |
| [`forces`](../reference/design.md#forces) | The forces of the averaged dynamics |
| [`path`](../reference/design.md#path) | Limits for the orbit during the transfer |
| [`attitude`](../reference/design.md#attitude) | The attitude of the spacecraft |
| [`flight`](../reference/design.md#flight) | The propagation in the full dynamics |
| [`settings`](../reference/design.md#settings) | The mesh, the solver, the threads and the GPU |

There are also three keys outside the sections:

- `kind` is always `design`.
- `name` is the name of the transfer in the results. The default is the name of the file.
- `body` is the central body, `earth` or `moon`. The default is `earth`.

An unknown key is an error, and luneor proposes the nearest correct key. To find all errors of your files without a
calculation, use `luneor check cases/*.yaml`.

## The orbits

All orbits are in mean elements. You can give the size and the shape of the start orbit and of the target orbit in
three ways:

- `altitude`, for a circular orbit
- `perigee_altitude` and `apogee_altitude`
- `semi_major_axis` and `eccentricity`. The default eccentricity is 0.

The altitudes are above the equatorial radius of the body. This example goes from one circular orbit to a different
one:

```yaml
start:
  altitude: 500 km
  inclination: 53 deg
  node: 30 deg
target:
  altitude: 1000 km
  inclination: 53.5 deg
```

`start.epoch` gives the epoch of the start, in TDB. It sets the positions of the Sun, the Moon and the Earth. Without
this key, luneor uses `flight.epoch`, or 2027-01-01T00:00:00 TDB if the case has no flight. If you give the two
epochs, they must be equal.

### Free values of the target

The position of the spacecraft on the target orbit is always free. The ascending node and the argument of perigee are
free if you do not give them.

The altitude or the semi-major axis, the eccentricity and the inclination can be `free`, or in a range with `min`,
`max` or both:

```yaml
target:
  semi_major_axis: 42164.137 km
  eccentricity:
    max: 0.05
  inclination: 0 deg
```

With this target, the transfer of the example can end with an eccentricity up to 0.05. If the engine also stays on in
eclipses, this transfer is 3.3 days shorter than the transfer to a circular orbit.

If you give `altitude` together with a free eccentricity, the altitude is the semi-major axis minus the equatorial
radius.

### The ascending node of the target

J2 turns the plane of an orbit. For example, the node of an orbit at 1000 km with an inclination of 53.1 degrees moves
by 3.59 degrees each day. `target.node` is the node of the target at the start of the transfer. `target.drift` sets
its motion during the transfer:

- `j2` is the default: the node moves at the J2 rate of the target orbit. This rate is 0 if `forces.j2` is `false`.
- `none`: the node does not move.

If the altitude, the eccentricity or the inclination of the target is not one given value, the rate uses the value of
the start orbit. If this value is outside the range, the rate uses the nearest limit of the range.

### The ascending node of the start

If the launcher can deliver the spacecraft to any node, set `start.node: free` and give `target.node`. The solver then
finds the best node of the start orbit. A note in the report gives this node.

If the target has no given node, all start nodes have almost the same cost. luneor then uses a node of 0 degrees and
adds a note.

### The argument of perigee

If the start orbit is circular and the target is eccentric, all arguments of perigee of the target have the same cost.
luneor then uses 0 degrees and adds a note. If you want a different value, set `target.argument_of_perigee`.

## The objective

There are two objectives:

| `objective.minimise` | You give | The solver finds |
|---|---|---|
| `time` (the default) | The thrust fraction. The default is 100 %. | The fastest transfer |
| `propellant` | The duration | The thrust fraction and the transfer with the least propellant |

This example finds the transfer from the GTO to GEO with the least propellant in 100 days:

```yaml
operations:
  eclipses: thrust
  coasts: effectivity
objective:
  minimise: propellant
  duration: 100 d
  fraction: one
```

`objective.fraction` sets how the thrust fraction can change during the transfer:

- `nodes` is the default: one fraction for each costate node. The fraction is linear in time between the nodes.
- `one`: one fraction for the full transfer.

These are the results for the example, with the engine on in eclipses:

| Objective | Duration | Thrust fraction | Propellant |
|---|---|---|---|
| `time` | 79.266 days | 100 % | 130.943 kg |
| `propellant`, `fraction: one` | 100 days | 65.9 % | 108.860 kg |
| `propellant`, `fraction: nodes` | 100 days | 80.3 % at the start, 71.5 % at the end | 108.141 kg |

`operations.thrust_fraction_min` and `operations.thrust_fraction_max` limit a free fraction. Their defaults are 5 %
and 95 %.

If you plan a transfer again after a problem in flight, you can use the two objectives. With `propellant`, the epoch
of the arrival stays the same and the fraction changes. With `time`, the fraction stays the same and the arrival
moves.

## Coasts and eclipses

### The thrust fraction

The engine often cannot be on all the time, for example because of contacts with a ground station.
`operations.thrust_fraction` sets the part of the time of each revolution with the engine on:

```yaml
operations:
  thrust_fraction: 80 %
  coasts: effectivity
  eclipses: thrust
```

`operations.coasts` sets where the coasts are:

| `coasts` | Position of the coasts | Use it for |
|---|---|---|
| `nodes` (the default) | Halfway between the nodes. Each revolution has two thrust arcs, with their centres at the ascending node and the descending node. | Almost circular orbits |
| `effectivity` | Where the thrust has the smallest effect on the transfer | Eccentric orbits |

Select the option that agrees with your orbit:

- With `nodes`, the transfer from the GTO to GEO with a fraction of 80 % does not reach the target.
- With `effectivity`, the solver can have problems with almost circular orbits, and the advantage is very small there.

The coasts do not increase the duration by the same factor on all orbits. On an almost circular orbit, a fraction of
80 % increases the duration by a factor of approximately 1 / 0.8 = 1.25. On an eccentric orbit, the factor is smaller,
because the coasts are where the thrust has a small effect. The table below shows the example.

### Eclipses

`operations.eclipses` sets what the engine does in the shadow of the body:

- `coast` is the default: the engine is off in the shadow. The thrust fraction is then the part of the time in the
  light.
- `thrust`: the engine stays on in the shadow.

These are the results for the transfer from the GTO to GEO, with `coasts: effectivity`:

| Thrust fraction | `eclipses` | Duration | Δv | Propellant |
|---|---|---|---|---|
| 100 % | `thrust` | 79.266 days | 2202.119 m/s | 130.943 kg |
| 100 % | `coast` | 81.026 days | 2173.018 m/s | 129.329 kg |
| 80 % | `thrust` | 88.669 days | 1955.592 m/s | 117.180 kg |
| 80 % | `coast` | 90.979 days | 1928.293 m/s | 115.643 kg |

The shadow of the design is a cylinder behind the body. The design finds the part of each revolution in the shadow
with an error of less than 0.001 of a revolution. The error is larger if the orbit only touches the edge of the
shadow.

The design switches the engine smoothly, in a few degrees of the orbit, because the solver uses derivatives. The
report and the file `thrust.csv` show the thrust during a revolution.

## The Sun exclusion

Some spacecraft must not point a thruster to the Sun. Also, a spacecraft that keeps its solar array on the Sun must
turn very fast when the thrust goes near the Sun line. `operations.sun_exclusion` sets a minimum angle between the
thrust and the Sun line:

```yaml
operations:
  sun_exclusion: 10 deg
```

- The angle can be from 0 to 60 degrees. The default is 0, which sets no limit.
- The limit applies to a thrust to the Sun and to a thrust away from the Sun.
- The engine stays on. The solver changes the thrust law to keep the angle.

With 10 degrees, the example takes 16 minutes longer than without the limit.

luneor applies the limit in rounds:

1. It designs the transfer without the limit, for the first guess.
2. It applies the limit at the costate nodes and solves again.
3. It looks for the places between the nodes at which the thrust violates the limit.
4. It adds these places and solves again. `settings.place_rounds` sets the maximum number of these rounds, and the
   default is 12.

The notes of the report give the number of places and rounds. `transfer.json` contains the largest violation between
the places, in degrees.

The thrust law must have sufficient costate nodes to go around the Sun line. If the transfer does not reach the
target, increase `settings.nodes`.

## The forces

The averaged dynamics always include the gravity of the body as a point mass. The section `forces` adds other forces:

| Key | Force | Default |
|---|---|---|
| `j2` | The secular effect of J2: the node and the perigee turn | `true` |
| `j3` | J3, which changes the eccentricity | `false` |
| `drag` | Drag in an exponential atmosphere that rotates with the Earth | Not included |
| `sun` | The gravity of the Sun | `false` |
| `moon` | The gravity of the Moon, for a transfer about the Earth | `false` |
| `earth` | The gravity of the Earth, for a transfer about the Moon | `false` |

The positions of the Sun and the Moon come from analytical series. Their differences from the ephemeris DE432s are
less than 0.01 degrees for the Sun and 0.07 degrees for the Moon.

The drag needs the drag coefficient and the area of the spacecraft:

```yaml
forces:
  j3: true
  drag:
    cd: 2.2
    area: 10 m^2
```

The default atmosphere is that of the file `models/full.yaml`. On an orbit at 500 km during five days, the decrease of
the semi-major axis agrees with a propagation to 0.6 %. The eccentricity agrees to 4e-7.

## Path constraints

The section `path` limits the mean elements during the full transfer:

```yaml
path:
  perigee_altitude:
    min: 250 km
  apogee_altitude:
    max: 45000 km
```

You can limit `perigee_altitude`, `apogee_altitude`, `semi_major_axis`, `eccentricity` and `inclination`. Give `min`,
`max` or both for each.

For example, the apogee of the fastest transfer from the GTO to GEO increases to 48469 km if the engine stays on in
eclipses. With the limit of 45000 km, this transfer takes 0.29 days longer.

- The solver satisfies each limit at all points of the mesh. Between the points, luneor makes the mesh finer until the
  limits also hold within `settings.mesh_tolerances`. The default is 100 m for the altitudes. The summary and
  `transfer.json` give the largest violation between the points.
- The limits apply to the mean elements. The osculating perigee can be some kilometres lower in a low Earth orbit. If
  the limit protects the spacecraft from the atmosphere, add a margin.

## The attitude

The section `attitude` adds the attitude of the spacecraft. luneor uses this model of the spacecraft:

- The thrust has the direction of the +Z axis of the body.
- The solar array rotates about the Y axis of the body.
- The angular rate and the angular acceleration about each body axis have a limit.

luneor finds the attitude that follows the thrust law and gives the most power from the solar array.

```yaml
attitude:
  option: profile                     # or: joint
  rate_limit: 0.5 deg/s
  acceleration_limit: 0.01 deg/s^2
  intervals: 128                      # mesh intervals for each revolution
  points: 121                         # points of the transfer in the results
```

These values are the defaults, and all the keys are optional. There are two options:

| `option` | What luneor does | Use it |
|---|---|---|
| `profile` | It designs the transfer first. Then it solves the attitude during one revolution at each point. | To find the power, and to examine if the spacecraft can follow the thrust law |
| `joint` | It solves the transfer and the attitude together. The limits change the thrust law where the spacecraft cannot follow it. | If `profile` shows that the spacecraft cannot follow the thrust law |

With `joint`, `power_weight` sets the weight of the lost power in the objective. Its default is 1. The summary also
gives the duration of the transfer without the attitude, so you can see the cost of the limits.

During a coast, +Z is free. +Z must be on the thrust law again before the engine starts. In the design, "the engine is
on" means that the smooth thrust is half of the full thrust or more.

### If the spacecraft cannot follow the thrust law

When the engine is on, the +Z axis must turn with the direction of the thrust. During a coast, it must turn from the
last direction before the coast to the first direction after the coast. The maximum rate of the +Z axis is 1.41 times
`rate_limit`, when two body axes turn at their limits.

If the thrust law turns faster than this rate, no attitude is possible. With `profile`, luneor does not start the
solver for this point. The results then contain:

- the stop `infeasible` and the value `refused`
- the necessary rate, the maximum rate of the spacecraft, and where the turn occurs (`asked_deg_s`, `reach_deg_s` and
  `asked_across_coast` in `attitude.csv`).

You can use one of these solutions:

- a higher `rate_limit`
- `option: joint`
- a case with a thrust law that turns more slowly.

If luneor starts the solver for a point, a solution is not guaranteed. The limit of the acceleration can also prevent
a solution.

### The accuracy of the attitude

+Z is exactly on the thrust law at the points of the attitude mesh. Between the points, the angle from the thrust law
depends on `attitude.intervals`:

| `intervals` | Largest angle between the points |
|---|---|
| 16 | 0.05 rad |
| 32 | 0.003 rad |
| 43 or more | 0.001 rad |

A small number of intervals can also prevent convergence. Use the default of 128 if you do not have a reason to change
it.

## Propagate the thrust law

The averaged dynamics do not contain all effects. With a `flight` section, luneor propagates the thrust law in the
full dynamics of a model. The result shows how good the design is:

```yaml
flight:
  model: j2
  epoch: 2027-01-01T00:00:00 TDB
  true_longitude: 0 deg
```

| Key | Meaning |
|---|---|
| `model` | `j2` is the built-in model: the gravity of the Earth as a point mass with J2. You can also give a model file or a universe document of lunorbit. The path is relative to the case file. |
| `epoch` | The epoch of the start, in TDB |
| `true_longitude` | The position on the orbit at which the transfer starts: the node plus the argument of perigee plus the true anomaly |
| `dynamics`, `axes` | If `model` is a universe document, the names of its dynamics and of its axes. The defaults are the first dynamics about the body, and the equator of the body at the start. |
| `resolve` | See [Solve the transfer again in the full dynamics](#solve-the-transfer-again-in-the-full-dynamics) |

If the design does not reach the target, luneor does not propagate the thrust law. The flight must have a minimum of
two revolutions.

### Read the differences

luneor starts with the osculating state that has the mean elements of the start orbit. It propagates the transfer with
the thrust law, and it calculates the mean elements of each revolution. The summary then gives two comparisons.

**The last revolution and the design.** This difference shows the effects that the averaged dynamics do not include.
In the example, the semi-major axis has a difference of 2.4 km after an increase of 17768 km. With `models/full.yaml`,
the Sun and the Moon cause differences of tens of kilometres and approximately 0.1 degrees, if the design does not
include them.

**The orbit after the end of the thrust and the target.** This difference is usually larger, because the thrust also
causes variations in each revolution. The design does not select the position in the last revolution at which the
thrust stops. In GEO, a thrust of 300 mN on 1000 kg changes the semi-major axis by up to approximately 130 km in one
revolution. For this reason, the semi-major axis of the example is 105 km larger than the target.

To remove these differences, [solve the transfer again](#solve-the-transfer-again-in-the-full-dynamics).

### Eclipses in the propagation

If `operations.eclipses` is `coast`, the model must contain the shadow:

- The built-in model contains the shadow of the Earth. It uses the position of the Sun from the ephemeris DE432s,
  which is in the package.
- A model file must have the force `solar_radiation_pressure`, with the Earth in its `occulters`. `models/full.yaml`
  has it.

The engine switches in one of two ways:

| Case | The engine | The mass |
|---|---|---|
| The eclipses are the only coasts | It is fully on or fully off. It is off if less than half of the Sun is visible. | The mass that this engine uses |
| The case also has a thrust fraction less than 100 % or a free fraction | It follows the smooth switch of the design | The mass of the design |

### Use the full model

The file `models/full.yaml` contains these forces for a transfer about the Earth:

- the gravity field EIGEN-5C to degree and order 70
- the Moon and the Sun
- drag in an exponential atmosphere
- the radiation pressure of the Sun, with the shadow of the Earth
- solid tides.

Do these steps to use it:

1. Get its public data files. `luneor init` downloads them into a new folder. In a copy of the repository, run
   `python3 scripts/fetch_data.py`.
2. Copy the file, and set the areas and the coefficients of your spacecraft. The values in the file are only examples.
   You do not have to set the mass and the span, because luneor takes them from the case.
3. Set `flight.model: ../models/full.yaml` in the case, or the path of your copy.
4. Add the same forces to the section `forces` of the case: `j3: true`, `sun: true`, `moon: true` and `drag`. Then the
   design includes these effects too. In the file, the drag coefficient is `cd` multiplied by the parameter `Cd`. This
   is 2.2, with an area of 10 m².

The file of the Earth orientation contains predictions for approximately one year after its download. For a later
flight, get a new file: `luneor init --refresh`, or `python3 scripts/fetch_data.py --refresh` in a copy of the
repository.

## Solve the transfer again in the full dynamics

`flight.resolve` finds the fastest transfer in the full dynamics of the model. Use it if you need a transfer that
reaches the target exactly in these dynamics:

```yaml
flight:
  model: ../models/full.yaml
  resolve:
    segment: 1 d
    stages: 8
    time_limit: 30 min
```

All keys of `resolve` are optional, and [the reference](../reference/design.md#resolve) lists them. To use the
defaults, write `resolve:` with no keys.

luneor uses multiple shooting: it divides the transfer into segments of the duration `segment`, and lunorbit
propagates each segment. The solver changes the thrust law, the duration and the states between the segments. The
design is the first guess.

The thrust law of the design arrives at a distance from the target in the full dynamics. For this reason, the solver
goes to the target in steps. `stages` is the number of these steps. Then it minimises the duration.

At the `time_limit`, the solver stops. The result is then the best point that reaches the target.

The summary compares the duration, the propellant and the thrust law with those of the design. The solver often
reaches the target but does not fully converge. Then the summary contains "the target met, not optimal". The duration
can then be some minutes longer than the optimum.

The calculation time depends on the transfer and on the model:

- A transfer from 500 km to 560 km in four days with J2 takes some seconds.
- A transfer of some months with a gravity field of degree 20 takes tens of minutes.

Multiple shooting supports these cases only:

- the fastest transfer, with one thrust fraction
- `operations.coasts: nodes`, if the thrust fraction is less than 100 %
- a target without free elements or ranges for the size, the eccentricity and the inclination
- no path constraints and no Sun exclusion.

For other cases, luneor does the design and the propagation, writes their results and gives an error.

If the case has eclipses and a thrust fraction less than 100 %, the transfer takes longer than the design. In the
design, the fraction is a part of the time in the light. In multiple shooting, it is a part of the full revolution.

If the design selected the node of the start or an argument of perigee of 0 degrees, the solver can change these
values again.

## Transfers about the Moon

Set `body: moon` to design a transfer about the Moon. `flight.model` must then be a universe document of lunorbit with
dynamics about the Moon, for example `models/moon.yaml`:

```yaml
kind: design
name: Lunar transfer
body: moon
start:
  altitude: 3000 km
  inclination: 90 deg
target:
  altitude: 200 km
  inclination: 90 deg
spacecraft:
  mass: 1000 kg
  thrust: 200 mN
  specific_impulse: 1600 s
forces:
  sun: true
  earth: true
flight:
  model: ../models/moon.yaml
  epoch: 2027-01-01T00:00:00 TDB
```

`luneor init` downloads the public data of this file.

These points are different from a transfer about the Earth:

- The gravitational parameter, the radius, J2 and J3 come from the gravity field of the universe document. In
  `models/moon.yaml`, this is the field GL1800F. The altitudes are above its reference radius of 1738 km.
- The axes are those of the equator of the Moon at the start. You cannot use `flight.axes`.
- You can use the forces `sun` and `earth`. You cannot use `moon` and `drag`.
- If `operations.eclipses` is `coast`, the engine is off in the shadow of the Moon.

The averaged dynamics are good only if the thrust is small compared with the gravity of the Moon. When the engine
starts, the orbit gets an eccentricity of approximately 2F/(mg). F is the thrust, m is the mass and g is the local
gravity. The design does not include this eccentricity, and on an inclined orbit the gravity of the Earth then
increases it. If it is more than 0.005 at the highest point of the start orbit, luneor adds a note. Then [solve the
transfer again](#solve-the-transfer-again-in-the-full-dynamics) in the full dynamics, or use a lower start orbit.

## Use luneor from Python

The module `luneor.design` has the same functions as the command. This example designs the first transfer with the
engine on in eclipses:

```python
from luneor import design

case = design.Case(
    name="GTO to GEO, with thrust in eclipses",
    start=design.Orbit.from_altitudes(
        perigee_altitude_km=250,
        apogee_altitude_km=35786,
        inclination_deg=6,
        argument_of_perigee_deg=178,
    ),
    target=design.Target(a_km=42164.137, inclination_deg=0.0),
    spacecraft=design.Spacecraft(mass_kg=1000, thrust_mn=300, isp_s=1600),
    operations=design.Operations(eclipses="thrust"),
)
transfer = design.fastest(case)

# Make sure that the design is an optimum and reaches the target.
assert transfer.converged and transfer.met
print(transfer.summary())
print(f"{transfer.duration_days:.2f} days, {transfer.delta_v_m_s:.2f} m/s")

# The history contains numpy arrays with one value for each point of the mesh.
h = transfer.history
print(f"i from {h.inclination_deg[0]:.2f} to {h.inclination_deg[-1]:.2f} deg")

# Write the report and the data files.
transfer.write(output / "gto-geo")
```

In Python, the values are plain numbers and the names contain the units: `a_km`, `thrust_mn`.

| Function | Use |
|---|---|
| `design.read_case(path)` | To read a case file into a `Case` |
| `design.fastest(case)` | To design the fastest transfer |
| `design.solve(case)` | To design the transfer for the objective of the case |
| `design.Orbit.circular(...)`, `design.Target.circular(...)` | To describe circular orbits by their altitude |

If the start and the target are circular, `transfer.edelbaum_delta_v_m_s` contains the Δv of Edelbaum's transfer, for
a comparison.

A case does not change after you make it. Use `dataclasses.replace` to make a different case:

```python
import dataclasses

from luneor import design

coasting = dataclasses.replace(
    design.read_case("cases/gto-geo.yaml"),
    operations=design.Operations(thrust_fraction=0.8, coasts="effectivity", eclipses="thrust"),
    flight=None,  # the design only
)
t = design.fastest(coasting)
assert t.converged and t.met
print(t.summary())
print(t.thrust.arcs)  # the number of thrust arcs at the start, in the middle and at the end
```

`flown.fly` propagates the thrust law in the model of the flight:

```python
from luneor import design, flown

case = design.read_case("cases/gto-geo.yaml")
transfer = design.fastest(case)
result = flown.fly(transfer)
print(result.summary())

# The differences from the design at the last revolution: a [m], e, i [deg].
a, e, i = result.last()
assert abs(a) < 1e-3 * 17768e3  # less than 0.1 % of the change of the semi-major axis
print(result.reached_minus_target())

transfer.write(output / "gto-geo-flown", flown=result)
```

`run.carry_out(case)` does all the steps of the command `luneor design`. [The API](../api/README.md) describes all the
modules. To design many cases, see [Sweeps and budgets](sweeps-and-budgets.md).

## The settings of the solver

The defaults are good for most cases. These are the important keys of the section `settings`:

| Key | Meaning | Default |
|---|---|---|
| `nodes` | The number of costate nodes. With more nodes, the thrust law can change faster. | 10 |
| `intervals` | The number of mesh intervals. It must be a multiple of `nodes` - 1. | luneor selects it |
| `refine` | If the mesh is not accurate, double the intervals and solve again, a maximum of three times | `true` |
| `mesh_tolerances` | The permitted error of the mesh | 100 m, 1e-5, 0.001 deg |
| `samples` | The number of points in each revolution for the averages | 64, or 256 with coasts, eclipses or a Sun exclusion |
| `threads` | The number of CPU threads. 0 uses all the cores. | 0 |
| `device` | `cpu`, or `gpu` for an NVIDIA GPU | `cpu` |
| `max_iterations` | The maximum number of iterations of each solve | 200 |
| `time_limit` | The time limit of each solve, for example `10 min` | No limit |

**The mesh.** luneor selects approximately one interval for two days, and a minimum of four intervals between two
costate nodes. After each solve, it propagates the thrust law in the averaged dynamics with an integrator. The
difference at the end is the error of the mesh. The report shows it in the row "Accuracy". When the number of
intervals doubles, the error decreases by a factor of 16.

**The time limit.** At the limit, the solver stops after the current iteration. The result is the best point that
reaches the target, if there is one. The summary tells you that the time limit stopped the solver.

**The GPU.** With `device: gpu`, lunorbit calculates the derivatives of the collocation on the GPU. The other
calculations stay on the CPU. You must have lunorbit with CUDA, which is the usual build from PyPI, and a driver for
CUDA 13. If they are not available, luneor gives an error. With `attitude.option: joint`, the GPU supports only
continuous thrust: no coasts, no eclipses with `coast`, and the objective `time`.

## The log of the solver

lunorbit contains [LUNOPT](https://github.com/luna-space/lunopt), the solver for the optimisation. Each line of the
log is one iteration:

| Column | Meaning |
|---|---|
| `iter` | The number of the iteration |
| `objective` | The duration in seconds. With the objective `propellant`, it is the final mass divided by the initial mass, with a negative sign. |
| `infeasible` | The largest violation of a constraint, divided by its tolerance. If it is 1 or less, the point satisfies all constraints. |
| `stationary` | The relative error of the conditions for an optimum. If it is 1e-6 or less, the point is optimal. |
| `step` | The length of the step, in the scales of the free values |
| `alpha` | The part of the step that the solver used. The letter after it shows why the solver accepted the step: `f` for a better objective, `h` for a smaller violation. |
| `regularised` | The value that the solver added to the Hessian |
| `H` | `*` if the solver calculated a new Hessian after the step |
| `evals` | The number of evaluations of the constraints |
| `time` | The time from the start of the solve |

A line can end with one of these words:

- `restoration`: the solver only decreases the violation of the constraints in this iteration.
- `fallback`: the solve did not converge, and the solver looks for a point that reaches the target.

A design can have more than one solve, for example on a finer mesh. Each solve starts with a line such as
`Solve: 90 intervals`.

With `attitude.option: profile`, the log then has one line for each point of the attitude. With `flight.resolve`, it
also shows the iterations of the multiple shooting.

## If the solver does not converge

Read the summary first. It shows one of these results:

| The summary contains | Meaning |
|---|---|
| "The solver converged" | The transfer is an optimum and reaches the target |
| "The time limit stopped the solver" | The transfer reaches the target, but the time limit stopped the solver before the optimum |
| "The solver did NOT converge" | The transfer reaches the target, but it is not an optimum |
| "The transfer does NOT reach the target" | Do not use the numbers |

Then try these solutions:

1. Make sure that the coasts agree with the orbit: `effectivity` for an eccentric orbit, `nodes` for an almost
   circular orbit.
2. If the thrust law must turn fast, increase `settings.nodes`.
3. Remove the path constraints, the Sun exclusion or the attitude, and add them again one at a time.
4. If the solver reached the maximum number of iterations, increase `settings.max_iterations`.

If the solve did not converge, the command also prints a diagnosis. To print it each time, use the option
`--diagnose`. The diagnosis describes the last point of the solver:

- **The constraints**, in groups: `simpson` and `hermite` are the averaged dynamics on the intervals. `a`, `f`, `g`,
  `h`, `k` and `tan2_half_i` are the target. For each group, it shows the largest violation and the highest price.
- **The price** of a constraint: the change of the objective if the target moves by its tolerance. The constraints
  with the highest prices are the most difficult.
- **The free values**, in groups: `y.p` to `y.m` are the states at the mesh points, and `w` is the thrust law. The
  other groups are `duration` and `fraction`. The diagnosis shows the values that are at a limit, and the values that
  are farthest from an optimum.
- **The rank** of the constraints: if it is less than their number, some constraints depend on others.

## The files of the results

`luneor design` writes these files to `results/` and the name of the case file. The option `-o` sets a different
folder.

| File | Content |
|---|---|
| `report.html` | The report with its charts |
| `transfer.json` | The case, the results, the solves, the accuracy of the mesh and the thrust law. It also contains the versions of luneor and lunorbit and the SHA-256 checksum of the case file. |
| `history.csv` | The mean elements, the altitudes of the perigee and the apogee, and the mass at the points of the mesh |
| `law.csv` | The thrust law: the five costates at each costate node |
| `iterations.csv` | The log of the solver |
| `thrust.csv` | The thrust during one revolution at the start, in the middle and at the end, as a part of the full thrust. luneor writes this file if the case has coasts, eclipses or a Sun exclusion. |
| `attitude.csv` | With `attitude`: the power, the rates, the accelerations, the angle from the thrust law and the solve, for each point |
| `attitude.json` | With `attitude`: the same data, and the attitude during the revolution at each point |
| `attitude_iterations.csv` | With `attitude.option: profile`: the log of the solver for each point |
| `flight.csv` | With `flight`: the mean elements of the propagation and of the design, and the mass, for each revolution |
| `resolved_iterations.csv` | With `flight.resolve`: the log of the multiple shooting |

The names of the columns contain the units, for example `a_km` and `t_days`. In `history.csv`, the node is empty if
the orbit is equatorial. The argument of perigee is empty if the orbit is equatorial or circular.

`transfer.json` also contains the results of the propagation in `flight` and of the multiple shooting in `resolved`.
`transfer.solver` gives the reason why each solve stopped, in `stop`:

| `stop` | Meaning |
|---|---|
| `converged` | The solver found an optimum |
| `feasible` | The solve did not converge. The result is the best point that reaches the target. |
| `time` | The solve reached the time limit |
| `iterations` | The solve reached the maximum number of iterations |
| `stalled` | The solver found no better point |
| `infeasible` | The solver found no point that satisfies the constraints |

## The method

1. **The averaged dynamics.** lunorbit averages the rates of the mean equinoctial elements over each revolution. It
   adds the effects of J2 and of the other forces.
2. **The thrust law.** The direction of the thrust comes from the five costates and the position on the orbit. So it
   changes during each revolution. For this reason, the optimum needs less Δv than Edelbaum's transfer. In Edelbaum's
   transfer, the size of the yaw angle is constant during a revolution.
3. **The optimisation.** lunorbit changes the design into an optimisation problem with Hermite-Simpson collocation,
   which has an error of fourth order. LUNOPT solves the problem with exact second derivatives.
4. **The first guess.** luneor calculates the expected duration from the Δv of a simple formula. This duration also
   sets the first mesh.

The page [Low-thrust transfers](https://github.com/luna-space/lunorbit/blob/main/docs/methods/low-thrust.md) of
lunorbit gives the equations, the references and the accuracy of the averaged dynamics.

## Limits

- The design uses averaged dynamics. To know the differences, propagate the thrust law. To reach the target exactly,
  solve the transfer again in the full dynamics.
- You cannot give intervals without thrust at fixed epochs, for example for a contact with a station.
- You cannot limit the rate at which the thrust law turns, other than with `attitude.option: joint`.
- The central body must be the Earth or the Moon.
- luneor supports Linux on x86-64 with Python 3.12 or later.
