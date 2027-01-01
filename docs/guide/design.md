# Designing a low-thrust transfer

luneor finds the many-revolution transfer between two orbits, circular or eccentric, for a
spacecraft with an electric engine, at the least time or at the least propellant for a given time:
how long it takes, the Δv and the propellant, how the orbit evolves, and the thrust law that flies
it. It is the planning answer: averaged dynamics (the mean elements over each revolution), solved in
about a second. The law can then be flown in a model's full dynamics, and the transfer solved again
there.

## A first transfer

The example case is an all-electric geostationary satellite raising itself from its launcher's
transfer orbit (250 × 35786 km at 6°) to the geostationary orbit: a tonne, 300 mN at 1600 s.

```bash
luneor design cases/gto-geo.yaml
```

```
solving on 45 intervals
 iter        objective  infeasible  stationary      step     alpha  regularised  H  evals     time
    0   6.55738178e+06    6.61e+06    1.30e+00  1.12e+00  1.0000 h     1.32e-02  *      2    0.12 s
    1   6.58194595e+06    2.23e+08    8.15e+01  3.31e-01  1.0000 h     1.00e+00  *      3    0.17 s
  ...
    9   7.00061654e+06    6.29e+04    1.52e-03  7.12e-04  1.0000 h     0.00e+00  *     14    0.62 s
   10   7.00065016e+06    1.16e+02    2.76e-06  1.75e-06  1.0000 h     0.00e+00        15    0.63 s
   11   7.00065023e+06    9.65e-04    2.19e-11  0.00e+00  0.0000       0.00e+00        15    0.63 s

GTO to GEO: 81.026 days, Δv 2173.018 m/s, propellant 129.329 kg, 115.3 revolutions; the engine off
in eclipses; a 24396.1 -> 42164.1 km, e 0.7283 -> 0.0000, i 6.000 -> 0.000 deg; converged in 11
iterations on 45 intervals
flown in point mass and J2 with the Earth's shadow (built in): 114 revolutions; the last against
the design a +2438.2 m, e +4.83e-04, i +7.81e-03 deg; the orbit reached against the target
a +104967.5 m, e +1.57e-03, i +8.59e-03 deg; the engine off in the shadow by its own switch, on
96.6% of the time
results: results/gto-geo/ (report.html, transfer.json, history.csv, law.csv, iterations.csv, thrust.csv, flight.csv)
```

Open `results/gto-geo/report.html` in a browser: the numbers, the case, the mean elements and the
mass in time, the thrust law, and the law flown (below). It works offline and follows the system's
light or dark theme.

## The solver's log, and what holds a solve back

While it solves, the command prints the log of lunorbit's SQP (LUNOPT's), a row an iteration (as IPOPT
and WORHP do):

| Column | What it is |
|---|---|
| `objective` | the duration in seconds (the least time), or the final mass over the start's, negated (the least propellant) |
| `infeasible` | the largest constraint's violation over its tolerance: 1 or less is met |
| `stationary` | how far the point is from optimal (the objective's gradient against the constraints', relative): 1e-6 or less is |
| `step`, `alpha` | the step's length in the unknowns' scales, and the share of it the line search took (the last row has none); after `alpha`, how the filter line search took the step: `f` for the objective, `h` for the violation |
| `regularised` | what was added to the Hessian: the inertia correction, or the trust region shortening the step |
| `H` | `*`: the Hessian evaluated anew at the point the step reached |
| `evals`, `time` | the evaluations of the constraints so far, and the seconds since the solve began |

A row that ends with `restoration` is an iteration of the feasibility restoration (the solver
lowering the violation alone, where its steps no longer did); `fallback`, of the feasibility fallback
(a solve that did not converge, looking for a point that meets the target). Each refinement of the
mesh is another solve under its own heading. `-q` leaves the log out.

Where a solve does not converge or does not meet the target, the command then prints what holds it
back at its last point (`--diagnose` prints it every time): the constraints by family (`simpson` and
`hermite` the dynamics over the intervals, `a`, `f`, `g`, `h`, `k`, `tan2_half_i` the target),
the worst violation and the highest **price** of each (|λ| × the tolerance: the objective's change
were the target eased by its tolerance; the highest prices are the prohibitive constraints); the
unknowns by family (`y.p` … `y.m` the states at the points, `w` the law's nodes, `duration`, a
`fraction`), those held at a bound and those whose stationarity fails most; the constraints'
Jacobian's rank and any dependent constraints; unknowns nothing depends on. A solve that stopped
has no multipliers of its own, so the least-squares ones stand in.

## The case file

YAML in block style; orbits are **mean** elements. A value with a dimension carries its unit, as
in lunorbit's own files: `apogee_altitude: 35786 km`, `inclination: 6 deg`, `thrust: 300 mN`. Any
unit of the same dimension will do (`35786000 m`, `0.105 rad`, `0.3 N`, `25 min`): the symbols are `m`,
`cm`, `mm`, `km`, `au`; `s`, `min`, `h`, `d`; `kg`, `g`; `N`, `mN`, `kN`; `rad`, `deg`. A value
without its unit, or in a unit of another dimension, is an error. The eccentricity and the
settings are plain numbers.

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

