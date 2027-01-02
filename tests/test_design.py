# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The design tool: case files, the fastest transfer against lunorbit's tests' figures, the results,
and three mistakes easily made as regression tests."""

import csv
import dataclasses
import json
import math
from pathlib import Path

import lunorbit
import numpy as np
import pytest

from luneor import cases, design, machine, reports
from luneor.bodies import EARTH, G0_KM_S2
from luneor.cli import main
from tests.helpers import CASE1, ELLIPSE, SIMPLE, SIMPLE_FIXED, SIMPLE_SLOT, case_file

ROOT = Path(__file__).resolve().parent.parent


def case_one(di_deg: float = 0.5, j2: bool = False, **settings) -> design.Case:
    return design.Case(
        name=f"case 1, {di_deg} deg",
        start=design.Orbit.circular(500.0, 53.0, 30.0),
        target=design.Target.circular(1000.0, 53.0 + di_deg),
        spacecraft=design.Spacecraft(150.0, 15.0, 1500.0),
        forces=design.Forces(j2=j2),
        settings=design.Settings(**settings),
        operations=design.Operations(eclipses="thrust"),
    )


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "case.yaml"
    path.write_text(as_before(text))
    return path


def as_before(text: str) -> str:
    """A test's case with the defaults it was written for, unless it says otherwise: the engine
    thrusting through eclipses and, for the least propellant, one fraction (the defaults are
    eclipses coast and a fraction per node)."""
    lines = text.split("\n")
    if "eclipses:" not in text:
        if "operations:" in lines:
            k = lines.index("operations:")
            lines.insert(k + 1, "  eclipses: thrust")
        else:
            lines[-1:-1] = ["operations:", "  eclipses: thrust"] if lines[-1] == "" else []
            if lines[-1] != "":
                lines += ["operations:", "  eclipses: thrust"]
    out = "\n".join(lines)
    if "minimise: propellant" in out and "  fraction:" not in out:
        out = out.replace("minimise: propellant", "minimise: propellant\n  fraction: one", 1)
    return out


def thrusting(case: design.Case) -> design.Case:
    """A case read from a file without the key, thrusting through eclipses as its figures do."""
    return dataclasses.replace(
        case, operations=dataclasses.replace(case.operations, eclipses="thrust")
    )


# The case file.


def test_the_example_case_reads():
    case = design.read_case(ROOT / "cases" / "gto-geo.yaml")
    assert case.name == "GTO to GEO"
    assert case.start.a_km == pytest.approx(EARTH.radius_km + (250.0 + 35786.0) / 2)
    assert case.start.inclination_deg == 6.0 and case.start.argument_of_perigee_deg == 178.0
    assert (case.target.a_km, case.target.inclination_deg) == (42164.137, 0.0)
    assert case.spacecraft == design.Spacecraft(1000.0, 300.0, 1600.0)
    assert case.operations.eclipses == "coast"  # the default: the engine off in the shadow
    assert case.flight == design.Flight(model="j2", epoch="2027-01-01T00:00:00 TDB")


def test_a_circular_case_reads(tmp_path):
    case = design.read_case(case_file(tmp_path, CASE1))
    assert case.name == "Case 1, 500 km to 1000 km"
    assert case.start.a_km == EARTH.radius_km + 500.0
    assert case.start.node_deg == 30.0
    assert case.target.inclination_deg == 53.5
    assert case.spacecraft == design.Spacecraft(150.0, 15.0, 1500.0)
    assert case.forces.j2 is True
    assert case.settings.nodes == 10
    assert case.settings.intervals is None


BASE = """kind: design
start:
  altitude: 500 km
  inclination: 53 deg
target:
  altitude: 1000 km
  inclination: 53.5 deg
spacecraft:
  mass: 150 kg
  thrust: 15 mN
  specific_impulse: 1500 s
