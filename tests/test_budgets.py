# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Budgets: the budget case file, the lines by the rocket equation, the hold's drag against
the analytical decay, the results."""

import csv
import dataclasses
import json
import math
from pathlib import Path

import pytest
import yaml

from luneor import budgets, cases, design
from luneor.bodies import EARTH, G0_KM_S2
from luneor.cli import main
from tests.helpers import CASE1, CASE1_BUDGET, case_file

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HAVE_DATA = all(
    (DATA / name).is_file()
    for name in ("tab5.2a.txt", "tab5.2b.txt", "tab5.2d.txt", "finals2000A.all")
)

BASE = """kind: design
name: Small raise
start:
  altitude: 500 km
  inclination: 53 deg
target:
  altitude: 700 km
  inclination: 53 deg
spacecraft:
  mass: 150 kg
  thrust: 15 mN
  specific_impulse: 1500 s
operations:
  eclipses: thrust
forces:
  j2: false
settings:
  nodes: 4
"""


def small() -> design.Case:
    return design.case_of(cases.Document(Path("base.yaml"), "", yaml.safe_load(BASE)))


def files(tmp_path: Path, budget: str) -> Path:
    (tmp_path / "base.yaml").write_text(BASE)
    path = tmp_path / "budget.yaml"
    path.write_text(budget)
    return path


def test_the_example_budget_reads():
    b = budgets.read_budget(ROOT / "cases" / "gto-geo-budget.yaml")
    assert b.name == "GTO to GEO, the propellant budget"
    assert b.design.name == "GTO to GEO"
    assert b.hold is None
    assert b.transfer_margin == pytest.approx(0.05)
    assert b.navigation.of_transfer == pytest.approx(0.05)
    assert b.lines == (budgets.Given("Station acquisition", delta_v_m_s=10.0, margin=0.05),)
    assert (b.system_margin, b.residual, b.tank_kg) == (0.0, pytest.approx(0.02), 150.0)


def test_a_budget_with_a_hold_reads(tmp_path):
    case_file(tmp_path, CASE1, "case1.yaml")
    b = budgets.read_budget(case_file(tmp_path, CASE1_BUDGET, "case1-budget.yaml"))
    assert b.name == "Case 1, the propellant budget"
    assert b.design.name == "Case 1, 500 km to 1000 km"
    assert b.hold.duration_days == 30.0
    assert b.hold.area_m2 == 1.0 and b.hold.drag_coefficient == 2.2 and b.hold.margin == 1.0
    assert b.hold.model == str((tmp_path / "models" / "full.yaml").resolve())
    assert b.transfer_margin == pytest.approx(0.05)
    assert b.navigation.of_transfer == pytest.approx(0.05)
    assert b.lines == (budgets.Given("Station acquisition", delta_v_m_s=5.0, margin=0.05),)
    assert (b.system_margin, b.residual, b.tank_kg) == (0.0, pytest.approx(0.02), 5.0)


def test_the_lines_by_the_rocket_equation():
    case = budgets.BudgetCase(
        design=small(),
        hold=budgets.Hold(10.0, delta_v_m_s=2.0, margin=1.0),
        transfer_margin=0.05,
        navigation=budgets.Navigation(of_transfer=0.05, duration_days=3.0),
        lines=(
            budgets.Given("Acquisition", delta_v_m_s=5.0, margin=0.1),
            budgets.Given("Pressurant leak", propellant_kg=0.01, margin=0.5),
        ),
        system_margin=0.02,
        residual=0.02,
        tank_kg=2.0,
        name="test",
    )
    b = budgets.Budget.of(case)
    c = 1500.0 * G0_KM_S2 * 1e3  # m/s
    hold, transfer, navigation, acquisition, leak = b.lines
    assert hold.propellant_kg == pytest.approx(150.0 * (1.0 - math.exp(-4.0 / c)), rel=1e-12)
    # The transfer is designed from the mass after the hold.
    assert b.transfer.case.spacecraft.mass_kg == hold.mass_after_kg
    assert transfer.delta_v_m_s == b.transfer.delta_v_m_s
    assert transfer.propellant_kg == pytest.approx(
        hold.mass_after_kg * (1.0 - math.exp(-1.05 * transfer.delta_v_m_s / c)), rel=1e-12
    )
    assert navigation.delta_v_m_s == pytest.approx(0.05 * b.transfer.delta_v_m_s)
    assert acquisition.propellant_kg == pytest.approx(
        navigation.mass_after_kg * (1.0 - math.exp(-5.5 / c)), rel=1e-12
    )
    assert leak.propellant_kg == pytest.approx(0.015) and math.isnan(leak.delta_v_m_s)
    lines = sum(line.propellant_kg for line in b.lines)
    assert b.propellant_kg == pytest.approx(lines)
    assert b.load_kg == pytest.approx(lines * 1.02 / 0.98)
    assert b.residual_kg == pytest.approx(0.02 * b.load_kg)
    assert b.duration_days == pytest.approx(10.0 + b.transfer.duration_days + 3.0)
    assert b.dry_mass_kg == pytest.approx(150.0 - b.load_kg)
    assert b.fits is True
    over = dataclasses.replace(case, tank_kg=0.5 * b.load_kg)
    assert budgets.Budget.of(over).fits is False


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "hold:\n  duration: 30 d\n",
            r"hold: missing one of 'delta_v', 'model' \(a model file with the drag, or",
        ),
        (
            "hold:\n  duration: 30 d\n  delta_v: 1 m/s\n  margin: 5\n",
            r"6:11: config: hold.margin: '5': a percentage with its sign",
        ),
        ("navigation:\n  of_transfer: 5 %\n  delta_v: 1 m/s\n", "navigation.delta_v: give one of"),
        ("lines:\n  - name: x\n", r"lines\[0\]: missing one of 'delta_v', 'propellant'"),
        ("margins:\n  residual: 60 %\n", "margins.residual: 60 % must be at most 50 %"),
        ("tank:\n  capacity: 5 l\n", "tank.capacity"),
    ],
)
def test_budget_errors_name_the_place(tmp_path, text, message):
    path = files(tmp_path, f"kind: budget\ndesign: base.yaml\n{text}")
    with pytest.raises(cases.CaseError, match=message):
        budgets.read_budget(path)


def drag_model(tmp_path: Path) -> Path:
    """The point mass and drag in an exponential atmosphere, on a spherical Earth."""
    path = tmp_path / "drag.yaml"
    path.write_text(
        f"""schema_version: 1
