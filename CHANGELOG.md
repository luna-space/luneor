# Changelog

What changed for a user of the package, the command line or the case files. Versions follow semantic versioning; before
1.0.0 a minor version may change the interface.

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