| Key | Meaning | Default |
|---|---|---|
| `kind` | `design` | required |
| `name` | the transfer's name in the results | the file's name |
| `body` | the body the transfer is about: `earth` or `moon` (below, "About the Moon") | `earth` |
| `start.altitude` | a circle's mean altitude above the equatorial radius | one of the three ways |
| `start.semi_major_axis` with `start.eccentricity` | the semi-major axis and the eccentricity (0 by default) | |
| `start.perigee_altitude` with `start.apogee_altitude` | an ellipse by its altitudes, such as a GTO of 250 × 35786 km | |
| `start.inclination` | inclination | required |
| `start.node`, `start.argument_of_perigee` | node (RAAN) and argument of perigee; the node may be `free` (below) | 0 deg |
| `start.epoch` | the transfer's start (TDB): where the Sun and the Moon are; the flight starts there too | the flight's, or 2027-01-01T00:00:00 TDB |
| `target.altitude`, or `target.semi_major_axis` with `target.eccentricity`, or `target.perigee_altitude` with `target.apogee_altitude` | the target's orbit, as for the start | one of the three ways |
| `target.inclination` | inclination | required |
| `target.altitude`, `.semi_major_axis`, `.eccentricity`, `.inclination` as `free` or a range | the design chooses it: `free`, or a mapping of `min` and `max` (either may be left out); beside `altitude`, an `eccentricity` free or in a range (the altitude then the mean one, a − R) | given |
| `target.argument_of_perigee` | where the target's perigee is in its plane | free |
| `target.node` | the target plane's node at the start (`free`: as left out) | free |
| `target.drift` | `j2`: the given node moves at the target orbit's J2 rate, as the plane does; `none`: fixed | `j2` |
| `target.tolerances.semi_major_axis`, `.eccentricity`, `.inclination` | how close counts as arrived | 1 m, 1e-6, 1e-6 rad |
| `spacecraft.mass`, `.thrust`, `.specific_impulse` | the mass at the start, the constant thrust and specific impulse (a time) | required |
| `operations.thrust_fraction` | the share of each revolution's time the engine thrusts, a percentage (`80 %`); with `eclipses: coast` the share of the time in the light | `100 %` |
| `operations.coasts` | where the coasts go: `nodes` (thrust arcs centred on the nodes) or `effectivity` (where the thrust does least) | `nodes` |
| `operations.thrust_fraction_min`, `.thrust_fraction_max` | the bounds of a free fraction (below) | `5 %`, `95 %` |
| `operations.eclipses` | `coast` in the Earth's shadow, the engine off, or `thrust` through it (below) | `coast` |
| `operations.sun_exclusion` | the thrust's line held at least this angle off the Sun's, either way, wherever the engine thrusts (`10 deg`; below) | none |
| `objective.minimise` | `time` (the fastest, at `thrust_fraction`) or `propellant` (the least, for a given duration) | `time` |
| `objective.duration` | with `propellant`: the duration, kept | |
| `objective.fraction` | with `propellant`: one per law node (`nodes`), evolving along the transfer, or `one` for the transfer, free within the bounds | `nodes` |
| `forces.j2` | J2's secular rates (the node and the perigee turn) | true |
| `forces.j3` | J3, averaged over each revolution: the eccentricity's forcing that the frozen eccentricity balances | false |
| `forces.drag.cd`, `.area` | drag averaged over each revolution: the spacecraft's c_D and area | none |
| `forces.drag.reference_height`, `.reference_density`, `.scale_height` | the exponential atmosphere, rotating with the Earth (the full model's by default) | 500 km, 6.967e-13 kg/m^3, 63.822 km |
| `forces.sun`, `forces.moon` | the Sun and the Moon, averaged over each revolution at their places by lunorbit's low-precision series (the Sun within 0.01°, the Moon within 0.07° of DE432s) | false |
| `forces.earth` | about the Moon: the Earth, averaged as the Sun is (`forces.moon` is the Moon's pull about the Earth) | false |
| `path.perigee_altitude`, `.apogee_altitude`, `.semi_major_axis`, `.eccentricity`, `.inclination` | path constraints: each a `min`, a `max` or both, held along the whole transfer (below) | none |
| `settings.nodes` | the thrust law's nodes in time (its freedom) | 10 |
| `settings.intervals` | the collocation's mesh, a multiple of nodes − 1 | chosen (below) |
| `settings.refine` | refine the mesh until the answer is accurate | true |
| `settings.mesh_tolerances.semi_major_axis`, `.eccentricity`, `.inclination` | how close the law flown by an integrator must arrive to the collocation's end before the mesh is refined | `100 m`, `1e-5`, `0.001 deg` |
| `settings.samples` | points over a revolution in the averaging | 64; 256 with coasts |
| `settings.switch_width` | the coasts' switch smoothed over this share of its score's spread | 0.05 |
| `settings.threads` | threads for the evaluations (0: every core) | 0 |
| `settings.device` | where the collocation's points' partials and curvature are computed: `cpu` (the threads) or `gpu` (a CUDA device with a driver for CUDA 13). Every transfer (coasts, eclipses, a Sun exclusion, the least propellant) but the attitude designed with it (`attitude.option: joint`), which takes continuous thrust alone there; `gpu` where lunorbit has no CUDA or the machine no device is refused. The KKT system, the line search, the law flown and the attitude's profile stay on the CPU | `cpu` |
| `settings.max_iterations` | the solver's limit, each solve's (the transfer's, and each design point's attitude in the profile) | 200 |
| `settings.time_limit` | each solve's time limit (`10 min`; the transfer's, the joint solve's, each design point's attitude in the profile); the solver then answers with the best point it met that meets the target, the summary saying so | none |
| `settings.place_rounds` | with a Sun exclusion, the rounds of places added where the thrust crosses into it between the places it is held at (the law's nodes first; below); 0: the nodes alone | 12 |
| `flight.model` | where the law is flown: `j2` (the point mass and J2, built in), a lunorbit model file or a universe document (required about the Moon), relative to the case file | `j2` |
| `flight.epoch` | the start, in TDB | 2027-01-01T00:00:00 TDB |
| `flight.dynamics` | where `flight.model` is a universe document: its dynamics that is the model | its first about the body |
| `flight.axes` | where `flight.model` is a universe document: its axes that are the transfer's frame, taken at the start (about the Moon refused: the Moon's equator at the start) | its equator of the body |
| `flight.true_longitude` | where on the start orbit the thrust starts (node + argument of perigee + true anomaly) | 0 deg |
| `flight.resolve` | the design solved again in the flight's model (below, "Solved again in the full dynamics"); the bare key its defaults | none |
| `flight.resolve.segment` | the shooting segments' length | 1 d |
| `flight.resolve.stages` | the target approached in that many steps from where the design's law arrives in the flight's model | 8 |
| `flight.resolve.max_iterations` | the solver's limit | 200 |
| `flight.resolve.time_limit` | its time limit; it then answers with the best point met that meets the target | none |
| `flight.resolve.tolerance` | the flights' integrator tolerance, relative and absolute | 1e-11 |

Without a `flight` section the law is not flown.

**Path constraints** (lunorbit spec 0028 (82), (83)) bound the orbit along the whole
transfer, not only at its ends:

```yaml
path:
  perigee_altitude:
    min: 250 km
  apogee_altitude:
    max: 45000 km
```

keeps GTO to GEO's perigee at 250 km or above and its apogee at 45000 km or below; through the
shadow the fastest transfer's apogee otherwise climbs to 48469 km on the way, and held below
45000 km it takes 0.29 days longer. Each bound holds at every point of the mesh (an inequality the solver keeps), and the
mesh is refined until it also holds between the points within the mesh tolerances (`100 m` for the
altitudes and the semi-major axis); the summary and `transfer.json`'s `path` say how far it went
beyond between them. The bounds are on the mean elements: the osculating perigee dips below the mean
one by the short-period terms (kilometres in LEO under J2), so a floor against the atmosphere
carries that margin. The radii take the eccentricity rounded up at the circle (by 1e-6), so both
bounds hold with a few metres to spare there.

**The attitude** (lunorbit spec 0029): the thrust along the body's +Z,
the solar array turning about the body's Y, and the body's rate and acceleration limited on each
axis:

```yaml
attitude:
  option: profile              # or joint
  rate_limit: 0.5 deg/s
  acceleration_limit: 0.01 deg/s^2
  intervals: 128               # the attitude's intervals a revolution
  points: 121                  # the design points kept for the views
  power_weight: 1              # joint only
```

`profile` flies each averaged revolution in attitude after the design: +Z on the law, the array
turned for the most power within the limits (the yaw steering where the limits allow it). `joint`
designs the transfer and every point's attitude together, the limits changing the law where the
body cannot follow it (GTO to GEO at 0.04 deg/s takes 23 minutes longer than its transfer alone),
and reports the transfer alone's duration beside its own. The Sun is the low-precision series' at
each point's time from `start.epoch`. Every key is optional; the section absent, no attitude.

**With coasts** (a thrust fraction below 100 %, a free one, `operations.eclipses: coast`, a Sun
exclusion) both options hold +Z on the law wherever the engine thrusts and leave it free where it
coasts, back on the law before the thrust starts (lunorbit spec 0029 increment 4 and revision 9).
"Thrusts" means the design's smoothed thrust at one half or more (the smooth switch stands for an
engine that is on or off, and one half is where it switches); +Z is free from two of the switch's widths further
into a coast, so that GTO's short eclipses free it too. The summary says how far +Z leaves the law
on the coasts; `attitude.json` has each node's thrust weight and `attitude.csv` each point's
`coast_pointing_rad` and `coasting_share` (of the revolution's time).

**A law the body cannot follow** (lunorbit spec 0029 (38)). With +Z on the law, the
body's thrust axis turns as the law's direction does, and with limits of `rate_limit` an axis it
turns at 1.41 times that at the most. A profile point asks more than that in one of two ways: the
law turns faster with the engine on, or a coast is too short for the slew from the direction at
its start to the direction at its end. No attitude within the limits exists then, and the point
is not solved: it is answered at once, its stop `infeasible`, its record `refused`, with what the
law asks, where, and what the body reaches (`attitude.json`'s `solve.demand`, `attitude.csv`'s
`asked_deg_s`, `reach_deg_s` and `asked_across_coast`; the command line's line for the point; the
summary counts them). Every point's record has what it asks, refused or not. The cure is a faster
body, `joint` (which changes the law where the body cannot follow it), or a design whose law
turns more slowly. The answer at once is given from 1 % above what the body reaches (the margin
for the mesh's own rounding): a point inside that 1 % is solved and ends unsolved after its
iterations. A point not refused is not thereby feasible: the acceleration limit can still be what
stops it, and that is the solve's to find.

The attitude's accelerations are linear between the points of its mesh
(`attitude.intervals` a revolution), +Z is on the law at those points and within a small cone of it
between them: the summary's and `attitude.json`'s `pointing_rad` is the angle at the points (zero
to rounding), `midpoint_pointing_rad` the largest between them (0.05 rad at 16 intervals, 0.003 at
32, a thousandth of a radian from 43 on). The mesh is 128 intervals a revolution by default: on GTO to GEO two revolutions near
day 91 could not be solved on 64 and the joint solve took 116 iterations and 406 s, on 128 four
and 45 s. It is the attitude's own mesh: the averaging's points a revolution (`settings.samples`)
are another, which it leaves as they are.

With `profile` each kept point's revolution is a solve of its own (lunorbit's SQP, the objective the
power lost over the revolution), the points over `settings.threads`. `luneor design` prints
a line for each as it ends (its day, iterations, evaluations, the answer's infeasibility, the last
stationarity, the power, the time and why it stopped), the summary counts the solves and their
iterations and says how many did not converge, and the results keep each solve's record and its
iterations (`attitude.csv`, `attitude.json`, `attitude_iterations.csv`). `joint` is one solve with
the transfer: its iterations are the design's (`iterations.csv`).

**The target's elements free or in a range.** Its altitude (or semi-major axis), eccentricity and
inclination can each be left to the design (lunorbit spec 0028 (58)):

```yaml
target:
  semi_major_axis: 42164.137 km
  eccentricity:
    max: 0.05
  inclination: 0 deg
```

arrives at GEO's semi-major axis on the equator with any eccentricity up to 0.05: 3.3 days sooner
than a circle from the GTO of `cases/gto-geo.yaml` at full thrust. A range holding the start's value
asks nothing of that element; one out of reach is met at its nearer edge. With a node given and
the inclination free, only the plane's direction is held; with an argument of perigee given and the
eccentricity free, only the perigee's direction. A free element's J2 drift and the estimates take
the start's value (within the range).

**The start's node free** (`start.node: free`): the design chooses it, the node the launcher
should deliver the spacecraft into. The start is then a boundary like the target (lunorbit's spec 0028
(56)): its a, e, i and mass held, its node one more unknown, found in the same solve where the
transfer meets the target's plane drifted to the arrival. A note gives the node, and
`Transfer.start_node_free` says it was found. Without a target node every start node costs the same
(J2, J3 and the drag turn every plane about the pole alike; the Sun and the Moon make it differ,
though little), and the tool takes 0°.

A misspelt key is an error, not a default. A key of the first files, with its unit in its name
(`altitude_km: 500`), is refused with its new line (`altitude: 500 km`). In Python the names
still carry the units (`design.Orbit(a_km=...)`, below): there the value is a plain number.
`luneor check cases/*.yaml` reads files without designing them.

A circular orbit is given by its altitude alone:

```yaml
start:
  altitude: 500 km
  inclination: 53 deg
  node: 30 deg
target:
  altitude: 1000 km
  inclination: 53.5 deg
```

**Coasts: a thrust fraction.** Most electric orbit raising does not thrust all the time: room is
left in every revolution for station passes and the rest. `operations.thrust_fraction: 80 %`
keeps the engine on for 80 % of each revolution's time:

```yaml
operations:
  thrust_fraction: 80 %
  coasts: effectivity
  eclipses: thrust
```

```
GTO to GEO: 88.669 days, Δv 1955.592 m/s, propellant 117.180 kg, 133.9 revolutions;
thrust 80 % of each revolution (1/2 arcs, the coasts where least effective); a 24396.1 -> 42164.1 km, ...
```

`coasts: effectivity` puts the coasts wherever the thrust does least, the optimal placement.
Against the engine on throughout (79.266 days and 2202.119 m/s, through the shadow) the transfer
takes 1.12 times as long, not 1 / 0.8, on 11 % less Δv: what is left out is each revolution's
least effective fifth. With `coasts: nodes` the thrust comes in two arcs a revolution centred on
the orbit's nodes, the coasts at the antinodes, where a turn gains least. That is the placement
for near-circular orbits, where `effectivity` makes the solver struggle for little (on a
near-circular raise with a 0.5° turn it costs 0.0011 m/s less than the nodes; lunorbit spec 0028
test 30), and a transfer then takes about 1 / 0.8 of the time. On an eccentric orbit take
`effectivity`: GTO to GEO at 80 % does not converge with the coasts at the nodes. The report
draws the thrust over a revolution, and `thrust.csv` has it. The switch between thrust and coast
is smoothed over a few degrees so that the design stays differentiable; flown (below), each arc
starts and stops where the switch crosses one half, at the true position on the orbit.

**Eclipses.** By default the engine is off in the Earth's shadow (`operations.eclipses: coast`,
lunorbit spec 0028 (74) to (78); `thrust` keeps it on through the shadow). The design takes the Sun
where it is at the start's epoch
(`start.epoch`) and keeps the thrust on the lit part of each revolution. The shadow is a cylinder
behind the Earth, its edge smoothed over about one of the 256 points a revolution (256 is the
default with eclipses). The shadow's share comes within 0.001 of a revolution of the exact
cylinder's, except within a degree or two of the angle where the orbit only grazes the shadow.
The thrust fraction is then the share of the time in the light: the part of the orbit in the
shadow is left out first, and the coasts are placed in what remains. The example case coasts in
the shadow: 81.026 days against 79.266 through it, on 1.3 % less Δv (2173.018 against 2202.119 m/s).
With a thrust fraction too:

```yaml
operations:
  thrust_fraction: 80 %
  coasts: effectivity
  eclipses: coast
```

```
GTO to GEO: 90.979 days, Δv 1928.293 m/s, propellant 115.643 kg, 139.1 revolutions;
thrust 80 % of the time in the light (1/2/3 arcs, the coasts where least effective); the engine off in eclipses; ...
```

A flight with eclipses is off in its model's own shadow, penumbra included: a model file's
`solar_radiation_pressure` term with the Earth among its occulters (`models/full.yaml`), or the
built-in `j2` model, which then takes the Earth's shadow from DE432s's Sun (`data/de432s.bsp`,
which comes with the package).

**The Sun's line.** `operations.sun_exclusion: 10 deg` holds the thrust's line at least 10 degrees
off the Sun's, towards the Sun or away from it, wherever the engine thrusts (lunorbit spec 0028 (88) to
(90)): yaw steering, which turns the solar array's axis across the thrust and the Sun, is singular
there, and some platforms keep the Sun off their thrusters. The engine stays on: the design shapes its
law so that over every mesh point's revolution, and at places inside each interval, its direction
keeps the angle (a path constraint, a smooth maximum over the revolution's points, 256 by default with
it). Raising a circle with the Sun 3 degrees off its plane, the law tilts out of the plane where it
passes the Sun: 33 minutes longer than without the constraint, where coasting through the Sun's line
took 5.4 hours. The tool designs the transfer without the constraint first and starts from its law.
A law must have the nodes to turn around the Sun's line: GTO to GEO from 2027-01-01 cannot with 4
nodes (the summary's notes say so) and can with 10, 2.9 hours longer. The constraint is held first at
the law's nodes, then the tool looks between them (at sixteenths of every mesh interval) and adds a
place wherever the thrust's line crosses into the angle, and solves again, for up to
`settings.place_rounds` rounds (12; lunorbit spec 0028 (92)): a GTO's stretch of near-radial thrust,
where the law turns fast through the Sun's line, gets places where it needs them. Held everywhere
from the start, a GTO to GEO at 15 degrees stalled infeasible; from its 16 nodes it took 8 rounds,
58 places and 21 seconds. The summary's notes say how many places and rounds it took, and
`transfer.json`'s `path` what is left between them (`sun_exclusion`, degrees). The flight in dynamics flies the law.

**Two objectives: a fixed arrival, or a free one.** By default the design is the fastest at the
operations' thrust fraction, and the arrival falls where it falls. `objective: minimise: propellant`
keeps a given duration instead and frees the fraction: the least propellant that still arrives
then. GTO to GEO in 100 days, through the shadow:

```yaml
operations:
  eclipses: thrust
  coasts: effectivity
objective:
  minimise: propellant
  duration: 100 d
  fraction: one
```

thrusts 65.9 % of each revolution and takes 108.860 kg, 22.1 kg less than the fastest transfer's
130.943 kg in 79.266 days. With `fraction: nodes` the fraction is free at each law node, linear
between, and evolves for the most final mass: here 80.3 % falling to 71.5 %, another 0.72 kg less.
In 300 days at 100 mN, GTO to GEO thrusts 82 % of each revolution at the start, 56 % around day 230
and 73 % at the end, 0.73 kg less propellant than one fraction throughout. These are the two ways
to plan again after a disturbance: keep the arrival and change the fraction, or keep the fraction
and let the arrival slip.

**A target plane that drifts.** A plane is not fixed in space: J2 turns its node, 3.59° a day at
1000 km and 53.1°. A `target.node` is the plane's at the start, and by default (`drift: j2`) the
design meets it where it will be at the arrival; `drift: none` holds it fixed. An arrival later
meets the plane further on, and a plane that is not where the transfer arrives of itself costs
thrust out of the plane.

**The target's free elements.** The phase is always free. The node is free unless given (an
equatorial target has none). The argument of perigee is free unless given. From a circular start
every argument of perigee of an eccentric target costs the same (J2 turns the perigee uniformly),
so the optimum is a circle of points no solver settles on: the tool takes 0° and says so in the
report's notes. Give it where it matters (`target.argument_of_perigee`).