"""


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (
            "settings:\n  nodes: 10\n  intervals: 40\n",
            r"intervals: 40 must be a multiple of nodes - 1 = 9",
        ),
        ("forces:\n  j4: true\n", r"13:3: config: forces.j4: unknown key 'j4'"),
        ("colour: blue\n", r"12:1: config: colour: unknown key 'colour'"),
        (
            "operations:\n  thrust_fraction: 80\n",
            r"operations.thrust_fraction: '80': a percentage with its sign",
        ),
        (
            "operations:\n  thrust_fraction: 0 %\n",
            r"operations.thrust_fraction: 0 % must be greater than 0 %",
        ),
        (
            "operations:\n  thrust_fraction: 120 %\n",
            r"operations.thrust_fraction: 120 % must be at most 100 %",
        ),
        (
            "operations:\n  coasts: apsides\n",
            r"operations.coasts: unknown choice 'apsides' \(one of: nodes, effectivity\)",
        ),
        ("settings:\n  samples: 4\n", r"settings.samples: 4 must be at least 8"),
        (
            "objective:\n  minimise: propellant\n",
            r"objective.duration: give a duration with 'minimise: propellant'",
        ),
        (
            "objective:\n  duration: 30 d\n",
            r"objective.duration: give a duration with 'minimise: propellant'",
        ),
        (
            "objective:\n  minimise: cost\n",
            r"objective.minimise: unknown choice 'cost' \(one of: time, propellant\)",
        ),
        (
            "objective:\n  minimise: propellant\n  duration: 30 d\n  fraction: some\n",
            r"objective.fraction: unknown choice 'some' \(one of: one, nodes\)",
        ),
        (
            "operations:\n  thrust_fraction_max: 100 %\n",
            r"operations.thrust_fraction_max: thrust_fraction_min is 5 %",
        ),
    ],
)
def test_case_errors_name_the_place(tmp_path, extra, message):
    with pytest.raises(cases.CaseError, match=message):
        design.read_case(write(tmp_path, BASE + extra))


def test_one_size_of_the_orbit(tmp_path):
    text = BASE.replace("  altitude: 500 km\n", "  altitude: 500 km\n  semi_major_axis: 6878 km\n")
    with pytest.raises(
        cases.CaseError, match="start.semi_major_axis: give one of 'altitude', 'perigee_altitude'"
    ):
        design.read_case(write(tmp_path, text))


def test_eccentric_orbits_read(tmp_path):
    text = BASE.replace(
        "start:\n  altitude: 500 km\n",
        "start:\n  perigee_altitude: 250 km\n  apogee_altitude: 35786000 m\n"
        "  argument_of_perigee: 178 deg\n",
    ).replace(
        "target:\n  altitude: 1000 km\n",
        "target:\n  semi_major_axis: 7400 km\n  eccentricity: 0.05\n"
        "  argument_of_perigee: 90 deg\n  node: 30 deg\n",
    )
    case = design.read_case(write(tmp_path, text))
    rp, ra = case.start.altitudes_km()
    assert (rp, ra) == (pytest.approx(250.0), pytest.approx(35786.0))
    assert case.start.e == pytest.approx(0.728312, abs=1e-6)
    assert case.target == design.Target(7400.0, 53.5, 0.05, 90.0, 30.0)


def test_values_in_other_units(tmp_path):
    text = (
        BASE.replace("  inclination: 53 deg\n", "  inclination: 0.925024503556995 rad\n")
        .replace("  thrust: 15 mN\n", "  thrust: 0.015 N\n")
        .replace("  specific_impulse: 1500 s\n", "  specific_impulse: 25 min\n")
        .replace(
            "spacecraft:\n",
            "  tolerances:\n    semi_major_axis: 10 cm\n    eccentricity: 1e-7\n"
            "    inclination: 1e-5 deg\nspacecraft:\n",
        )
    )
    case = design.read_case(write(tmp_path, text))
    assert case.start.inclination_deg == pytest.approx(53.0, abs=1e-12)
    assert case.spacecraft == design.Spacecraft(150.0, 15.0, 1500.0)
    assert case.target.tolerance_a_m == 0.1
    assert case.target.tolerance_e == 1e-7
    assert case.target.tolerance_inclination_deg == 1e-5


def test_the_older_keys_are_refused_with_the_new_line(tmp_path):
    text = BASE.replace("  thrust: 15 mN\n", "  thrust_mn: 15\n")
    with pytest.raises(cases.CaseError, match=r"'thrust: 15 mN' in place of 'thrust_mn: 15'"):
        design.read_case(write(tmp_path, text))
    text = BASE.replace("  altitude: 1000 km\n", "  a_km: 7378\n  e: 0.01\n")
    with pytest.raises(
        cases.CaseError,
        match=r"target: .*'semi_major_axis: 7378 km' in place of 'a_km: 7378', "
        r"and 'eccentricity: 0.01' in place of 'e: 0.01'",
    ):
        design.read_case(write(tmp_path, text))


def test_an_eccentricity_needs_its_size(tmp_path):
    text = BASE.replace("  altitude: 1000 km\n", "  altitude: 1000 km\n  eccentricity: 0.01\n")
    with pytest.raises(cases.CaseError, match="With 'altitude', the eccentricity must be 'free'"):
        design.read_case(write(tmp_path, text))
    text = BASE.replace("  altitude: 500 km\n", "  perigee_altitude: 500 km\n")
    with pytest.raises(cases.CaseError, match="start: missing key 'apogee_altitude'"):
        design.read_case(write(tmp_path, text))


# The design.


def test_the_optimum_of_lunorbit_test_17():
    t = design.fastest(case_one(0.5))
    assert t.converged and t.met
    assert t.delta_v_m_s == pytest.approx(278.4537, abs=1e-3)
    assert t.delta_v_m_s < t.edelbaum_delta_v_m_s
    # Constant thrust and specific impulse: the duration is the rocket equation's for the Δv.
    sc = t.case.spacecraft
    c = sc.exhaust_km_s
    expected = sc.mass_kg * c * (1.0 - math.exp(-t.delta_v_m_s * 1e-3 / c)) / (sc.thrust_mn * 1e-6)
    assert t.duration_days * 86400.0 == pytest.approx(expected, rel=1e-9)
    assert t.history.a_km[-1] == pytest.approx(EARTH.radius_km + 1000.0, abs=1e-3)
    assert t.history.inclination_deg[-1] == pytest.approx(53.5, abs=1e-4)
    assert t.law.costates.shape == (10, 5)
    assert t.accuracy.miss_a_m < 0.1


def test_case_one_with_j2_is_tangential():
    t = design.fastest(case_one(0.0, j2=True))
    v0 = math.sqrt(EARTH.mu_km3_s2 / (EARTH.radius_km + 500.0))
    v1 = math.sqrt(EARTH.mu_km3_s2 / (EARTH.radius_km + 1000.0))
    assert t.delta_v_m_s == pytest.approx((v0 - v1) * 1e3, rel=1e-6)
    # J2 turns the node: about 4 degrees a day at 500 km and 53 degrees, falling as the orbit rises.
    assert t.history.node_deg[-1] - t.history.node_deg[0] < -100.0


def test_a_large_plane_change_converges():
    # lunorbit spec 0028 test 20: single shooting does not converge at 5 degrees; collocation does.
    t = design.fastest(case_one(5.0))
    assert t.converged and t.met
    assert t.delta_v_m_s == pytest.approx(1044.014, abs=1e-2)


def test_the_mesh_is_refined_until_accurate():
    # With J2, 9 intervals miss by about a decimetre (lunorbit spec 0028 test 18): within the
    # default mesh tolerances (100 m), beyond a mesh tolerance of 1 cm.
    base = case_one(0.5, j2=True)
    t = design.fastest(dataclasses.replace(base, settings=design.Settings(intervals=9)))
    assert t.accuracy.refinements == 0 and t.accuracy.intervals == 9
    tight = dataclasses.replace(
        base, settings=design.Settings(intervals=9, mesh_tolerance_a_m=0.01)
    )
    t = design.fastest(tight)
    assert t.accuracy.refinements > 0
    assert t.accuracy.intervals == 9 * 2**t.accuracy.refinements
    assert t.accuracy.miss_a_m <= 0.01
    # A refined mesh starts from the coarser one's solution.
    assert len(t.solves[-1].iterations) - 1 <= 4 < len(t.solves[0].iterations) - 1
    assert design.initial_intervals(case_one(0.5)) % 9 == 0


def test_the_mesh_tolerances_read(tmp_path):
    case = write(
        tmp_path,
        BASE
        + "settings:\n  mesh_tolerances:\n    semi_major_axis: 2 km\n    inclination: 1e-4 rad\n",
    )
    s = design.read_case(case).settings
    assert s.mesh_tolerance_a_m == pytest.approx(2000.0)
    assert s.mesh_tolerance_inclination_deg == pytest.approx(math.degrees(1e-4))
    assert s.mesh_tolerance_e == 1e-5


def test_gto_to_geo():
    """lunorbit spec 0028 test 23's GTO to GEO: on its first mesh (45 intervals) the law flown
    arrives within half a metre, inside the mesh tolerances (a tenth of the target's took it to
    90)."""
    case = thrusting(design.read_case(ROOT / "cases" / "gto-geo.yaml"))
    t = design.fastest(case)
    assert t.converged and t.met
    assert t.delta_v_m_s == pytest.approx(2202.12, abs=0.05)
    assert t.history.e[-1] < 1e-6 and t.history.inclination_deg[-1] < 1e-4
    assert t.accuracy.miss_a_m <= 1.0 and t.accuracy.refinements == 0
    assert t.edelbaum_delta_v_m_s is None  # a bound between circles only
    # The node and the argument of perigee are undefined at an equatorial arrival.
    assert np.isnan(t.history.node_deg[-1]) and np.isnan(t.history.argument_of_perigee_deg[-1])
    assert np.isfinite(t.history.argument_of_perigee_deg[0])
    assert t.history.perigee_altitude_km[0] == pytest.approx(250.0, abs=1e-6)
    assert t.history.apogee_altitude_km[0] == pytest.approx(35786.0, abs=1e-6)


GTO = """kind: design
name: GTO to GEO
start:
  perigee_altitude: 250 km
  apogee_altitude: 35786 km
  inclination: 6 deg
  argument_of_perigee: 178 deg
