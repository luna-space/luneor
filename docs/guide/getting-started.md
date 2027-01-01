# Getting started

luneor runs on Python 3.12 or later on Linux (x86_64), on lunorbit's wheel, which comes with it:

```bash
uv tool install luneor                    # or: pip install luneor, in a venv
luneor --version
luneor init work                          # a workspace: cases/, models/, results/, and the data in data/
cd work
luneor design cases/gto-geo.yaml          # a first transfer: results/gto-geo/report.html
```

`luneor init` copies the example case (a GTO to GEO transfer, with a sweep and a budget of it) and
the models into the workspace, with the one data file the example needs: JPL's ephemeris DE432s,
for the Sun behind the Earth's shadow, which comes with the package. It then downloads the models'
other public data from their publishers, each checked by its SHA-256: the Earth's full model's
(the IERS tables and the Earth's orientation, EIGEN-5C) and the Moon's (DE440, the Moon's
orientation and its gravity field), 57 MB together. A publisher that does not answer is reported
and the rest go on: the example needs none of them, and `luneor init` again fetches what is
missing. `--no-data` downloads nothing. A case in a workspace's `cases/` finds the data in the
workspace's `data/`; `LUNEOR_DATA` names another directory.

In a checkout, the gate makes the venv:

```bash
git clone https://github.com/luna-space/luneor.git
cd luneor
bash scripts/check.sh                     # makes .venv, then the licence notices, lint and tests
                                          # (LUNORBIT_WHEEL=<file>: lunorbit from a wheel file)
.venv/bin/luneor design cases/gto-geo.yaml
python3 scripts/fetch_data.py             # the models' other public data into data/ (the full model's, the Moon's)
```

## Case files

A case file is YAML in block style: a `kind` (what it describes) and sections. A value with a
dimension carries its unit, as in lunorbit's own files (`apogee_altitude: 35786 km`,
`thrust: 300 mN`, `specific_impulse: 1600 s`), any unit of that dimension. A misspelt key is an error, not a
default. A file is read whole: every error in it is reported at once, each at its line and column,
a misspelt key or choice with the nearest one ("did you mean 'thrust'?").

```bash
luneor check cases/*.yaml
```

Each kind's keys, their units, defaults and limits are declared once (`luneor/tables.py`, on
lunorbit's tables). An editor that reads JSON Schema (VS Code's YAML extension, for one) checks and
completes a case file as it is typed from its kind's schema:

```bash
luneor schema design -o design.schema.json
```

## Results

A command writes a results directory: the data as JSON and CSV, and a report (one HTML page that
reads offline, in light or dark). Every result records where it came from: this package's and
lunorbit's versions, the case file and its SHA-256, the machine.

A long run (a sweep) takes 80 % of the machine's cores by default; `LUNEOR_CORES` in the
environment names another number, on a machine shared with other runs.

## The tools

- [design.md](design.md): a low-thrust transfer of many revolutions between two orbits, at the
  least time or the least propellant, its law flown in a model's full dynamics and the transfer
  solved again there, the attitude along it (`luneor design`); from Python, `luneor.design`.
- [sweeps-and-budgets.md](sweeps-and-budgets.md): a design case over a grid of its values
  (`luneor sweep`), and the propellant and the time line by line with their margins
  (`luneor budget`).