## From Python

The same tool as a library. A case is built from plain values, `fastest` designs it, and the
transfer has its numbers, its history as arrays, its law and its files:

```python
from luneor import design

case = design.Case(
    name="GTO to GEO, through the shadow",
    start=design.Orbit.from_altitudes(
        perigee_altitude_km=250,
        apogee_altitude_km=35786,
        inclination_deg=6,
        argument_of_perigee_deg=178,
    ),
    target=design.Target(a_km=42164.137, inclination_deg=0.0),
    spacecraft=design.Spacecraft(mass_kg=1000, thrust_mn=300, isp_s=1600),
    operations=design.Operations(eclipses="thrust"),  # the default coasts in the shadow
)
transfer = design.fastest(case)

print(transfer.summary())
print(f"{transfer.duration_days:.2f} days, {transfer.delta_v_m_s:.2f} m/s")
assert transfer.converged and transfer.met

h = transfer.history  # numpy arrays at the collocation's points
print(f"i from {h.inclination_deg[0]:.2f} to {h.inclination_deg[-1]:.2f} deg")

last = transfer.solves[-1]  # the solver's log: each solve's iterations
print(design.Iteration.HEADING)
print("\n".join(row.line() for row in last.iterations))
d = transfer.diagnosis  # what holds the last solve back, at its last point
assert not d.violated and d.rank == d.constraints
print(d.priced[0]["name"], d.priced[0]["price"])  # the most expensive target

transfer.write(output / "gto-geo")  # report.html, transfer.json, history.csv, law.csv
```

