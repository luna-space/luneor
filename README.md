# luneor

Low-thrust transfers of many revolutions, designed in about a second: electric orbit raising from a
launcher's orbit to an operational one, a GTO to GEO, a plane change, a spiral down about the Moon.
luneor ("luna electric orbit raising") is Luna Space's design tool for them, a Python package and a
command line on lunorbit, Luna Space's flight dynamics library, which holds the mathematics.

- **The design.** The transfer between two orbits, circular or eccentric, about the Earth or the
  Moon, at the least time or at the least propellant for a given time: its duration, Δv and
  propellant, the orbit's evolution and the thrust law that flies it. Averaged dynamics (J2, J3,
  drag, the Sun and the Moon), collocation with exact derivatives, solved by
  [LUNOPT](https://github.com/luna-space/lunopt)'s sparse SQP.
- **Operations in the design.** The thrust on for a share of each revolution, the engine off in
  eclipses, the thrust's line kept off the Sun's, path constraints on the orbit along the way, a
  target plane that drifts with J2, ends that are given, free or in a range.
- **Flown.** The law flown in a model's full dynamics (a gravity field, drag, radiation pressure,
  third bodies), and the transfer solved again there by multiple shooting.
- **The attitude.** The body's attitude along the transfer within its rate and acceleration limits,
  after the design or together with it.
- **Sweeps and budgets.** A case over a grid of its values; the propellant and the time line by
  line with their margins.
- **Files in, files out.** A case is a YAML file whose values carry their units, checked whole as it
  is read; the results are JSON, CSV and a report that reads offline.

```bash
luneor init work && cd work        # the example case, the models and their public data
luneor design cases/gto-geo.yaml   # a geostationary satellite raising itself from its transfer orbit
```

```
GTO to GEO: 81.026 days, Δv 2173.018 m/s, propellant 129.329 kg, 115.3 revolutions; the engine off
in eclipses; a 24396.1 -> 42164.1 km, e 0.7283 -> 0.0000, i 6.000 -> 0.000 deg; converged in 11
iterations on 45 intervals
flown in point mass and J2 with the Earth's shadow (built in): 114 revolutions; the last against
the design a +2438.2 m, e +4.83e-04, i +7.81e-03 deg; the orbit reached against the target
a +104967.5 m, e +1.57e-03, i +8.59e-03 deg; the engine off in the shadow by its own switch, on
96.6% of the time
results: results/gto-geo/ (report.html, transfer.json, history.csv, law.csv, iterations.csv,
thrust.csv, flight.csv)
```

The same design from Python:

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

## Install

Python 3.12 or later on Linux x86_64 (glibc 2.34 or later), as lunorbit's wheel.

```bash
uv tool install luneor                    # or: pip install luneor, in a venv
```

lunorbit comes with it, from PyPI. Its wheel is the build with CUDA 13: the collocation's points can
be computed on a GPU (`settings.device: gpu` in a case) where the machine has an NVIDIA driver for
CUDA 13 (580 or later), and everything runs on the processor's threads where it has none.

## Use

```bash
luneor --version                          # this package's and lunorbit's versions
luneor init [DIR]                         # a workspace: the example case, the models, their public data
luneor check CASE...                      # reads case files and reports what is wrong in them
luneor design cases/gto-geo.yaml          # a transfer, its report in results/gto-geo/
luneor sweep cases/gto-geo-sweep.yaml     # the design over a grid of its values
luneor budget cases/gto-geo-budget.yaml   # the propellant and the time, line by line
luneor schema design -o design.schema.json   # a kind's JSON Schema, for an editor's checks
```

The guide is in [docs/guide/](https://github.com/luna-space/luneor/tree/main/docs/guide):
[getting started](https://github.com/luna-space/luneor/blob/main/docs/guide/getting-started.md),
[designing a transfer](https://github.com/luna-space/luneor/blob/main/docs/guide/design.md) (the case
file key by key, the law flown, the transfer solved again, the attitude, about the Moon, how it works
and its limits) and
[sweeps and budgets](https://github.com/luna-space/luneor/blob/main/docs/guide/sweeps-and-budgets.md).

## In a checkout

```bash
bash scripts/check.sh                     # the gate: makes .venv, then the licence notices, ruff and the tests
python3 scripts/fetch_data.py             # the models' other public data into data/ (the tests in the full model and about the Moon need them)
bash scripts/build_wheel.sh               # the wheel, checked in a fresh venv
```

## Licence

luneor is under the [Mozilla Public License 2.0](https://github.com/luna-space/luneor/blob/main/LICENSE).
What it uses, the ephemeris that comes with it (JPL's DE432s, as NAIF distributes it) and the public
data its example models name are in
[THIRD_PARTY_NOTICES.md](https://github.com/luna-space/luneor/blob/main/THIRD_PARTY_NOTICES.md).
Contributions: [CONTRIBUTING.md](https://github.com/luna-space/luneor/blob/main/CONTRIBUTING.md).
Security: [SECURITY.md](https://github.com/luna-space/luneor/blob/main/SECURITY.md).

Copyright Luna Space Ltd.
