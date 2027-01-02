# Sweeps and budgets

Two commands use [the design of a transfer](design.md):

- `luneor sweep` designs one case for many values, for example of the thrust, the mass or the target orbit.
- `luneor budget` calculates the propellant and the duration of a mission, line by line with margins.

## Design many cases with a sweep

The example `cases/gto-geo-sweep.yaml` designs the transfer from a GTO to GEO for five values of the thrust and three
values of the specific impulse:

```bash
luneor sweep cases/gto-geo-sweep.yaml
```

```
GTO to GEO over thrust and specific impulse: 15 of 15 points converged and reached the target.
The duration is 59.51 to 121.86 days.
The propellant is 115.651 to 147.092 kg.
The sweep took 38.8 s on 15 processes.
results: results/gto-geo-sweep/ (report.html, sweep.json, sweep.csv)
```

The report contains a table of all the points, and a chart for each output. The horizontal axis is the first variable,
and there is one line for each value of the other variables.

The example shows these properties of low-thrust transfers:

- The Δv almost does not depend on the thrust. It is 2169 m/s to 2184 m/s.
- The duration is inversely proportional to the thrust: 121 days for 200 mN and 60 days for 400 mN.
- The propellant depends mainly on the specific impulse: 146 kg for 1400 s, 129 kg for 1600 s and 116 kg for 1800 s.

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

| Key | Meaning |
|---|---|
| `design` | The design case: the path of its file, relative to the sweep file. You can also write the full case here. |
| `variables` | The keys that change, with their values |
| `fly` | `true` propagates the thrust law of each point in the `flight` of the design case. The default is `false`. |
| `processes` | The number of parallel processes. With the default 0, luneor uses 80 % of the CPU cores, with a maximum of one process for each point. |
| `details` | `true` also writes the full results of each point, to the folders `points/000/`, `points/001/` and so on. The default is `false`. |

[The reference](../reference/sweep.md) lists all the keys.

**The variables.** Each `key` is a key of the design case, with dots between its parts: `spacecraft.mass`,
`target.altitude` or `flight.epoch`. Give its values in one of two ways:

- `values` is a list of values.
- `from`, `to` and `count` give values with equal distances. The values have the unit of `from`. For epochs, use a
  time scale without leap seconds: TDB, TT, TAI or GPS.

**The points.** luneor designs each combination of the values. The values of the last variable change first. luneor
examines all the cases before the first design. If a case has an error, the message names its point.

**The keys of the flight.** If a variable is a key of `flight`, you must set `fly: true`.

**The processes.** To use fewer CPU cores, set the environment variable `LUNEOR_CORES`, or use the option
`--processes`. The number of processes does not change the results.

### If a point fails

If a design does not converge, does not reach its target or fails, the table gives the reason. The charts do not show
this point. luneor writes the results of all the other points.

The exit status is then 3, or 2 if a calculation failed.

### Make a sweep in Python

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

`sweeps.read_sweep(path)` reads a sweep file into a `Sweep`. With more than one process, Python starts your script
again in each process. Put the call of `sweeps.run` below `if __name__ == "__main__":`.

## Calculate the propellant of a mission with a budget

The example `cases/gto-geo-budget.yaml` calculates the propellant to load for the transfer from a GTO to GEO:

```bash
luneor budget cases/gto-geo-budget.yaml
```

```
GTO to GEO, the propellant budget: 144.774 kg of propellant to load.
It contains 141.879 kg for the lines of the budget, 0.000 kg for the system margin and 2.895 kg for the residual.
The Δv is 2400.8 m/s, in 81.0 days.
The load fits in the tank (150 kg).
results: results/gto-geo-budget/ (report.html, budget.json, budget.csv, transfer/)
```

The folder `transfer/` contains the full results of the design.

### The budget file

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

The budget has these lines, in the sequence of the mission:

| Section | Line | Its value |
|---|---|---|
| `hold` | The time on the start orbit before the transfer, for example to test the spacecraft | A `delta_v`, or the Δv that compensates the drag. luneor can calculate this Δv with a model. |
| `transfer` | The transfer | luneor designs the transfer with the mass after the hold, for the objective of the design case |
| `navigation` | The propellant to correct the errors of the orbit | A `delta_v`, a `propellant` mass, or `of_transfer`: a percentage of the Δv of the transfer |
| `lines` | Other lines, for example the station acquisition, the collision avoidance or the disposal | A `delta_v` or a `propellant` mass for each |

Only `design` is necessary. [The reference](../reference/budget.md) lists all the keys.

### How luneor calculates the load

1. It adds the `margin` of each line to the Δv or to the propellant of the line.
2. It calculates the propellant of each line from the Δv with the rocket equation. The mass is the mass at the start
   of the line.
3. It adds the propellant of all lines, and then the margin `margins.system`.
4. It divides the sum by one minus `margins.residual`. The residual is the part of the propellant that the tank cannot
   deliver.
5. If you give `tank.capacity`, it compares the load with the capacity.

**A margin that you do not give is 0.** Write each margin as a percentage with its sign: `5 %`. The example uses these
margins from the margin philosophy of ESA for science assessment studies (SRE-PA/2011.097, issue 1, revision 3, 2012):

- 5 % on the Δv of a calculated manoeuvre
- a further 5 % of the Δv for the navigation with electric propulsion
- 2 % of the propellant as the residual.

For a hold, the same document uses 100 % on the orbit maintenance.

### A hold before the transfer

If you know the Δv of the hold, give it as `delta_v`. If not, luneor can calculate the Δv that compensates the drag,
with a model that contains a drag force:

```yaml
hold:
  epoch: 2027-01-01T00:00:00 TDB
  duration: 30 d
  model: ../models/full.yaml
  area: 1 m^2
  drag_coefficient: 2.2
  margin: 100 %
```

luneor propagates the start orbit in the model for the duration of the hold. Then it calculates the decrease Δa of the
mean semi-major axis. The Δv of a tangential thrust that corrects it is v Δa / 2a.

- This calculation is possible only if the eccentricity of the start orbit is 0.01 or less. For a more eccentric
  orbit, for example a GTO, give `delta_v`.
- `area` and `drag_coefficient` replace the values in the model file. The report shows the values that luneor used.
- The atmosphere of `models/full.yaml` does not change with the solar activity, so the `epoch` has almost no effect on
  the drag. If the epoch is important, use a model with the atmosphere NRLMSISE-00 and a space weather file.
- The public data of the model must be available. Get them with `luneor init`, or with `python3 scripts/fetch_data.py`
  in a copy of the repository.

### The exit status

The exit status is 3 if the transfer did not converge or does not reach its target. It is also 3 if the load is more
than the capacity of the tank. luneor writes the results in the two cases.

### Calculate a budget in Python

```python
from luneor import budgets, design

case = budgets.BudgetCase(
    design=design.read_case("cases/gto-geo.yaml"),
    hold=budgets.Hold(7.0, delta_v_m_s=1.5, margin=1.0),  # 7 days, with a given Δv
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

`budgets.read_budget(path)` reads a budget file into a `BudgetCase`. `budgets.hold_drag(case, hold)` calculates only
the drag of a hold.
