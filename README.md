# luneor

luneor designs low-thrust transfers between two orbits. Such a transfer has many revolutions, and the spacecraft uses
an electric engine. For example, luneor can design these transfers:

- from a GTO to GEO
- between two orbits with different planes
- a spiral down to a low orbit about the Moon.

A design usually takes about one second.

luneor is a command line and a Python package. The name means "luna electric orbit raising". It uses
[lunorbit](https://github.com/luna-space/lunorbit), our flight dynamics library, for all calculations.

Documentation: [luneor.readthedocs.io](https://luneor.readthedocs.io)

## Features

- **Design a transfer.** luneor finds the transfer with the least time, or with the least propellant for a given
  duration. The two orbits can be circular or eccentric, about the Earth or the Moon. The result is the duration, the
  Δv, the propellant, the history of the orbit and the thrust law.
- **Include the operations.** The engine can be off for a part of each revolution and in eclipses. You can keep the
  thrust away from the direction of the Sun, and set limits for the orbit during the transfer. A value of the two
  orbits can be given, free or in a range.
- **Propagate the thrust law.** luneor propagates the spacecraft with the thrust law in a complete model. The model
  can include the gravity field, drag, solar radiation pressure, the Sun and the Moon. luneor can also solve the
  transfer again in this model.
- **Calculate the attitude.** luneor finds an attitude that follows the thrust law within the limits of the spacecraft
  for the turn rate and the angular acceleration.
- **Compare designs.** A sweep solves one case for many values. A budget lists the propellant and the time of each
  part of the mission, with margins.
- **Use files.** A case is a YAML file, and its values have units. The results are JSON files, CSV files and an HTML
  report.

luneor uses averaged dynamics, which describe the mean change of the orbit during each revolution. They include J2,
J3, drag, the Sun and the Moon. A collocation method with exact derivatives makes an optimisation problem from them.
[LUNOPT](https://github.com/luna-space/lunopt), our sparse SQP solver, solves this problem.

## Example

The example case is a geostationary satellite. It raises itself from its transfer orbit with its electric engine:

```bash
luneor init work && cd work        # make a folder with the example case, the models and their data
luneor design cases/gto-geo.yaml   # design the transfer
```

```
GTO to GEO: 81.026 days, Δv 2173.018 m/s, propellant 129.329 kg, 115.3 revolutions.
Start orbit: a 24396.1 km, e 0.7283, i 6.000 deg.
End orbit: a 42164.1 km, e 0.0000, i 0.000 deg.
The engine is off in eclipses.
The solver converged in 11 iterations on 45 intervals.

Propagation in point mass and J2 with the Earth's shadow (built in): 114 revolutions.
The last revolution minus the design: a +2438.2 m, e +4.83e-04, i +7.81e-03 deg.
The end orbit minus the target: a +104967.5 m, e +1.57e-03, i +8.59e-03 deg.
The engine is off in the shadow. It is on for 96.6% of the time.
results: results/gto-geo/ (report.html, transfer.json, history.csv, law.csv, iterations.csv,
thrust.csv, flight.csv)
```

The same design in Python:

```python
from luneor import design

case = design.Case(
    name="GTO to GEO",
    start=design.Orbit.from_altitudes(250, 35786, inclination_deg=6, argument_of_perigee_deg=178),
    target=design.Target(a_km=42164.137, inclination_deg=0.0),
    spacecraft=design.Spacecraft(mass_kg=1000, thrust_mn=300, isp_s=1600),
)
transfer = design.solve(case)
print(transfer.summary())
```

## Install luneor

You must have Linux on x86-64 (glibc 2.34 or later) and Python 3.12 or later.

```bash
uv tool install luneor                    # the command line
pip install luneor                        # the command line and the Python package, in a virtual environment
```

This also installs lunorbit. luneor can use an NVIDIA GPU for a part of the calculation. For this, you must have a
driver for CUDA 13 (version 580 or later), and `settings.device: gpu` in the case file. luneor does not need a GPU.

## Commands

```bash
luneor --version                          # show the versions of luneor and lunorbit
luneor init [DIR]                         # make a folder with the example case, the models and their data
luneor check CASE...                      # read case files, and show their errors
luneor design cases/gto-geo.yaml          # design a transfer
luneor sweep cases/gto-geo-sweep.yaml     # design a transfer for many values
luneor budget cases/gto-geo-budget.yaml   # calculate the propellant and the time of each part of the mission
luneor schema design -o design.schema.json   # write the JSON Schema of a case file for your editor
```

## Documentation

| Page | Content |
|---|---|
| [Getting started](https://github.com/luna-space/luneor/blob/main/docs/guide/getting-started.md) | Install luneor, get the data, write a case file, read the results |
| [Design a transfer](https://github.com/luna-space/luneor/blob/main/docs/guide/design.md) | The case file, the propagation, the attitude, transfers about the Moon, the method and its limits |
| [Sweeps and budgets](https://github.com/luna-space/luneor/blob/main/docs/guide/sweeps-and-budgets.md) | Many designs in one command, and the budget of a mission |
| [Reference](https://github.com/luna-space/luneor/blob/main/docs/reference/README.md) | All keys of the case files, and all options of the commands |
| [Python interface](https://github.com/luna-space/luneor/blob/main/docs/api/README.md) | The Python classes and functions |

## Build and test

```bash
bash scripts/check.sh                     # make .venv, then check the licence notices, the style and the tests
python3 scripts/fetch_data.py             # get the other public data of the models, which some tests need
bash scripts/build_wheel.sh               # build the wheel, and test it in a new environment
```

## Licence

luneor has the [Mozilla Public License 2.0](https://github.com/luna-space/luneor/blob/main/LICENSE).
[THIRD_PARTY_NOTICES.md](https://github.com/luna-space/luneor/blob/main/THIRD_PARTY_NOTICES.md) lists the software and
the data of other organisations that luneor uses. One of them is the ephemeris DE432s from JPL, which is in the
package.

Read [CONTRIBUTING.md](https://github.com/luna-space/luneor/blob/main/CONTRIBUTING.md) before you contribute. To
report a security problem, read [SECURITY.md](https://github.com/luna-space/luneor/blob/main/SECURITY.md).

Copyright Luna Space Ltd.
