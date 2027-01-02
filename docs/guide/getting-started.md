# Getting started

## Install luneor

You must have Linux on x86-64 and Python 3.12 or later.

```bash
uv tool install luneor                    # or: pip install luneor, in a virtual environment
luneor --version
```

This also installs [lunorbit](https://github.com/luna-space/lunorbit), the flight dynamics library that luneor uses.

## Design the first transfer

```bash
luneor init work                          # make the folder work/
cd work
luneor design cases/gto-geo.yaml          # design the transfer
```

Then open the report `results/gto-geo/report.html` in your browser.

`luneor init` makes these folders:

| Folder | Content |
|---|---|
| `cases/` | The example: a transfer from a GTO to GEO, with a sweep and a budget |
| `models/` | The models with all forces, in which luneor can propagate a transfer |
| `data/` | The public data files of the models |
| `results/` | The results of your designs |

The example needs one data file only: the ephemeris DE432s from JPL, which gives the position of the Sun for the
shadow of the Earth. This file is in the package.

`luneor init` downloads the other data files, which are 57 MB, from their publishers:

- the Earth orientation, the tables of the IERS and the gravity field EIGEN-5C, for the Earth
- the ephemeris DE440, the orientation of the Moon and its gravity field, for the Moon.

It compares the SHA-256 checksum of each file that does not change. If a publisher does not answer, luneor tells you,
and continues with the next file. Run `luneor init` again to get the missing files. If you do not want to download
files, use `--no-data`.

A case file in `cases/` uses the data in `data/` of the same folder. To use a different folder, set the environment
variable `LUNEOR_DATA`.

## Write a case file

A case file is a YAML file. Its first key is `kind`: `design`, `sweep` or `budget`. The other keys describe the case.
Write the unit with each value that has one. You can use any unit of the same type:

```yaml
start:
  perigee_altitude: 250 km
  apogee_altitude: 35786 km
spacecraft:
  thrust: 300 mN
  specific_impulse: 1600 s
```

Check your files before you use them:

```bash
luneor check cases/*.yaml
```

luneor shows all errors of a file at one time, with the line and the column of each. An unknown key is an error, and
luneor proposes the nearest correct key: "did you mean 'thrust'?".

[The reference](../reference/README.md) lists all keys with their units, defaults and limits. An editor such as VS
Code can check a case file while you write it. For this, give the editor the JSON Schema of the file:

```bash
luneor schema design -o design.schema.json
```

## Read the results

Each command writes a folder with its results:

- a report, which is one HTML page that you can read without a network
- the data as JSON and CSV files.

The results contain the versions of luneor and lunorbit, the case file with its SHA-256 checksum, and the processor of
the computer. So you can find later how you made a result.

A sweep uses 80 % of the processor cores. If you want to use fewer cores, set the environment variable `LUNEOR_CORES`
to their number.

## Use a copy of the repository

To change luneor, or to run its tests, get a copy of the repository:

```bash
git clone https://github.com/luna-space/luneor.git
cd luneor
bash scripts/check.sh                     # make .venv, then check the licence notices, the style and the tests
.venv/bin/luneor design cases/gto-geo.yaml
python3 scripts/fetch_data.py             # get the other public data of the models
```

To use lunorbit from a wheel file, set `LUNORBIT_WHEEL=<file>` before you run `scripts/check.sh`.

## Next steps

- [Design a transfer](design.md) describes the command `luneor design` and the Python module `luneor.design`.
- [Sweeps and budgets](sweeps-and-budgets.md) describes the commands `luneor sweep` and `luneor budget`.