A circle is `design.Orbit.circular(altitude_km=500, inclination_deg=53, node_deg=30)`, and a
circular target `design.Target.circular(altitude_km=1000, inclination_deg=53.5)`; between two
circles the transfer also has Edelbaum's Δv (`transfer.edelbaum_delta_v_m_s`), which the optimum
beats.
`design.read_case(path)` reads a case file into the same `Case`. Every type is a frozen dataclass:
`dataclasses.replace(case, spacecraft=...)` makes another case (`sweeps-and-budgets.md` has the
sweeps).

With coasts, the thrust's profile over a revolution comes with the transfer:

```python
import dataclasses

from luneor import design

coasting = dataclasses.replace(
    design.read_case("cases/gto-geo.yaml"),
    operations=design.Operations(thrust_fraction=0.8, coasts="effectivity", eclipses="thrust"),
    flight=None,  # the design alone
)
t = design.fastest(coasting)
print(t.summary())
print(t.thrust.arcs)  # the arcs a revolution at the start, the middle and the end
assert t.converged and t.met
```

## The law flown

The design is made on averaged dynamics. With a `flight` section the tool also flies the law in a
model of the forces, from the start orbit to the end of the transfer, and reports what that
reaches:

```yaml
flight:
  model: j2
  epoch: 2027-01-01T00:00:00 TDB
  true_longitude: 0 deg
```