bodies:
  - name: Earth
    naif_id: 399
    gm: 398600.4415 km^3/s^2
    radius: 6378.137 km
    shape:
      equatorial_radius: 6378.137 km
      flattening: 0
earth_orientation:
  precession_nutation:
    - {DATA / "tab5.2a.txt"}
    - {DATA / "tab5.2b.txt"}
    - {DATA / "tab5.2d.txt"}
  eop: {DATA / "finals2000A.all"}
spacecraft:
  mass: 100 kg
dynamics:
  name: drag
  center: Earth
  forces:
    - type: point_mass
      body: Earth
    - type: drag
      body: Earth
      area: 10 m^2
      cd: 1
      atmosphere:
        type: exponential
        reference_height: 500 km
        reference_density: 6.967e-13 kg/m^3
        scale_height: 63.822 km
"""
    )
    return path


@pytest.mark.skipif(not HAVE_DATA, reason="data/ has not the Earth's orientation (fetch_data.py)")
def test_the_hold_drag_against_the_analytical_decay(tmp_path):
    """On a circle the wind of the co-rotating atmosphere along the track is ω r cos i: the mean a
    falls at ρ B (v − ω r cos i)² a / v."""
    model = str(drag_model(tmp_path))
    case = small()
    d = budgets.hold_drag(case, budgets.Hold(1.0, model=model, area_m2=1.0, drag_coefficient=2.2))
    assert (d.area_m2, d.drag_coefficient, d.mass_kg) == (pytest.approx(1.0), 2.2, 150.0)
    a = EARTH.radius_km + 500.0
    v = math.sqrt(EARTH.mu_km3_s2 / a)
    wind = 7.292115e-5 * a * math.cos(math.radians(53.0))
    rate = 6.967e-13 * 1e9 * (2.2 * 1e-6 / 150.0) * (v - wind) ** 2 * a / v  # km/s
    assert d.decay_m == pytest.approx(rate * 86400.0 * 1e3, rel=3e-3)
    assert d.delta_v_m_s == pytest.approx(v * d.decay_m / (2.0 * a), rel=1e-12)
    # The model file's own area and coefficient where the hold gives none.
    own = budgets.hold_drag(case, budgets.Hold(1.0, model=model))
    assert (own.area_m2, own.drag_coefficient) == (pytest.approx(10.0), 1.0)
    # 4.5 times the drag: the orbit falls 194 m in the day, into air 0.15 % denser on average.
    assert own.decay_m == pytest.approx(d.decay_m * 10.0 / 2.2, rel=3e-3)


@pytest.mark.skipif(not HAVE_DATA, reason="data/ has not the Earth's orientation (fetch_data.py)")
def test_results_files_and_the_command_line(tmp_path, capsys):
    drag_model(tmp_path)
    path = files(
        tmp_path,
        """kind: budget
name: Small budget
design: base.yaml
hold:
  duration: 2 d
  model: drag.yaml
  area: 1 m^2
  drag_coefficient: 2.2
  margin: 100 %
transfer:
  margin: 5 %
margins:
  residual: 2 %
tank:
  capacity: 0.5 kg
""",
    )
    out = tmp_path / "out"
    assert main(["budget", str(path), "-o", str(out)]) == 3  # over the tank
    assert "is MORE than the tank can hold (0.5 kg)" in capsys.readouterr().out
    with (out / "budget.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [r["line"] for r in rows] == ["Hold", "Transfer"]
    assert rows[0]["basis"].startswith("calculated: the drag decreases the mean semi-major axis")
    data = json.loads((out / "budget.json").read_text())
    assert data["budget"]["totals"]["fits"] is False
    assert data["budget"]["hold_drag"]["area_m2"] == pytest.approx(1.0)
    assert "the propellant does not fit in the tank" in (out / "report.html").read_text()
    assert (out / "transfer" / "report.html").is_file()
