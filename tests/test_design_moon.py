# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The design about the Moon (lunorbit spec 0041 section 3): the case's `body: moon`, the Moon's
constants and frame from the flight's universe, the Sun's and the Earth's pull averaged about the
Moon, the law flown in the Moon's field and solved again there."""

import math
from pathlib import Path

import numpy as np
import pytest

from luneor import bodies, cases, design, flown, resolved
from tests.helpers import needs_data

MOON = Path(__file__).resolve().parents[1] / "models" / "moon.yaml"

#: A spiral down over the Moon's poles: 1300 km to 800 km high at 0.3 mm/s^2, about five days.
DOWN = f"""kind: design
body: moon
start:
  altitude: 1300 km
  inclination: 90 deg
  node: 0 deg
  epoch: 2027-01-15T00:00:00 TDB
target:
  altitude: 800 km
  inclination: 90 deg
spacecraft:
  mass: 1000 kg
  thrust: 300 mN
  specific_impulse: 1500 s
operations:
  eclipses: thrust
forces:
  j3: true
  sun: true
  earth: true
settings:
  nodes: 4
  intervals: 12
flight:
  model: {MOON}
  dynamics: moon
"""


def case_of(tmp_path: Path, text: str) -> design.Case:
    path = tmp_path / "case.yaml"
    path.write_text(text)
    return design.case_of(cases.load(path))


def test_a_field_tables_zonals(tmp_path):
    """J2 and J3 unnormalised from a SHADR table's fully normalised C20 and C30."""
    path = tmp_path / "field.tab"
    path.write_text(
        " 0.1738E+04, 0.4902E+04, 0.0E+00, 2, 2, 1, 0.0E+00, 0.0E+00\r\n"
        "    1,    0, 0.0E+00, 0.0E+00, 0.0E+00, 0.0E+00\r\n"
        "    2,    0, -0.9E-04, 0.0E+00, 0.0E+00, 0.0E+00\r\n"
        "    2,    1, 0.1E-08, 0.2E-08, 0.0E+00, 0.0E+00\r\n"
        "    3,    0, -0.3E-05, 0.0E+00, 0.0E+00, 0.0E+00\r\n"
        "    4,    0, 0.1E-05, 0.0E+00, 0.0E+00, 0.0E+00\r\n"
    )
    radius, gm, j2, j3 = bodies.zonals(path)
    assert (radius, gm) == (1738.0, 4902.0)
    assert j2 == pytest.approx(math.sqrt(5.0) * 0.9e-4, rel=1e-15)
    assert j3 == pytest.approx(math.sqrt(7.0) * 0.3e-5, rel=1e-15)


@needs_data
def test_the_case_about_the_moon(tmp_path):
    """The Moon's gm, radius, J2 and J3 are the universe's (GL1800F's); the frame the Moon's
    equator at the start; what does not belong about the Moon refused at its key."""
    case = case_of(tmp_path, DOWN)
    assert case.about_moon and case.body.name == "Moon"
    assert case.body.radius_km == 1738.0
    assert case.body.j2 == pytest.approx(2.0321422e-4, rel=1e-7)
    assert case.body.j3 == pytest.approx(8.459578e-6, rel=1e-6)
    assert 4902.79 < case.body.mu_km3_s2 < 4902.81
    assert case.start.a_km == 1738.0 + 1300.0
    rows = np.asarray(case.frame)
    assert np.allclose(rows @ rows.T, np.eye(3), atol=1e-14)
    assert 21.5 < math.degrees(math.acos(rows[2, 2])) < 25.5  # the Moon's pole from ICRF's
    bodies_ = design.averaged_bodies(case)
    assert bodies_.center == "moon" and bodies_.moon_gm == 0.0 and bodies_.earth_gm > 3.9e5
    assert np.array_equal(np.asarray(bodies_.frame), rows)
    for change, key in [
        ((f"flight:\n  model: {MOON}\n  dynamics: moon\n", ""), "body"),
        ((f"model: {MOON}", "model: j2"), "body"),
        (("  earth: true\n", "  earth: true\n  moon: true\n"), "forces.moon"),
        (("dynamics: moon", "dynamics: earth"), "flight.dynamics"),
        (("dynamics: moon", "dynamics: moon\n  axes: moon_me"), "flight.axes"),
    ]:
        with pytest.raises(cases.CaseError, match=key):
            case_of(tmp_path, DOWN.replace(*change))
    earth = DOWN.replace("body: moon\n", "").split("flight:")[0]
    with pytest.raises(cases.CaseError, match="forces.earth"):
        case_of(tmp_path, earth)


@needs_data
def test_a_spiral_down_designed_flown_and_solved_again(tmp_path):
    """The design converges about the Moon; its law flown in GL1800F 50 x 50 with the Earth and
    the Sun in the Moon's equator arrives near the target; solved again there it meets it."""
    case = case_of(tmp_path, DOWN)
    transfer = design.solve(case)
    assert transfer.met
    assert 4.0 < transfer.duration_days < 5.5
    result = flown.fly(transfer)
    assert "the equator of the Moon at the start" in result.frame
    off = result.reached_minus_target()
    assert abs(off["a_m"]) < 20e3, off
    assert abs(off["inclination_deg"]) < 0.5, off
    r = resolved.resolve(transfer)
    assert r.met, r.stop
    assert abs(r.duration_days - transfer.duration_days) < 0.5