target:
  semi_major_axis: 42164.137 km
  inclination: 0 deg
spacecraft:
  mass: 1000 kg
  thrust: 300 mN
  specific_impulse: 1600 s
"""


def test_path_constraints(tmp_path):
    """Path constraints (lunorbit spec 0028 (82), (83)): GTO to GEO's apogee climbs to 48469 km on
    the way; held below 45000 km at every point, the transfer takes longer, and the mesh is refined
    until the ceiling also holds between the points within the mesh tolerance (100 m)."""
    free = design.fastest(design.case_of(cases.load(write(tmp_path, GTO))))
    assert free.history.apogee_altitude_km.max() == pytest.approx(48468.6, abs=1.0)
    assert free.path_excursions == () and "path constraints" not in free.summary()
    text = (
        GTO + "path:\n  perigee_altitude:\n    min: 250 km\n  apogee_altitude:\n    max: 45000 km\n"
    )
    case = design.case_of(cases.load(write(tmp_path, text)))
    assert case.path.apogee_altitude_km == design.Range(None, 45000.0)
    assert case.path.perigee_altitude_km == design.Range(250.0, None)
    held = design.fastest(case)
    assert held.converged and held.met
    assert held.history.apogee_altitude_km.max() < 45000.0 + 1e-3
    assert held.history.perigee_altitude_km.min() > 250.0 - 1e-3
    assert held.duration_days > free.duration_days + 0.1
    assert [key for key, _ in held.path_excursions] == ["perigee_altitude", "apogee_altitude"]
    assert all(v <= 0.1 for _, v in held.path_excursions)  # within the mesh tolerance, km
    assert "constraints at all points (perigee altitude, apogee altitude)" in held.summary()
    out = held.write(tmp_path / "held")
    data = json.loads((out / "transfer.json").read_text())["transfer"]
    assert data["path"]["constraints"]["apogee_altitude"] == {"min": None, "max": 45000.0}
    assert data["case"]["path"]["apogee_altitude_km"]["maximum"] == 45000.0
    # The case file: a mapping of min and max; the navigation's replans refuse path constraints.
    with pytest.raises(
        cases.CaseError, match="path.apogee_altitude: expected a mapping of min and max"
    ):
        design.case_of(cases.load(write(tmp_path, GTO + "path:\n  apogee_altitude: 45000 km\n")))
    with pytest.raises(cases.CaseError, match="the max must be at least the min"):
        bad = GTO + "path:\n  eccentricity:\n    min: 0.5\n    max: 0.1\n"
        design.case_of(cases.load(write(tmp_path, bad)))
    with pytest.raises(cases.CaseError, match="path.periapsis: unknown key 'periapsis'"):
        bad = GTO + "path:\n  periapsis:\n    min: 200 km\n"
        design.case_of(cases.load(write(tmp_path, bad)))


def test_an_ellipse_with_its_perigee_given(tmp_path):
    t = design.fastest(design.read_case(case_file(tmp_path, ELLIPSE)))
    assert t.converged and t.met
    assert t.history.e[-1] == pytest.approx(0.05, abs=1e-6)
    assert t.history.argument_of_perigee_deg[-1] == pytest.approx(90.0, abs=1e-4)
    assert t.delta_v_m_s == pytest.approx(416.13, abs=0.05)


def test_a_circular_start_takes_a_perigee():
    """From a circle every perigee costs the same: the tool takes 0 degrees and says so."""
    case = dataclasses.replace(
        case_one(0.0, j2=True), target=design.Target(EARTH.radius_km + 1000.0, 53.0, 0.05)
    )
    t = design.fastest(case)
    assert t.notes and "argument of perigee" in t.notes[0]
    assert t.case.target.argument_of_perigee_deg == 0.0
    assert t.converged and t.met


# Three mistakes easily made, as regression tests.


def test_the_revolutions_counted():
    """Not each step's fraction of a revolution multiplied by the step again. Here, tangential
    thrust between circles: n = v^3 / mu with v = v0 - c ln( m0 / m( t ) ), integrated finely."""
    t = design.fastest(case_one(0.0))
    sc = t.case.spacecraft
    c = sc.exhaust_km_s
    flow = sc.thrust_mn * 1e-6 / c
    times = np.linspace(0.0, t.duration_days * 86400.0, 200001)
    v0 = math.sqrt(EARTH.mu_km3_s2 / t.case.start.a_km)
    v = v0 - c * np.log(sc.mass_kg / (sc.mass_kg - flow * times))
    n = v**3 / EARTH.mu_km3_s2
    revolutions = float(np.sum((n[1:] + n[:-1]) / 2.0 * np.diff(times))) / (2.0 * math.pi)
    assert t.revolutions == pytest.approx(revolutions, rel=1e-6)


def test_the_semi_major_axis_keeps_g():
    """A longitude estimate that takes a = p / ( 1 - f^2 ), without g^2, is wrong on this orbit."""
    x = lunorbit.transfer.averaged_state(7000.0, 0.1, 0.9, 0.3, math.radians(60.0), 150.0)
    assert abs(x[2]) > 0.05  # g is not small here
    assert lunorbit.transfer.averaged_elements(x)["a"] == pytest.approx(7000.0, abs=1e-9)


def test_the_report_of_a_target_in_a_range(tmp_path):
    """A target's element that is free or in a range has no value of its own: the report opens with
    the ends the design reached."""
    case = case_one(0.5)
    ranged = dataclasses.replace(case.target, e=None, e_range=design.Range(None, 0.01))
    t = design.fastest(dataclasses.replace(case, target=ranged))
    assert t.converged and t.history.e[-1] <= 0.01 + 1e-6
    out = t.write(tmp_path / "ranged")
    assert "The fastest transfer: a 6878 → 7378 km, e 0.0000 →" in (out / "report.html").read_text()


def test_success_is_the_solvers_status(tmp_path, capsys):
    """Success is not read from the solver's printed output: a solve stopped early says so,
    in the transfer, its summary, its file and the command's exit code."""
    t = design.fastest(case_one(5.0, max_iterations=2))
    assert not t.converged
    assert "NOT" in t.summary()
    t.write(tmp_path / "early")
    data = json.loads((tmp_path / "early" / "transfer.json").read_text())
    assert data["transfer"]["solver"]["converged"] is False
    # The diagnosis says what holds it back: a solve stopped after two iterations is not met.
    assert t.diagnosis is not None and t.diagnosis.violated
    assert data["transfer"]["solver"]["diagnosis"]["violated"][0]["name"]
    case = write(
        tmp_path,
        BASE.replace("53.5", "58") + "forces:\n  j2: false\nsettings:\n  max_iterations: 2\n",
    )
    assert main(["design", str(case), "-o", str(tmp_path / "cli")]) == 3
    printed = capsys.readouterr().out
    assert "Diagnosis of the last solve" in printed and "violated" in printed


