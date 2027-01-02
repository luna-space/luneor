# Changelog

This page lists the changes of the package, the command line and the case files. The newest version is first. The
versions follow semantic versioning. Before version 1.0.0, a minor version can change the interface.

## Unreleased

- On lunorbit 0.93.0.
- The documentation, the docstrings and the messages have short, simple sentences. They follow the
  [writing style of lunorbit](https://github.com/luna-space/lunorbit/blob/main/docs/writing-style.md).
- `luneor design`, `luneor sweep` and `luneor budget` print their results with one sentence on each line. The methods
  `summary()` return the same text. The numbers did not change.
- `luneor design` has the exit status 3 if the second solve (`flight.resolve`) does not reach the target. Before, the
  status was 0.
- The joint solve of the transfer and the attitude uses `settings.max_iterations`. Before, its limit was always 200.
- The report lists all the forces of the design. Before, the row "Forces" always showed only J2.

## 0.1.4 (2027-01-01)

- On lunorbit 0.89.0.
- The documentation as a site: the guide, every key of a design, a sweep and a budget and every option of the commands
  on [their reference pages](docs/reference/README.md), the Python functions on [theirs](docs/api/README.md). Sphinx
  builds it from the repository (`docs/conf.py`).
- The guide says which optimiser solves the transfers: [LUNOPT](https://github.com/luna-space/lunopt), which lunorbit
  has built in.
- The guide, the errors and the docstrings no longer cite the project's internal documents by number.
- An attitude is refused wherever the law asks for more than the body reaches: the guide still told of a margin of 1 %.

## 0.1.3 (2027-01-01)

- On lunorbit 0.88.0, whose catalogue of the public data (`lunorbit.data`) `luneor init` now fetches by: where the
  IERS's server does not answer, its tables and the Earth's orientation come from a second address. `luneor.data`'s
  own list and download functions are gone (`FIXED`, `EOP`, `download`, `fetch_fixed`, `fetch_eop`, `sha256`; `FILES`
  and `fetch_file` in their place).

## 0.1.2 (2027-01-01)

- On lunorbit 0.87.0.

## 0.1.1 (2027-01-01)

- The README's links are full addresses: the package's page on PyPI shows the README, where the links relative to
  the repository led nowhere.

## 0.1.0 (2027-01-01)

The first release: Luna Space's low-thrust transfer design tool as a package of its own, on lunorbit 0.86.0.

- `luneor design`: a transfer of many revolutions between two orbits about the Earth or the Moon from a case file, at
  the least time or the least propellant, with coasts, eclipses, path constraints and the Sun's line; its law flown
  in a model's full dynamics and the transfer solved again there; the attitude along it.
- `luneor sweep`: a design case over a grid of its values.
- `luneor budget`: the propellant and the time, line by line with their margins.
- `luneor check`, `luneor schema`: case files checked, and their JSON Schema for an editor.
- `luneor init`: a workspace with the example case (an all-electric satellite's GTO to GEO, with a sweep and a budget
  of it), the example models and their public data. The one file the example needs, JPL's ephemeris DE432s as NAIF
  distributes it, comes with the package; the models' other data are downloaded from their publishers.
- The Python package: `luneor.design`, `flown`, `resolved`, `attitude`, `sweeps`, `budgets`, `run`.
