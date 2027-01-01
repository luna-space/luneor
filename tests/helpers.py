# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""What several test files share: whether the models' public data are in data/, and the tests'
own inputs (the repository's example is the GTO to GEO transfer, cases/gto-geo.yaml)."""

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

#: A circular raise with a small turn, thrusting through the shadow, its law flown on J2.
CASE1 = """\
kind: design
name: Case 1, 500 km to 1000 km
start:
  altitude: 500 km
  inclination: 53 deg
  node: 30 deg
target:
  altitude: 1000 km
  inclination: 53.5 deg
spacecraft:
  mass: 150 kg
  thrust: 15 mN
  specific_impulse: 1500 s
operations:
  eclipses: thrust
forces:
  j2: true
settings:
  nodes: 10
flight:
  model: j2
  epoch: 2027-01-01T00:00:00 TDB
  true_longitude: 0 deg
"""

#: A sweep and a budget of it (a cases/ folder with case1.yaml beside them).
CASE1_SWEEP = """\
kind: sweep
name: Case 1 over thrust and specific impulse
design: case1.yaml
variables:
  - key: spacecraft.thrust
    from: 10 mN
    to: 30 mN
    count: 5
  - key: spacecraft.specific_impulse
    values:
      - 1200 s
      - 1500 s
      - 1800 s
"""
CASE1_BUDGET = """\
kind: budget
name: Case 1, the propellant budget
design: case1.yaml
hold:
  epoch: 2027-01-01T00:00:00 TDB
  duration: 30 d
  model: ../models/full.yaml
  area: 1 m^2
  drag_coefficient: 2.2
  margin: 100 %
transfer:
  margin: 5 %
navigation:
  of_transfer: 5 %
lines:
  - name: Station acquisition
    delta_v: 5 m/s
    margin: 5 %
margins:
  residual: 2 %
tank:
  capacity: 5 kg
"""

#: From a circle to an ellipse whose perigee is given.
ELLIPSE = """\
kind: design
name: Circle to ellipse
start:
  altitude: 500 km
  inclination: 53 deg
  node: 30 deg
target:
  semi_major_axis: 7378.137 km
  eccentricity: 0.05
  inclination: 53 deg
  argument_of_perigee: 90 deg
spacecraft:
  mass: 150 kg
  thrust: 15 mN
  specific_impulse: 1500 s
operations:
  eclipses: thrust
flight:
  model: j2
  epoch: 2027-01-01T00:00:00 TDB
  true_longitude: 0 deg
"""

_SIMPLE_START = """\
start:
  altitude: 500 km
  inclination: 53 deg
  node: 30 deg
  epoch: 2027-01-01T00:00:00 TDB
"""
_SIMPLE_SPACECRAFT = """\
spacecraft:
  mass: 150 kg
  thrust: 15 mN
  specific_impulse: 1500 s
"""
_SIMPLE_FORCES = """\
forces:
  j2: true
  j3: true
  drag:
    cd: 1
    area: 10 m^2
  sun: true
  moon: true
"""

#: A raise thrusting 80 % of each revolution, in the full model's forces where the average has
#: them; its law flown in the full model.
SIMPLE = (
    "kind: design\nname: Simple raise, 80 % thrust\n"
    + _SIMPLE_START
    + "target:\n  altitude: 1000 km\n  inclination: 53.1 deg\n"
    + _SIMPLE_SPACECRAFT
    + "operations:\n  eclipses: thrust\n  thrust_fraction: 80 %\n  coasts: nodes\n"
    + _SIMPLE_FORCES
    + "flight:\n  model: ../models/full.yaml\n  true_longitude: 0 deg\n"
)

#: The same raise with its arrival fixed and one free fraction.
SIMPLE_FIXED = (
    "kind: design\nname: Simple raise, the arrival fixed\n"
    + _SIMPLE_START
    + "target:\n  altitude: 1000 km\n  inclination: 53.1 deg\n"
    + _SIMPLE_SPACECRAFT
    + "operations:\n  eclipses: thrust\n  coasts: nodes\n"
    + "  thrust_fraction_min: 50 %\n  thrust_fraction_max: 95 %\n"
    + "objective:\n  minimise: propellant\n  duration: 37.844 d\n  fraction: one\n"
    + _SIMPLE_FORCES
)

#: The same raise into a plane whose node is given and drifts with J2.
SIMPLE_SLOT = (
    "kind: design\nname: Simple raise into a drifting plane\n"
    + _SIMPLE_START
    + "target:\n  altitude: 1000 km\n  inclination: 53.1 deg\n  node: 11.4590 deg\n  drift: j2\n"
    + _SIMPLE_SPACECRAFT
    + "operations:\n  eclipses: thrust\n  thrust_fraction: 80 %\n  coasts: nodes\n"
    + _SIMPLE_FORCES
)


def case_file(directory: Path, text: str, name: str = "case.yaml") -> Path:
    """A test's case written into the directory's cases/, beside a models/ with the repository's
    models (which a case names as `../models/full.yaml`): the file's path."""
    (directory / "cases").mkdir(parents=True, exist_ok=True)
    if not (directory / "models").is_dir():
        shutil.copytree(ROOT / "models", directory / "models")
    path = directory / "cases" / name
    path.write_text(text)
    return path


#: The Moon's universe's files (models/moon.yaml).
HAVE_DATA = all(
    (DATA / name).is_file()
    for name in (
        "de440s.bsp",
        "gm_de440.tpc",
        "pck00011.tpc",
        "moon_pa_de440_200625.bpc",
        "moon_de440_250416.tf",
        "gl1800f_200_sha.tab",
    )
)
needs_data = pytest.mark.skipif(
    not HAVE_DATA, reason="data/ has not the Moon's data (scripts/fetch_data.py)"
)
