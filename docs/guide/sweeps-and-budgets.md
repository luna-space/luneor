# Sweeps and budgets

Two tools on top of the design tool (`design.md`):
- a **sweep** solves one design case over a grid of its values: the thrust, the mass, the target,
  the epoch of the flight;
- a **budget** lists what a mission spends, the propellant and the days, line by line with its
  margins.

## A sweep

```bash
luneor sweep cases/gto-geo-sweep.yaml
```

```
GTO to GEO over thrust and specific impulse: 15 points, 15 converged with the target met; duration
59.51 to 121.86 days, propellant 115.651 to 147.092 kg; 38.8 s on 15 processes
results: results/gto-geo-sweep/ (report.html, sweep.json, sweep.csv)
```

The report draws each output against the first variable, a line for each value of the others.
The example shows the low-thrust limit:
- the Δv hardly depends on the thrust: 2169 to 2184 m/s from 200 to 400 mN;
- the duration goes as the thrust's inverse: 121 days at 200 mN, 60 at 400 mN;
- the propellant depends on the specific impulse almost alone: 146, 129 and 116 kg at 1400, 1600
  and 1800 s.

### The sweep file

```yaml
kind: sweep
name: GTO to GEO over thrust and specific impulse
design: gto-geo.yaml
variables:
  - key: spacecraft.thrust
    from: 200 mN
    to: 400 mN
    count: 5
  - key: spacecraft.specific_impulse
    values:
      - 1400 s
      - 1600 s
      - 1800 s
```

- **`design`:** a design case file, relative to the sweep's, or a design case written in place as
  a mapping.
- **The variables:** each `key` is a key of the design case file as written, dotted, such as
  `spacecraft.mass`, `target.altitude`, `target.inclination` or `flight.epoch`. Its `values` are
  listed, or spaced evenly by `from`, `to` and `count`.
  - Numbers are spaced in the unit of `from`.
  - Epochs are spaced only in a time scale without leap seconds (TDB, TT, TAI, GPS).
- **The grid:** every combination of the values, the first variable varying slowest. Every point's
  case is read and checked before any is solved. An error names the point
  (`point 3 (spacecraft.thrust 300 kg): …`).
- **`fly: true`:** flies each point's law where the design case's `flight` says
  (`docs/guide/design.md`). A sweep over `flight.*` without it is refused: every point would be the
  same design.
- **`processes`:** 0, the default, means one process per core, at most one per point; the cores are
  shared among the processes. The answers do not depend on it: a sweep in 15 processes is bit for
  bit the same as in one.
- **`details: true`:** also writes each point's own results (the design tool's directory) to
  `points/<index>/`.

A point that does not converge, misses its target or fails outright is recorded in the table with
the reason, and left out of the charts. The command exits 3 or 2 in those cases, and the other
points' results are written all the same.

### In Python

```python
from luneor import cases, sweeps

base = cases.load("cases/gto-geo.yaml")
variables = [sweeps.Variable.of("spacecraft.thrust", sweeps.spaced("200 mN", "400 mN", 3))]
sweep = sweeps.Sweep(
    "GTO to GEO over thrust", tuple(variables), tuple(sweeps.grid(base, variables))
)
result = sweeps.run(sweep, processes=1)
print(result.summary())
for o in result.outcomes:
    print(o.values[0], f"{o.duration_days:.2f} days, Δv {o.delta_v_m_s:.3f} m/s")
result.write(output / "gto-geo-thrust")  # report.html, sweep.json, sweep.csv
```

`sweeps.read_sweep(path)` reads a sweep file into the same `Sweep`.

## A budget

```bash
luneor budget cases/gto-geo-budget.yaml
```

```
GTO to GEO, the propellant budget: load 144.774 kg of propellant (the lines 141.879 kg, system
margin 0.000 kg, residual 2.895 kg), Δv 2400.8 m/s, 81.0 days; within the tank's 150 kg
results: results/gto-geo-budget/ (report.html, budget.json, budget.csv, transfer/)
```

The lines come in the order the mission spends them:

| Line | What it is |
|---|---|
| `hold` | The days at the start orbit before the raising, such as commissioning: the drag made up. Computed by propagation in a model file (the mean semi-major axis lost, restored by tangential thrust: v Δa / 2a), or given as a `delta_v` |
| `transfer` | The design tool's fastest transfer, designed from the mass after the hold |
| `navigation` | What the dispersions add at the chosen percentile: a `delta_v`, a `propellant`, or `of_transfer`, a percentage of the transfer's Δv. The analyst's figure. |
| `lines` | The analyst's further lines (station acquisition, collision avoidance, disposal), each a `delta_v` or a `propellant` |

- **Each line's margin:** each line has its own `margin`, a percentage written with its sign
  (`5 %`).
- **Propellant:** a Δv with its margin becomes propellant by the rocket equation from the mass at
  the line's start.
- **The load:** the lines with the `system` margin, over one minus the `residual` (the part the tank
  cannot deliver). It is checked against the tank's `capacity` where one is given.
- **No margin is assumed.** A margin the file does not state is zero. The example budget takes
  ESA's margin philosophy for science assessment studies as its example: 5 % on a calculated
  manoeuvre, an extra 5 % of Δv for navigation with electric propulsion, 2 % residual (and, for a
  hold, 100 % on orbit maintenance).

```yaml
kind: budget
name: GTO to GEO, the propellant budget
design: gto-geo.yaml
transfer:
  margin: 5 %
navigation:
  of_transfer: 5 %
lines:
  - name: Station acquisition
    delta_v: 10 m/s
    margin: 5 %
margins:
  residual: 2 %
tank:
  capacity: 150 kg
```

A hold before the transfer is a section of its own, its Δv given or its drag computed in a model
file:

```yaml
hold:
  epoch: 2027-01-01T00:00:00 TDB
  duration: 30 d
  model: ../models/full.yaml
  area: 1 m^2
  drag_coefficient: 2.2
  margin: 100 %
```

The hold's drag is the model file's.
- **`area` and `drag_coefficient`** set the spacecraft's, in place of the file's placeholders;
  the report states the area, the coefficient and the mass it flew.
- **The atmosphere:** `models/full.yaml` has an exponential one, with no solar cycle, so there its
  `epoch` changes nothing. A model with NRLMSISE-00 and a space weather file makes the drag the
  epoch's.
- **Data:** the model's public data must be there first: `luneor init` fetches them into a
  workspace, `python3 scripts/fetch_data.py` into a checkout.

The command exits 3 where the transfer is not an optimum reaching its target, or where the load
exceeds the tank; the results are written all the same.

### In Python

```python
from luneor import budgets, design

case = budgets.BudgetCase(
    design=design.read_case("cases/gto-geo.yaml"),
    hold=budgets.Hold(7.0, delta_v_m_s=1.5, margin=1.0),  # a hold given, not computed
    transfer_margin=0.05,
    navigation=budgets.Navigation(of_transfer=0.05),
    lines=(budgets.Given("Station acquisition", delta_v_m_s=10.0, margin=0.05),),
    residual=0.02,
    tank_kg=150.0,
    name="GTO to GEO, the propellant budget",
)
budget = budgets.Budget.of(case)
print(budget.summary())
for line in budget.lines:
    print(f"{line.name}: {line.propellant_kg:.4f} kg")
budget.write(output / "gto-geo-budget")  # report.html, budget.json, budget.csv, transfer/
```

`budgets.read_budget(path)` reads a budget file into the same `BudgetCase`. `budgets.hold_drag(case,
hold)` computes a hold's drag alone.