```
flown in point mass and J2 with the Earth's shadow (built in): 114 revolutions; the last against
the design a +2438.2 m, e +4.83e-04, i +7.81e-03 deg; the orbit reached against the target
a +104967.5 m, e +1.57e-03, i +8.59e-03 deg; the engine off in the shadow by its own switch, on
96.6% of the time
```

- **The start:** the osculating state whose mean elements are the case's start, at the true
  longitude given. Mean elements are averages of the osculating elements over a revolution either
  side, computed by propagating the model (no theory: any eccentricity, any inclination, the
  model's own forces). The osculating state comes from them by a fixed-point iteration, three or
  four rounds. The report gives that state; `transfer.json` has it in ICRF.
- **The flight:** the law's thrust on throughout, its direction from the osculating orbit, in the
  axes of the Earth's equator at the start (ICRF's for the built-in J2, whose pole is ICRF's z).
- **Flight − design:** the flight's mean elements at each revolution against the design's. This
  is what the averaged dynamics leave out: the example ends 2.4 km off a 17768 km raise on J2; in
  the full model the Sun and the Moon move it by tens of km and a tenth of a degree.
- **The orbit reached:** the mean elements of the orbit coasting after the thrust stops, against
  the target and against the design's end. They also carry the thrust's own short-period terms
  at the point where it stops, which the averaged design does not place. At GEO, 300 mN on a tonne
  swings `a` by up to about 130 km within a revolution, and the example reaches GEO 105 km high.
  Starting the thrust has the same effect, smaller (tangential thrust's forced eccentricity).
  Solving the transfer again in the full dynamics (below) closes this.

**The full model:** `models/full.yaml` has the forces of lunorbit's precise orbit determination:
- EIGEN-5C to 70 × 70;
- the Moon and the Sun;
- drag in an exponential atmosphere;
- the Sun's radiation pressure with the Earth's shadow;
- solid tides.

Its data are public. DE432s comes with the package; the others (the IERS tables, the Earth's
orientation, EIGEN-5C) are fetched from their publishers into `data/`, by `luneor init` in a
workspace, or in a checkout by:

```bash
python3 scripts/fetch_data.py             # again with --refresh for a newer EOP file
```

Then set `model: ../models/full.yaml` in the case (the path is relative to the case file). The tool
sets the model's span to the flight, and its spacecraft mass to the case's. The drag and
radiation areas and coefficients in the file are placeholders: copy the file and set your
spacecraft's. For the design to expect what the flight meets, give the case's `forces` the same
drag (`drag: cd: 1, area: 10 m^2` for the file as it is) and `j3: true`: lunorbit averages both over
each revolution (spec 0028 revision 22). Against a flight in the zonal field with the same drag,
five days at 500 km, the averaged decay is within 0.6 % and the eccentricity within 4e-7. The Earth's orientation file reaches about a year past its download: a later flight
needs a newer one.

From Python, `flown.fly` flies a designed transfer where its case's `flight` says:

```python
from luneor import design, flown

case = design.read_case("cases/gto-geo.yaml")  # its flight: the built-in J2, with the shadow
transfer = design.fastest(case)
result = flown.fly(transfer)

print(result.summary())
a, e, i = result.last()  # the flight against the design at the last revolution: m, -, deg
assert abs(a) < 1e-3 * 17768e3  # within a thousandth of the raise
print(result.reached_minus_target())

transfer.write(output / "gto-geo-flown", flown=result)  # adds flight.csv and the report's section
```

## Solved again in the full dynamics

The law flown shows what the averaging leaves out; `flight.resolve` asks for the transfer the
flight's model wants. The design is the first guess of a multiple shooting in that model (lunorbit
spec 0030): the unknowns are the law's nodes, the
duration and each segment end's state, the segments are flown by the integrator with the thrust's
arcs exact, and the arrival's coasting mean meets the target. A real gravity field moves the
design's arrival off the target (one raise in a 20 x 20 field: a mean eccentricity of 0.0030 for
0.0016), so the target is approached in `stages` from there, each stage solved for the target
alone, then the fastest from the last one. A start node the design chose is free again, and so is
an argument of perigee it took as 0° (from a circle every perigee costs the averaged design the
same; in a real field, J3's frozen eccentricity among it, they do not).

```yaml
flight:
  model: models/full.yaml
  resolve:
    segment: 1 d
    stages: 8
    time_limit: 30 min
```

The summary, the report's section and `transfer.json`'s `resolved` give the verdict, the duration
and the propellant against the design's, how far each law node turned from the design's, the
stages and the arrival; `resolved_iterations.csv` the solver's log. For now the shooting takes the fastest transfer at the case's thrust
fraction, the coasts at the nodes, a target without ranges and no path constraints or Sun
exclusion; another case is refused before anything is solved again. Its solver is LUNOPT's
limited-memory BFGS: it meets the target in a few iterations a stage and may end "feasible, not
optimal" on the last minutes of the duration (lunorbit spec 0030, open question 9). A small raise
on J2 (500 km to 560 km, four days) takes seconds; a raise of months in a 20 x 20 model tens of minutes (an
iteration about 3 s on four threads).

With `operations.eclipses: coast` the engine is off where less than
half the Sun's disc is seen, an exact switch: the flight's model must have the Earth's shadow (the
built-in `j2` has it), and the summary says the share of the time the engine is on. A thrust
fraction below 100 % with eclipses is the share of the time in the light in the design and of the
revolution in the shooting, so the shooting has the engine on less and arrives later than its
design. A law that coasts in the shadow alone (eclipses as coasts, the thrust fraction 100 %) is
flown with the engine's own switch too, so the flight's mass is what the engine burns in the light;
with a fraction below 100 % the flight keeps the design's switch and its mass the design's.