def test_a_time_limit_answers_with_what_it_has(tmp_path):
    """LUNOPT's time limit (`settings.time_limit`): the solve stops at the
    first iteration begun after it and says why; a limit it stays within changes nothing."""
    cut = design.fastest(case_one(0.5, time_limit_s=1e-6))
    assert cut.stop == "time" and not cut.converged
    assert cut.solves[-1].stop == "time" and len(cut.solves[-1].iterations) <= 2
    assert "NOT" in cut.summary()
    free = design.fastest(case_one(0.5))
    held = design.fastest(case_one(0.5, time_limit_s=3600.0))
    assert free.stop == held.stop == "converged"
    assert (held.iterations, held.duration_days) == (free.iterations, free.duration_days)
    # The log: how the filter took each step, and no restoration or fallback in this solve.
    rows = free.solves[-1].iterations
    assert all(r.taken in ("f", "h") for r in rows[:-1]) and rows[-1].taken == ""
    assert all(r.mode == "" for r in rows)
    out = free.write(tmp_path / "r")
    assert json.loads((out / "transfer.json").read_text())["transfer"]["solver"]["stop"] == (
        "converged"
    )
    log = list(csv.DictReader((out / "iterations.csv").open()))
    assert [r["taken"] for r in log[:-1]] == [r.taken for r in rows[:-1]]
    assert "penalty" not in log[0]
    # The case file: a duration with its unit, positive.
    text = BASE + "settings:\n  time_limit: 10 min\n"
    assert design.case_of(cases.load(write(tmp_path, text))).settings.time_limit_s == 600.0
    with pytest.raises(cases.CaseError, match="time_limit"):
        design.case_of(cases.load(write(tmp_path, BASE + "settings:\n  time_limit: 0 s\n")))


def test_the_device(tmp_path, monkeypatch):
    """`settings.device` (lunorbit spec 0029): cpu by default; gpu where lunorbit has CUDA and a
    device, for continuous thrust and the fastest transfer; the machine recorded with the
    results."""
    assert design.case_of(cases.load(write(tmp_path, BASE))).settings.device == "cpu"
    with pytest.raises(
        cases.CaseError,
        match=r"settings.device: unknown choice 'tpu' \(one of: cpu, gpu\); did you mean 'cpu'\?",
    ):
        design.case_of(cases.load(write(tmp_path, BASE + "settings:\n  device: tpu\n")))
    gpu = "settings:\n  device: gpu\n"
    if not lunorbit.cuda:
        with pytest.raises(cases.CaseError, match="built without CUDA"):
            design.case_of(cases.load(write(tmp_path, BASE + gpu)))
    # The refusals by the case, whatever this machine has: a device pretended.
    with monkeypatch.context() as m:
        m.setattr(lunorbit, "cuda", True)
        m.setattr(machine, "gpus", lambda: [{"name": "a device"}])
        assert design.case_of(cases.load(write(tmp_path, BASE + gpu))).settings.device == "gpu"
        # Every transfer's points on the device (lunorbit spec 0029 increment 5): coasts, the Sun's
        # line held off, a free fraction.
        for text in (
            "operations:\n  thrust_fraction: 80 %\n",
            "operations:\n  sun_exclusion: 10 deg\n",
            "objective:\n  minimise: propellant\n  duration: 30 d\n",
        ):
            assert (
                design.case_of(cases.load(write(tmp_path, BASE + text + gpu))).settings.device
                == "gpu"
            )
        # The attitude designed with the transfer takes continuous thrust alone there.
        joint = "attitude:\n  option: joint\n"
        assert (
            design.case_of(cases.load(write(tmp_path, BASE + joint + gpu))).settings.device == "gpu"
        )
        with pytest.raises(
            cases.CaseError, match="'gpu' is not possible with 'attitude.option: joint'"
        ):
            text = "operations:\n  thrust_fraction: 80 %\n" + joint + gpu
            design.case_of(cases.load(write(tmp_path, BASE + text)))
        m.setattr(machine, "gpus", lambda: [])
        with pytest.raises(cases.CaseError, match="lunorbit found no GPU"):
            design.case_of(cases.load(write(tmp_path, BASE + gpu)))
    described = machine.describe()
    assert described["cores"] >= 1 and described["lunorbit_cuda"] == bool(lunorbit.cuda)
    t = design.fastest(case_one(0.5))
    out = t.write(tmp_path / "r")
    recorded = json.loads((out / "transfer.json").read_text())["provenance"]["machine"]
    assert recorded["cores"] == described["cores"] and recorded["gpus"] == described["gpus"]
    if machine.gpus():  # lunorbit's wheel with CUDA on a machine with a device: the host's answer
        on = design.fastest(case_one(0.5, device="gpu"))
        assert on.stop == t.stop == "converged" and on.iterations == t.iterations
        assert on.duration_days == pytest.approx(t.duration_days, rel=1e-9)


