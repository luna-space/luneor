# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Sweeps: the sweep case file, the grid, the points run in processes, the results."""

import csv
import json
from pathlib import Path

import pytest

from luneor import cases, design, sweeps
from luneor.bodies import EARTH
from luneor.cli import main

ROOT = Path(__file__).resolve().parent.parent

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


def files(tmp_path: Path, sweep: str, base: str = BASE) -> Path:
    (tmp_path / "base.yaml").write_text(base)
    path = tmp_path / "sweep.yaml"
    path.write_text(sweep)
    return path


# Values.


def test_numbers_spaced_in_the_first_unit():
    assert sweeps.spaced("10 mN", "0.03 N", 3) == ["10 mN", "20 mN", "30 mN"]
    assert sweeps.spaced("1e-3", "3e-3", 3) == ["0.001", "0.002", "0.003"]


def test_epochs_spaced_in_a_uniform_scale():
    assert sweeps.spaced("2027-01-01T00:00:00 TDB", "2027-01-03T00:00:00 TDB", 3) == [
        "2027-01-01T00:00:00 TDB",
        "2027-01-02T00:00:00 TDB",
        "2027-01-03T00:00:00 TDB",
    ]
    with pytest.raises(ValueError, match="leap seconds"):
        sweeps.spaced("2027-01-01T00:00:00 UTC", "2027-02-01T00:00:00 UTC", 2)
    with pytest.raises(ValueError, match="two time scales"):
        sweeps.spaced("2027-01-01T00:00:00 TDB", "2027-02-01T00:00:00 TT", 2)
    with pytest.raises(ValueError, match="at least 2"):
        sweeps.spaced("1 km", "2 km", 1)


def test_percentages():
    assert sweeps.spaced("70 %", "90 %", 3) == ["70 %", "80 %", "90 %"]
    v = sweeps.Variable.of("operations.thrust_fraction", ["70 %", "85 %"])
    assert (v.kind, v.unit, v.numbers) == ("number", "%", (70.0, 85.0))


def test_variables_know_their_kind():
    v = sweeps.Variable.of("spacecraft.thrust", ["15 mN", "0.02 N"])
    assert (v.kind, v.unit, v.numbers, v.label) == (
        "number",
        "mN",
        (15.0, 20.0),
        "spacecraft.thrust [mN]",
    )
    e = sweeps.Variable.of("flight.epoch", ["2027-01-01T00:00:00 TDB", "2027-07-01T00:00:00 TDB"])
    assert (e.kind, e.unit) == ("epoch", "TDB")
    assert e.axis_values() == ["2027-01-01T00:00:00", "2027-07-01T00:00:00"]
    assert sweeps.Variable.of("flight.model", ["j2", "../models/full.yaml"]).kind == "text"
    assert sweeps.Variable.of("x", ["1 km", "2 kg"]).kind == "text"  # no one unit: as written


# The sweep case file.


def test_the_reference_sweep_reads():
    s = sweeps.read_sweep(ROOT / "cases" / "gto-geo-sweep.yaml")
    assert [v.key for v in s.variables] == ["spacecraft.thrust", "spacecraft.specific_impulse"]
    assert len(s.points) == 15
    p = s.points[4]  # the first variable varies slowest
    assert p.values == ("250 mN", "1600 s")
    assert (p.case.spacecraft.thrust_mn, p.case.spacecraft.isp_s) == (250.0, 1600.0)
    assert p.case.name == (
        "GTO to GEO (spacecraft.thrust 250 mN, spacecraft.specific_impulse 1600 s)"
    )
    assert p.case.start == design.read_case(ROOT / "cases" / "gto-geo.yaml").start


def test_any_key_of_the_case_file(tmp_path):
    path = files(
        tmp_path,
        """kind: sweep
design: base.yaml
variables:
  - key: target.altitude
    values:
      - 600 km
      - 800000 m
""",
    )
    s = sweeps.read_sweep(path)
    assert [p.case.target.a_km for p in s.points] == [EARTH.radius_km + 600, EARTH.radius_km + 800]