## About the Moon

`body: moon` designs a transfer about the Moon. The Moon's gm, radius, J2 and J3 are the flight's:
`flight.model` is a universe document with dynamics about the Moon and their gravity field
(GL1800F in `models/moon.yaml`, whose public data `luneor init` fetches), and `flight.dynamics`
names them where the universe has several. The radius is the field's reference radius (GL1800F's
1738 km), which the altitudes are above. The transfer's frame is the Moon's equator at the start
(the pole of the field's principal axes, x ICRF's x turned onto that equator), the design's and
the flight's alike. `forces.sun` and `forces.earth` add the Sun's and the Earth's pull, averaged
over each revolution at their places by lunorbit's low-precision series; with `eclipses: coast`
the engine is off in the Moon's shadow. A target below the start is a spiral down.

The averaged design holds where the engine is a small share of the Moon's gravity: switched on,
the thrust leaves the orbit an eccentricity of about 2F/(mg), which the average does not hold and
which the Earth's pull then grows on an inclined orbit. A design whose start has more than 0.005
of it at its apolune says so in its notes. `flight.resolve` solves the design again in the
flight's model, which takes this out, with the field beyond J3 and the Earth's motion over a
revolution.

## The results

| File | What it holds |
|---|---|
| `report.html` | the report: the numbers, the case, the solve, charts of the mean elements and the mass in time, the thrust law (chart and table) |
| `transfer.json` | the case, the numbers (duration, Δv, propellant, revolutions, Edelbaum's Δv), the solver's report, the accuracy, the law, the end state; and the provenance: this package's and lunorbit's versions, the case file and its SHA-256 |
| `history.csv` | `t_days, a_km, e, inclination_deg, node_deg, argument_of_perigee_deg, perigee_altitude_km, apogee_altitude_km, mass_kg` at the collocation's points (the node empty where the orbit is equatorial, the argument of perigee also where it is circular) |
| `law.csv` | `t_days` and the unit costates `lambda_lnp, lambda_f, lambda_g, lambda_h, lambda_k` at the nodes |
| `iterations.csv` | the solver's log: `solve` (which of the design's solves), `iteration`, `value` (the objective in the case's terms: days, or the final mass in kg), `objective`, `infeasibility`, `stationarity`, `step`, `alpha`, `taken` (`f` or `h`), `regularisation`, `hessian` (1: evaluated anew), `evaluations`, `seconds`, `mode` (`restoration`, `fallback` or empty); `transfer.json`'s `solver` has each solve's label and outcome (`stop`: `converged`, `feasible`, `time`, `iterations`, `stalled` or `infeasible`) and the last one's `diagnosis` |
| `attitude.json`, `attitude.csv` | with an `attitude` section: each kept point's day, elements, mean power, the largest rate and acceleration, +Z's angle from the law, and with `profile` its solve's record (`stop`, `iterations`, `evaluations`, `seconds`, the answer's `infeasibility`, the last `stationarity`); the JSON (the GUI's attitude view) also each revolution's yaw flown against yaw steering's, rates, accelerations, power, positions and body axes at its points; `transfer.json`'s `attitude` the summary |
| `attitude_iterations.csv` | with `attitude.option: profile`: each point's solve's log, `point` (its place among the kept points, from 0), `index` (the design point), then `iteration` to `mode` as in `iterations.csv` (the objective the power lost over the revolution) |
| `flight.csv` | with the law flown: `t_days, a_flown_km, a_designed_km, e_flown, e_designed, inclination_flown_deg, inclination_designed_deg, mass_kg` at each revolution of the flight; `transfer.json` then has `flight` (the model, the frame, the start's osculating state, the orbit reached, its differences from the target and the design's end) |
| `resolved_iterations.csv` | with `flight.resolve`: the multiple shooting's log, `iteration, objective, infeasibility, stationarity, step, alpha, taken, evaluations, seconds`; `transfer.json` then has `resolved` (the settings, the verdict, the duration and propellant against the design's, the stages, the arrival, the law's nodes and the design's) |