# The results and the command line.


def test_results_files(tmp_path):
    t = design.fastest(case_one(0.5))
    doc = cases.load(case_file(tmp_path, CASE1))
    out = t.write(tmp_path / "r", doc)
    data = json.loads((out / "transfer.json").read_text())
    assert data["provenance"]["lunorbit"] == lunorbit.__version__
    assert data["provenance"]["case"]["sha256"] == doc.sha256
    assert data["transfer"]["delta_v_m_s"] == pytest.approx(t.delta_v_m_s)
    assert len(data["transfer"]["law"]["costates"]) == 10
    rows = list(csv.reader((out / "history.csv").open()))
    assert rows[0] == list(design.History.COLUMNS)
    assert len(rows) - 1 == 2 * t.accuracy.intervals + 1
    assert float(rows[-1][0]) == pytest.approx(t.duration_days)
    law = list(csv.reader((out / "law.csv").open()))
    assert law[0][0] == "t_days" and len(law) == 11
    # The solver's log: every solve's iterations, a row each and one for the point it ends at.
    log = list(csv.DictReader((out / "iterations.csv").open()))
    assert len(log) == sum(len(v.iterations) for v in t.solves) == t.iterations + 1
    assert float(log[-1]["value"]) == pytest.approx(t.duration_days, rel=1e-9)
    assert float(log[-1]["infeasibility"]) <= 1.0 and float(log[-1]["stationarity"]) <= 1e-6
    assert log[0]["hessian"] in ("0", "1")
    solver = data["transfer"]["solver"]
    assert solver["solves"][0]["quantity"] == "duration, days"
    assert solver["diagnosis"]["rank"] == solver["diagnosis"]["constraints"]
    assert not solver["diagnosis"]["violated"] and not solver["diagnosis"]["dependent"]
    report = (out / "report.html").read_text()
    assert "<title>case 1, 0.5 deg</title>" in report
    assert "Plotly.newPlot" in report and "prefers-color-scheme: dark" in report
    assert "Perigee and apogee altitude" in report