def test_the_design_in_the_sweep_file(tmp_path):
    inline = "\n".join("  " + line for line in BASE.splitlines() if line)
    path = tmp_path / "sweep.yaml"
    path.write_text(
        f"""kind: sweep
design:
{inline}
variables:
  - key: spacecraft.mass
    from: 100 kg
    to: 200 kg
    count: 3
"""
    )
    s = sweeps.read_sweep(path)
    assert [p.case.spacecraft.mass_kg for p in s.points] == [100.0, 150.0, 200.0]


@pytest.mark.parametrize(
    ("variables", "message"),
    [
        (
            "  - key: spacecraft.thrust\n    values:\n      - 15 kg\n",
            r"point 0 \(spacecraft.thrust 15 kg\): .*spacecraft.thrust: .*mass",
        ),
        (
            "  - key: spacecraft.thrsut\n    values:\n      - 15 mN\n",
            r"point 0 .*spacecraft.thrsut: unknown key 'thrsut' .*did you mean 'thrust'",
        ),
        (
            "  - key: spacecraft\n    values:\n      - 15 mN\n",
            "spacecraft is a section",
        ),
        (
            "  - key: spacecraft.thrust\n    values:\n      - 15 mN\n    from: 1 mN\n",
            r"variables\[0\].from: give one of 'values', 'from' \(the values: a list",
        ),
        (
            "  - key: spacecraft.thrust\n    from: 1 mN\n    to: 2 mN\n    count: 1\n",
            r"variables\[0\].count: 1 must be at least 2",
        ),
        (
            "  - key: spacecraft.thrust\n    values:\n      - 15 mN\n      - 15 mN\n",
            "two of the values are the same",
        ),
        (
            "  - key: spacecraft.thrust\n    values:\n      - 15 mN\n"
            "  - key: spacecraft.thrust\n    values:\n      - 20 mN\n",
            "variables: two variables have the same key",
        ),
        (
            "  - key: flight.epoch\n    values:\n      - 2027-01-01T00:00:00 TDB\n",
            "the variable flight.epoch is a key of the flight, but the sweep does not propagate",
        ),
        (
            "  - key: spacecraft.thrust\n    values: 15 mN\n",
            r"variables\[0\].values: expected a sequence of values",
        ),
    ],
)
def test_sweep_errors_name_the_place(tmp_path, variables, message):
    path = files(tmp_path, f"kind: sweep\ndesign: base.yaml\nvariables:\n{variables}")
    with pytest.raises(cases.CaseError, match=message):
        sweeps.read_sweep(path)


def test_flying_needs_the_flight_section(tmp_path):
    path = files(
        tmp_path,
        "kind: sweep\ndesign: base.yaml\nfly: true\nvariables:\n"
        "  - key: spacecraft.thrust\n    values:\n      - 15 mN\n",
    )
    with pytest.raises(cases.CaseError, match="fly: the design case has no flight section"):
        sweeps.read_sweep(path)


# Running.


def thrust_sweep(tmp_path: Path) -> sweeps.Sweep:
    return sweeps.read_sweep(
        files(
            tmp_path,
            """kind: sweep
name: Thrust
design: base.yaml
variables:
  - key: spacecraft.thrust
    values:
      - 10 mN
      - 20 mN
      - 40 mN
""",
        )
    )


def test_the_points_do_not_depend_on_the_processes(tmp_path):
    s = thrust_sweep(tmp_path)
    one = sweeps.run(s, processes=1)
    three = sweeps.run(s, processes=3)
    assert one.processes == 1 and three.processes == 3
    for a, b in zip(one.outcomes, three.outcomes, strict=True):
        assert a.ok and b.ok
        assert (a.duration_days, a.delta_v_m_s, a.propellant_kg) == (
            b.duration_days,
            b.delta_v_m_s,
            b.propellant_kg,
        )