## How it works

- **The dynamics** are averaged over each revolution: the rates of the mean equinoctial elements
  (Gauss's equations) under the thrust, integrated over the orbit by 64 points (256 with coasts),
  with J2's secular rates. With a thrust fraction below one, a switch over the revolution turns the
  thrust off where the points score least (cos² of the argument of latitude for `nodes`, the law's
  effectivity for `effectivity`), its threshold set so that the thrust is on for the fraction of
  the revolution's time (lunorbit spec 0028 (30) to (35)).
- **The thrust law** points along the primer vector of five costates, given at nodes uniform in
  time and linear between them; on each orbit the direction varies with the position, which is why
  the optimum beats Edelbaum's constant-yaw transfer. The law is part of the answer: it is what the
  commanded weeks will follow.
- **The transcription** is Hermite–Simpson collocation of the averaged state on a mesh (fourth
  order), solved for the least time by lunorbit's sparse SQP (an exact Hessian, an interior point on the
  bounds, a trust region). The method and its tests are lunorbit's spec 0028, increment 4.
- **The mesh** is chosen from the duration the expected Δv suggests (Edelbaum's for a and i, with
  about 0.65 v Δe for the eccentricity; about two days an interval, at least four per node
  interval). Then the law is flown by an adaptive integrator and compared with
  the collocation's end; if they differ by more than the mesh tolerances (100 m in a, 1e-5 in e,
  0.001° in i: far below what the averaged model misses by against a flight in a full model), the
  mesh is doubled (up to three times), the finer solve starting from the coarser one's law. The
  report's "Accuracy" row is that comparison. The error falls sixteenfold a doubling: a 139-day
  transfer on 72 intervals is 15 s and 0.04 g from its limit.
- **The revolutions** are the Keplerian mean motion integrated over the transfer.

## Limits, for now

- The design is the planning answer, on averaged dynamics: the law flown and the transfer solved
  again in the flight's model show what the average leaves out (for GTO to GEO, the Sun and the Moon
  most). Thrust-free windows at given times (a station pass in the schedule) are not there.
- The law flown ends where the design ends: where in the last revolution the thrust stops is not
  chosen (above); the transfer solved again chooses it.
- Solving again in the full dynamics takes the fastest transfer at the case's thrust fraction, the
  coasts at the nodes, a target without ranges and no path constraints or Sun exclusion (above).
- Path constraints on the mean elements, and the Sun's line (above); none on the law's turn rate.
- Orbits about the Earth or the Moon; about the Moon the start where the engine is a small
  share of the gravity (above).
- `converged` false means the solver stopped before the optimality test: the transfer reaches the
  target (if `met`) but is not proven an optimum. The command line exits with 3 and the report says
  so.
- Linux on x86_64 and Python 3.12 or later, as lunorbit's wheel.