def test_the_command_line(tmp_path, capsys):
    out = tmp_path / "case1"
    case = str(case_file(tmp_path, CASE1))
    assert main(["design", case, "-o", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Case 1, 500 km to 1000 km" in printed and "converged" in printed
    assert design.Iteration.HEADING in printed  # the solver's log as it solves
    assert "what holds" not in printed  # the diagnosis only where it failed, or asked for
    assert main(["design", case, "-o", str(out), "-q", "--diagnose"]) == 0
    printed = capsys.readouterr().out
    assert design.Iteration.HEADING not in printed and "the highest prices" in printed
    assert (out / "report.html").is_file()
    assert main(["check", case]) == 0


def test_the_example_on_the_command_line(tmp_path, capsys):
    """The repository's example, designed and flown with the ephemeris that comes with it."""
    out = tmp_path / "gto-geo"
    assert main(["design", str(ROOT / "cases" / "gto-geo.yaml"), "-o", str(out), "-q"]) == 0
    printed = capsys.readouterr().out
    assert "GTO to GEO: 81.026 days" in printed and "The engine is off in eclipses." in printed
    assert "Propagation in point mass and J2 with the Earth's shadow (built in)" in printed
    assert (out / "report.html").is_file() and (out / "flight.csv").is_file()


def test_units_of_the_engine():
    sc = design.Spacecraft(150.0, 15.0, 1500.0)
    assert sc.exhaust_km_s == pytest.approx(G0_KM_S2 * 1500.0)


# Coasting: a thrust fraction per revolution (lunorbit spec 0028 revision 9).


def test_the_simple_raise_reads(tmp_path):
    case = design.read_case(case_file(tmp_path, SIMPLE))
    assert case.operations.thrust_fraction == pytest.approx(0.8)
    assert case.operations.coasts == "nodes"
    assert case.target.inclination_deg == 53.1
    assert case.settings.samples is None and case.samples == 256  # the switch needs the points
    assert design.read_case(case_file(tmp_path, CASE1, "case1.yaml")).samples == 64


def small_raise(fraction: float, turn_deg: float = 0.1) -> design.Case:
    return design.Case(
        name=f"500 to 700 km, {turn_deg} deg, {fraction:.0%}",
        start=design.Orbit.circular(500.0, 53.0, 30.0),
        target=design.Target.circular(700.0, 53.0 + turn_deg),
        spacecraft=design.Spacecraft(150.0, 15.0, 1500.0),
        forces=design.Forces(j2=True),
        settings=design.Settings(nodes=6),
        operations=design.Operations(thrust_fraction=fraction, eclipses="thrust"),
    )


def test_a_coasting_transfer(tmp_path):
    """At 80 % the thrust comes in two arcs a revolution, the coasts at the antinodes; the transfer
    takes about 1 / 0.8 of the time and thrusts no longer than on throughout (its coasts fall where
    the turn gains least); the propellant goes as the time thrusting."""
    full = design.fastest(small_raise(1.0))
    coasting = design.fastest(small_raise(0.8))
    assert coasting.converged and coasting.met
    assert full.thrust is None
    p = coasting.thrust
    assert p.arcs == (2, 2, 2)
    assert p.angle == "argument of latitude"
    least = p.angle_deg[np.argmin(p.throttle[0][p.angle_deg < 180.0])]
    assert abs(least - 90.0) < 1.0
    thrusting = 0.8 * coasting.duration_days / full.duration_days
    assert 0.99 < thrusting <= 1.0 + 1e-9
    assert coasting.propellant_kg / full.propellant_kg == pytest.approx(thrusting, rel=1e-9)
    summary = coasting.summary()
    assert "The engine is on for 80 % of each revolution, in 2 thrust arcs." in summary
    assert "The coasts are halfway between the nodes." in summary
    out = coasting.write(tmp_path / "out")
    with (out / "thrust.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 720
    assert set(rows[0]) == {
        "argument_of_latitude_deg",
        "throttle_start",
        "throttle_middle",
        "throttle_end",
    }
    data = json.loads((out / "transfer.json").read_text())["transfer"]
    assert data["case"]["operations"] == {
        "thrust_fraction": 0.8,
        "coasts": "nodes",
        "thrust_fraction_min": 0.05,
        "thrust_fraction_max": 0.95,
        "eclipses": "thrust",
        "sun_exclusion_deg": 0.0,
    }
    assert data["thrust_arcs"] == [2, 2, 2]
    assert data["samples"] == 256
    report = (out / "report.html").read_text()
    assert "The thrust over a revolution" in report
    assert "thrust 80 % of each revolution" in report


# The two replans (lunorbit spec 0028 revision 10): the arrival fixed, the fraction free; the
# arrival free, the target's node drifting with J2.


def test_the_replan_cases_read(tmp_path):
    fixed = design.read_case(case_file(tmp_path, SIMPLE_FIXED))
    assert fixed.objective == design.Objective("propellant", 37.844, "one")
    assert fixed.forces == design.Forces(j3=True, drag=design.Drag(1.0, 10.0), sun=True, moon=True)
    assert fixed.start_epoch == "2027-01-01T00:00:00 TDB"
    assert (fixed.operations.thrust_fraction_min, fixed.operations.thrust_fraction_max) == (
        pytest.approx(0.5),
        pytest.approx(0.95),
    )
    assert fixed.coasting and fixed.samples == 256
    slot = design.read_case(case_file(tmp_path, SIMPLE_SLOT, "slot.yaml"))
    assert (slot.target.node_deg, slot.target.drift) == (11.4590, "j2")
    node, perigee = design.target_drift(slot)
    assert math.degrees(node) * 86400.0 == pytest.approx(-3.5934, abs=1e-4)
    assert perigee == 0.0
    simple = design.read_case(case_file(tmp_path, SIMPLE, "simple.yaml"))
    assert design.target_drift(simple) == (0.0, 0.0)


def test_the_least_propellant_for_a_duration(tmp_path):
    """At the fastest transfer's duration one free fraction finds the fastest's 80 %; with 10 % more
    time, about 80 % / 1.1, and a little less propellant."""
    fastest = design.solve(small_raise(0.8))
    timed = dataclasses.replace(
        small_raise(0.8),
        objective=design.Objective("propellant", fastest.duration_days, "one"),
    )
    same = design.solve(timed)
    assert same.converged and same.met
    assert same.fractions[0] == pytest.approx(0.8, abs=1e-5)
    assert same.propellant_kg == pytest.approx(fastest.propellant_kg, rel=1e-6)
    longer = design.solve(
        dataclasses.replace(
            timed, objective=design.Objective("propellant", 1.1 * fastest.duration_days, "one")
        )
    )
    assert longer.fractions[0] == pytest.approx(0.8 / 1.1, abs=0.01)
    assert longer.propellant_kg < fastest.propellant_kg
    assert longer.thrust.arcs == (2, 2, 2)
    assert "uses the least propellant for" in longer.summary()
    with pytest.raises(design.DesignError, match="design.solve"):
        design.fastest(timed)
    out = longer.write(tmp_path / "out")
    data = json.loads((out / "transfer.json").read_text())["transfer"]
    assert data["fractions"] == [pytest.approx(longer.fractions[0])]
    assert "the least propellant for" in (out / "report.html").read_text()


def test_a_drifting_plane_met_late_costs_more():
    """The target's node given where the free transfer arrives, drifting back to the start: the same
    transfer. A weaker engine arrives later, where the plane has gone further: it costs more than
    the same engine with the node free."""
    free = design.solve(small_raise(1.0))
    case = small_raise(1.0)
    rate, _ = design.target_drift(
        dataclasses.replace(case, target=dataclasses.replace(case.target, node_deg=0.0))
    )
    node = free.history.node_deg[-1] - math.degrees(rate) * free.duration_days * 86400.0
    slot = dataclasses.replace(case, target=dataclasses.replace(case.target, node_deg=node))
    same = design.solve(slot)
    assert same.duration_days == pytest.approx(free.duration_days, rel=1e-6)
    weaker = dataclasses.replace(slot.spacecraft, thrust_mn=13.5)
    late = design.solve(dataclasses.replace(slot, spacecraft=weaker))
    late_free = design.solve(dataclasses.replace(case, spacecraft=weaker))
    assert late.met and late_free.met
    assert late.delta_v_m_s > late_free.delta_v_m_s


def test_a_free_start_node(tmp_path):
    """The start's node free, the launcher's to deliver: the slot case's target plane was given
    where a start at 30 deg arrives, so the design finds 30 deg again in one solve (lunorbit's start
    as a boundary, its node free, against the target's drifting plane), as fast as the transfer with
    the target's node free. Without a target node it takes 0 deg and says so."""
    text = SIMPLE_SLOT.replace("node: 30 deg", "node: free")
    path = tmp_path / "slot-free.yaml"
    path.write_text(text)
    case = design.read_case(path)
    assert case.start.node_deg is None
    case = dataclasses.replace(case, settings=design.Settings(samples=64))
    setup = design.setup_of(case)
    assert setup.start is not None and setup.start.raan is None
    t = design.solve(case)
    assert t.start_node_free and t.met
    assert t.case.start.node_deg == pytest.approx(30.0, abs=0.01)
    assert "The ascending node of the start is free" in t.notes[-1]
    rate, _ = design.target_drift(t.case)
    arrival = t.case.target.node_deg + math.degrees(rate * t.duration_days * 86400)
    assert t.history.node_deg[-1] % 360 == pytest.approx(arrival % 360, abs=1e-4)
    loose = dataclasses.replace(case, target=dataclasses.replace(case.target, node_deg=None))
    anywhere = design.solve(loose)
    assert anywhere.case.start.node_deg == 0.0
    assert "All the start nodes cost almost the same" in anywhere.notes[-1]
    # The Sun and the Moon make the start's node matter, though little: 2e-5 between 30 and 0 deg.
    assert t.duration_days == pytest.approx(anywhere.duration_days, rel=1e-4)
    # One solve; the transfer solved from the node found is the same.
    assert len(t.solves) == 1
    fixed = design.solve(t.case)
    assert not fixed.start_node_free
    assert fixed.duration_days == pytest.approx(t.duration_days, rel=1e-7)
    assert fixed.law.costates == pytest.approx(t.law.costates, abs=1e-5)
    assert fixed.history.node_deg == pytest.approx(t.history.node_deg, abs=1e-4)
    # Both nodes free: no setup (every start node is as good); solve takes 0 deg.
    with pytest.raises(design.DesignError, match="are both free"):
        design.setup_of(loose)


def test_free_and_ranged_target_elements(tmp_path):
    """lunorbit spec 0028 (58): a target's a, e and inclination each a value, `free`, or a range of
    `min` and `max`. An inclination range that holds the start's asks no turn: the raise alone."""
    text = BASE.replace(
        "  inclination: 53.5 deg\nspacecraft",
        "  inclination:\n    min: 52.9 deg\n    max: 53.2 deg\nspacecraft",
    )
    case = design.read_case(write(tmp_path, text))
    t = case.target
    assert t.inclination_deg is None
    assert t.inclination_range_deg == design.Range(52.9, 53.2)
    assert t.aimed(case.start) == (pytest.approx(t.a_km), 0.0, 53.0)
    within = design.solve(case)
    alone = design.solve(
        dataclasses.replace(
            case, target=dataclasses.replace(t, inclination_deg=53.0, inclination_range_deg=None)
        )
    )
    assert within.converged and within.met
    assert within.duration_days == pytest.approx(alone.duration_days, rel=1e-6)
    assert 52.9 <= within.history.inclination_deg[-1] <= 53.2
    assert "i 52.9000° to 53.2000°" in reports._target_text(t, case.body.radius_km)
    # An eccentricity of at most 0.05, the argument of perigee free: GTO to an orbit near GEO.
    gto = as_before((ROOT / "cases" / "gto-geo.yaml").read_text())
    gto = gto.replace(
        "  semi_major_axis: 42164.137 km\n",
        "  semi_major_axis: 42164.137 km\n  eccentricity:\n    max: 0.05\n",
    )
    path = tmp_path / "near-geo.yaml"
    path.write_text(gto)
    near = design.read_case(path)
    assert near.target.e is None and near.target.e_range == design.Range(None, 0.05)
    s = design.setup_of(near)
    assert s.target.e is None and s.target.e_max == pytest.approx(0.05)
    # Free elements, and the errors of a range.
    free = design.read_case(write(tmp_path, BASE.replace("altitude: 1000 km", "altitude: free")))
    assert free.target.a_km is None and free.target.a_range_km is None
    for bad, message in (
        ("altitude:\n    max: 900 km\n    min: 1000 km", "the max must be at least the min"),
        ("altitude:\n    kind: x", "unknown"),
    ):
        with pytest.raises(cases.CaseError, match=message):
            design.read_case(write(tmp_path, BASE.replace("altitude: 1000 km", bad)))


# J3 and drag in the average (lunorbit spec 0028 revision 22).


def test_j3_and_drag_read_into_the_averaged_model(tmp_path):
    case = design.read_case(
        write(
            tmp_path,
            BASE + "forces:\n  j3: true\n  drag:\n    cd: 2.2\n    area: 1.5 m^2\n"
            "    reference_height: 400 km\n",
        )
    )
    f = case.forces
    assert f.j2 and f.j3
    assert f.drag == design.Drag(2.2, 1.5, 400.0, 6.967e-13, 63.822)
    model = design.setup_of(case).model
    assert model.j3 == EARTH.j3
    assert model.drag.cd_area == pytest.approx(2.2 * 1.5e-6)
    assert model.drag.reference_density == pytest.approx(6.967e-4)
    assert model.drag.rotation == EARTH.rotation_rad_s
    assert model.drag.flattening == EARTH.flattening
    # A replan's model and another fraction keep the forces.
    kept = design.with_fraction(model, 0.7)
    assert kept.j3 == model.j3 and kept.drag.cd_area == model.drag.cd_area
    plain = design.setup_of(dataclasses.replace(case, forces=design.Forces())).model
    assert plain.j3 == 0.0 and plain.drag is None


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("forces:\n  drag:\n    area: 1 m^2\n", "forces.drag: missing key 'cd'"),
        ("forces:\n  drag:\n    cd: 2.2\n    area: 0 m^2\n", "forces.drag.area"),
        ("forces:\n  drag:\n    cd: 2.2\n    area: 1 m^2\n    model: msis\n", "forces.drag"),
    ],
)
def test_drag_errors_name_the_place(tmp_path, text, message):
    with pytest.raises(cases.CaseError, match=message):
        design.read_case(write(tmp_path, BASE + text))


def test_drag_slows_a_raise():
    # 500 km to 600 km (about 8 days): the drag at 500 km (c_D 2.2, 1 m^2, 150 kg) costs the raise
    # some time, a fraction of a per cent; J3 adds the eccentricity's forcing the law then cancels.
    base = design.Case(
        name="small raise",
        start=design.Orbit.circular(500.0, 53.0, 30.0),
        target=design.Target.circular(600.0, 53.1),
        spacecraft=design.Spacecraft(150.0, 15.0, 1500.0),
        settings=design.Settings(nodes=4, samples=64, refine=False),
        operations=design.Operations(eclipses="thrust"),
    )
    plain = design.solve(base)
    forced = design.solve(
        dataclasses.replace(base, forces=design.Forces(j3=True, drag=design.Drag(2.2, 1.0)))
    )
    assert plain.converged and plain.met and forced.converged and forced.met
    longer = forced.duration_days / plain.duration_days - 1.0
    assert 5e-4 < longer < 1e-2
    assert forced.propellant_kg > plain.propellant_kg


# The Sun and the Moon in the average (lunorbit spec 0028 revision 23).


def test_the_sun_and_the_moon_at_the_start_epoch(tmp_path):
    text = BASE.replace(
        "  inclination: 53 deg\ntarget:",
        "  inclination: 53 deg\n  epoch: 2027-03-01T00:00:00 TDB\ntarget:",
    )
    case = design.read_case(write(tmp_path, text + "forces:\n  sun: true\n  moon: true\n"))
    assert case.epoch == case.start_epoch == "2027-03-01T00:00:00 TDB"
    assert case.forces.sun and case.forces.moon
    bodies = design.setup_of(case).model.bodies
    assert bodies.epoch == lunorbit.Epoch("2027-03-01T00:00:00 TDB")
    assert bodies.sun_gm > 1e11 and bodies.moon_gm > 4900.0
    # A flight without its own epoch starts at the transfer's; another is refused.
    flown = design.read_case(write(tmp_path, text + "flight:\n  model: j2\n"))
    assert flown.flight.epoch == "2027-03-01T00:00:00 TDB"
    with pytest.raises(cases.CaseError, match="flight.epoch"):
        design.read_case(write(tmp_path, text + "flight:\n  epoch: 2027-01-01T00:00:00 TDB\n"))
    # Without the case's epoch, the flight's, then 2027-01-01.
    plain = design.read_case(write(tmp_path, BASE + "forces:\n  moon: true\n"))
    assert plain.start_epoch == "2027-01-01T00:00:00 TDB"
    assert design.setup_of(plain).model.bodies.sun_gm == 0.0


def test_the_thrust_line_held_off_the_sun_s_line(tmp_path):
    """lunorbit spec 0028 (88) to (90): the thrust at least 10 deg from the Sun line, a path
    constraint, 256 points by default; GTO to GEO from 2027-01-01, warm from the design without it
    (its first solve), at ten law nodes (four cannot turn around the Sun's line: 211 s to run out
    of iterations, not tested), no shorter than without it, the summary says so; the flight in
    dynamics flies it."""
    small = "settings:\n  nodes: 10\n  intervals: 18\n  refine: false\n"
    zone = "operations:\n  eclipses: thrust\n  sun_exclusion: 10 deg\n"
    case = design.read_case(write(tmp_path, GTO + zone + small))
    assert case.operations.excluding and case.operations.sun_exclusion_deg == 10.0
    assert case.samples == 256
    setup = design.setup_of(case)
    bodies = design.averaged_bodies(case)  # the Sun's place, without its pull
    assert setup.model.sun_exclusion == 0.0 and bodies is not None and bodies.sun_gm == 0.0
    assert [c.function for c in setup.path] == ["sun_angle"]
    assert setup.path[0].min == pytest.approx(math.radians(10.0))
    # Held at the law's nodes, then refined in rounds (lunorbit spec 0028 (91), (92)).
    assert list(setup.path[0].places) == pytest.approx([j / 9 for j in range(10)])
    assert case.settings.place_rounds == 12
    plain = design.read_case(write(tmp_path, GTO + "operations:\n  eclipses: thrust\n" + small))
    assert not plain.operations.excluding and plain.samples == 64
    without = design.solve(plain)
    with_zone = design.solve(case)
    assert with_zone.met and with_zone.converged
    assert "without the Sun exclusion" in with_zone.solves[0].label
    assert not any("cannot keep the thrust away" in n for n in with_zone.notes)
    assert with_zone.duration_days >= without.duration_days * (1 - 1e-9)
    assert "The thrust is at least 10 deg from the Sun line." in with_zone.summary()
    assert dict(with_zone.path_excursions).keys() == {"sun_exclusion"}
    assert any(n.startswith("The Sun exclusion applies at") for n in with_zone.notes)
    with pytest.raises(cases.CaseError, match="operations.sun_exclusion"):
        design.read_case(write(tmp_path, GTO + "operations:\n  sun_exclusion: 70 deg\n"))
    assert design.read_case(write(tmp_path, GTO + zone + "flight:\n  model: j2\n")).flight


def test_the_engine_off_in_eclipses(tmp_path):
    """lunorbit spec 0028 (74) to (76): the engine off in the Earth's shadow: the Sun's place at the
    start's epoch without its pull, 256 points, longer than thrusting through it; the profile dark
    in the shadow; the built-in J2 flight refused (it has no shadow)."""
    shadowed = design.read_case(write(tmp_path, BASE + "operations:\n  eclipses: coast\n"))
    assert shadowed.operations.shadowed and shadowed.samples == 256
    model = design.setup_of(shadowed).model
    assert model.eclipses and model.bodies.sun_gm == 0.0
    assert model.bodies.epoch == lunorbit.Epoch("2027-01-01T00:00:00 TDB")
    # The first mesh sized for the light (lunorbit spec 0028 (77)): about two thirds of it at the
    # start.
    plain = design.read_case(write(tmp_path, BASE))
    assert 0.55 < design.light_share(shadowed) < 0.75 and design.light_share(plain) == 1.0
    ratio = design.expected_duration_days(shadowed) / design.expected_duration_days(plain)
    assert ratio == pytest.approx(1.0 / design.light_share(shadowed))
    lit = design.solve(plain)
    dark = design.solve(shadowed)
    assert dark.met and dark.converged
    assert dark.duration_days > 1.2 * lit.duration_days
    assert (
        dark.thrust is not None and min(dark.thrust.throttle[0]) < 0.01
    )  # the Sun 29 deg off the plane
    # The built-in J2 flight takes the Earth's shadow with it (DE432s's Sun: flown in test_flown).
    built_in = design.read_case(
        write(tmp_path, BASE + "operations:\n  eclipses: coast\nflight:\n  model: j2\n")
    )
    assert built_in.flight.model == "j2" and built_in.operations.shadowed
    # The defaults: the engine off in eclipses, a fraction per node.
    raw = tmp_path / "raw.yaml"
    raw.write_text(BASE + "objective:\n  minimise: propellant\n  duration: 40 d\n")
    defaults = design.read_case(raw)
    assert defaults.operations.eclipses == "coast" and defaults.objective.fraction == "nodes"
    assert design.Operations().shadowed and design.Objective().fraction == "nodes"
    with pytest.raises(cases.CaseError, match="operations.eclipses"):
        design.read_case(write(tmp_path, BASE + "operations:\n  eclipses: sometimes\n"))