def test_the_thrust_scales_the_time_alone(tmp_path):
    """Thrust on throughout: the Δv and the propellant do not depend on the thrust, and the
    duration goes as its inverse (the rocket equation over the flow)."""
    r = sweeps.run(thrust_sweep(tmp_path), processes=1)
    o = r.outcomes
    for k in (1, 2):
        assert o[k].delta_v_m_s == pytest.approx(o[0].delta_v_m_s, rel=1e-6)
        assert o[k].propellant_kg == pytest.approx(o[0].propellant_kg, rel=1e-6)
    thrust = [10.0, 20.0, 40.0]
    products = [x.duration_days * f for x, f in zip(o, thrust, strict=True)]
    assert products[1] == pytest.approx(products[0], rel=1e-6)
    assert products[2] == pytest.approx(products[0], rel=1e-6)


def test_results_files_and_the_command_line(tmp_path, capsys):
    path = files(
        tmp_path,
        """kind: sweep
name: Thrust and mass
design: base.yaml
processes: 2
details: true
variables:
  - key: spacecraft.thrust
    values:
      - 10 mN
      - 20 mN
  - key: spacecraft.mass
    values:
      - 100 kg
      - 150 kg
""",
    )
    out = tmp_path / "out"
    assert main(["sweep", str(path), "-o", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Thrust and mass: 4 of 4 points converged and reached the target." in printed
    with (out / "sweep.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [r["spacecraft.thrust [mN]"] for r in rows] == ["10.0", "10.0", "20.0", "20.0"]
    assert [r["spacecraft.mass [kg]"] for r in rows] == ["100.0", "150.0", "100.0", "150.0"]
    assert all(r["converged"] == "True" and r["error"] == "" for r in rows)
    data = json.loads((out / "sweep.json").read_text())
    assert data["provenance"]["case"]["path"] == str(path)
    assert data["sweep"]["base"]["path"] == str(tmp_path / "base.yaml")
    assert len(data["sweep"]["points"]) == 4
    report = (out / "report.html").read_text()
    assert "Thrust and mass" in report and "mass 150 kg" in report
    assert (out / "points" / "003" / "transfer.json").is_file()  # details: each point's results


def test_a_point_that_fails_is_recorded(tmp_path, capsys):
    """A plane change does not converge in one iteration (a coplanar raise does: Edelbaum's first
    guess is its optimum)."""
    path = files(
        tmp_path,
        """kind: sweep
design: base.yaml
processes: 1
variables:
  - key: settings.max_iterations
    values:
      - 1
      - 200
""",
        BASE.replace(
            "  altitude: 700 km\n  inclination: 53 deg", "  altitude: 700 km\n  inclination: 55 deg"
        ),
    )
    out = tmp_path / "out"
    assert main(["sweep", str(path), "-o", str(out)]) == 3
    with (out / "sweep.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [r["converged"] for r in rows] == ["False", "True"]
    assert "shows the points that failed" in capsys.readouterr().out


def test_epochs_swept_with_the_law_flown(tmp_path):
    base = BASE + "flight:\n  model: j2\n  epoch: 2027-01-01T00:00:00 TDB\n"
    s = sweeps.read_sweep(
        files(
            tmp_path,
            """kind: sweep
design: base.yaml
fly: true
processes: 1
variables:
  - key: flight.epoch
    from: 2027-01-01T00:00:00 TDB
    to: 2027-07-01T00:00:00 TDB
    count: 2
""",
            base,
        )
    )
    r = sweeps.run(s)
    a, b = r.outcomes
    assert a.ok and b.ok
    # The built-in J2 model has no Earth orientation: the epoch changes nothing.
    assert a.reached_minus_target == b.reached_minus_target
    assert abs(a.reached_minus_target["a_m"]) < 1e3
    assert "reached_minus_target_a_m" in r.columns()
