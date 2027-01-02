# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The designed law flown in a model's dynamics: the case's
flight section, case 1 and GTO to GEO flown on J2 against lunorbit's spec 0028 test 25, the results
and the command line; GTO to GEO in the full model where its data are fetched."""

import csv
import dataclasses
import json
import math
from pathlib import Path

import numpy as np
import pytest

from luneor import cases, design, flown
from luneor.cli import main
from tests.helpers import CASE1, ELLIPSE, case_file

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FULL = ROOT / "models" / "full.yaml"
HAVE_DATA = all(
    (DATA / name).is_file()
    for name in (
        "de432s.bsp",
        "tab5.2a.txt",
        "tab5.2b.txt",
        "tab5.2d.txt",
        "EIGEN-5C.gfc",
        "finals2000A.all",
    )
)

BASE = """kind: design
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
"""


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


@pytest.fixture(scope="module")
def case_one_file(tmp_path_factory) -> Path:
    """Case 1 (0.5 degrees, J2, its law flown on J2) as a case file."""
    return case_file(tmp_path_factory.mktemp("case1"), CASE1, "case1.yaml")


@pytest.fixture(scope="module")
def case_one(case_one_file) -> design.Transfer:
    """Case 1's design."""
    return design.fastest(design.read_case(case_one_file))


# The case file.


def test_the_flight_section_reads(tmp_path):
    case = design.read_case(write(tmp_path, BASE + "flight:\n  epoch: 2027-03-01T00:00:00 TDB\n"))
    assert case.flight == design.Flight(epoch="2027-03-01T00:00:00 TDB")
    assert case.flight.model == "j2"
    assert design.read_case(write(tmp_path, BASE)).flight is None
    # A model file relative to the case file.
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "m.yaml").write_text("schema_version: 1\n")
    case = design.read_case(write(tmp_path, BASE + "flight:\n  model: models/m.yaml\n"))
    assert case.flight.model == str((tmp_path / "models" / "m.yaml").resolve())


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("flight:\n  model: none.yaml\n", r"flight.model: the file .*none.yaml does not exist"),
        (
            "flight:\n  epoch: 2027-03-01T00:00:00 UTC\n",
            r"flight.epoch: '2027-03-01T00:00:00 UTC': an epoch in TDB",
        ),
        ("flight:\n  phase: 3\n", r"flight.phase: unknown key 'phase'"),
        ("flight:\n  true_longitude: 3\n", r"flight.true_longitude: '3' needs a unit of angle"),
    ],
)
def test_flight_errors_name_the_place(tmp_path, extra, message):
    with pytest.raises(cases.CaseError, match=message):
        design.read_case(write(tmp_path, BASE + extra))


# Flights on J2 (lunorbit spec 0028 test 25).


def test_case_one_flown_on_j2(case_one):
    f = flown.fly(case_one)
    assert f.model == "point mass and J2 (built in)"
    assert f.frame.startswith("ICRF (")
    assert f.start_iterations <= 6
    assert len(f.t_days) == 460
    a, e, i = f.last()
    # The averaged dynamics' error, about 3.5 m of a a day (the law on the osculating elements).
    assert -130.0 < a < -100.0
    # The thrust's forced eccentricity where it starts, 2 F / (m n v) = 2.4e-5.
    assert 1.5e-5 < e < 3e-5
    assert abs(i) < 5e-4
    miss = f.reached_minus_target()
    assert set(miss) == {"a_m", "e", "inclination_deg"}
    assert abs(miss["a_m"]) < 200.0 and abs(miss["inclination_deg"]) < 1e-3
    # The start's osculating state, in ICRF (the frame is ICRF's here), is about the mean orbit.
    assert np.linalg.norm(f.start_icrf[:3]) == pytest.approx(case_one.case.start.a_km, rel=1e-3)
    assert f.start_osculating.inclination_deg == pytest.approx(53.0, abs=0.05)
    assert "Propagation in point mass and J2" in f.summary()


def test_gto_to_geo_flown_on_j2():
    t = design.fastest(thrusting(design.read_case(ROOT / "cases" / "gto-geo.yaml")))
    f = flown.fly(t)
    assert len(f.t_days) == 109
    # Within 1e-3 of the raise at every revolution; the orbit reached carries the thrust's
    # short-period terms where it stops (43.8 km of a, 1.1e-3 of e).
    assert np.max(np.abs(f.difference_a_m)) < 1e-3 * 17768e3
    assert np.max(np.abs(f.difference_inclination_deg)) < 6e-3
    miss = f.reached_minus_designed()
    assert miss["a_m"] == pytest.approx(43.8e3, abs=1e3)
    assert abs(miss["e"]) < 3e-3
    # Equatorial: no node, no argument of perigee in the orbit reached's target differences.
    assert set(f.reached_minus_target()) == {"a_m", "e", "inclination_deg"}


def test_the_target_perigee_against_the_orbit_reached(tmp_path):
    t = design.fastest(design.read_case(case_file(tmp_path, ELLIPSE)))
    f = flown.fly(t)
    miss = f.reached_minus_target()
    assert abs(miss["argument_of_perigee_deg"]) < 0.5
    assert abs(miss["e"]) < 1e-4


def test_the_models_span_covers_the_coasts_at_either_end(case_one_file):
    """The averaging's coasts take a revolution and a quarter: three days beyond the flight up to
    GEO, two revolutions of the larger orbit beyond (a spiral out to 100 000 km flew off the
    span)."""
    case = design.read_case(case_one_file)
    assert flown.margin_days(case) == flown.MARGIN_DAYS
    far = dataclasses.replace(case, target=dataclasses.replace(case.target, a_km=100_000.0))
    period = 2.0 * math.pi * math.sqrt(100_000.0**3 / case.body.mu_km3_s2) / 86400.0
    assert flown.margin_days(far) == pytest.approx(2.0 * period)
    assert 7.2 < flown.margin_days(far) < 7.3


def test_a_case_without_a_flight_is_not_flown(case_one):
    with pytest.raises(design.DesignError, match="the case has no flight"):
        flown.fly(
            dataclasses.replace(case_one, case=dataclasses.replace(case_one.case, flight=None))
        )


def test_a_model_file_without_its_data(case_one, tmp_path):
    model = tmp_path / "models" / "full.yaml"
    model.parent.mkdir()
    model.write_text(FULL.read_text())
    flight = design.Flight(model=str(model))
    with pytest.raises(design.DesignError, match=r"cannot open .*fetch_data.py"):
        flown.fly(case_one, flight)


# The results and the command line.


def test_results_with_the_flight(case_one, case_one_file, tmp_path):
    f = flown.fly(case_one)
    out = case_one.write(tmp_path / "r", cases.load(case_one_file), f)
    data = json.loads((out / "transfer.json").read_text())
    assert data["flight"]["revolutions"] == len(f.t_days)
    assert data["flight"]["reached_minus_target"]["a_m"] == pytest.approx(
        f.reached_minus_target()["a_m"]
    )
    assert len(data["flight"]["start"]["icrf_km_km_s"]) == 6
    assert data["transfer"]["case"]["flight"]["model"] == "j2"
    rows = list(csv.reader((out / "flight.csv").open()))
    assert rows[0] == list(flown.Flown.COLUMNS)
    assert len(rows) - 1 == len(f.t_days)
    assert float(rows[-1][0]) == pytest.approx(f.t_days[-1])
    report = (out / "report.html").read_text()
    assert "<h2>The flight</h2>" in report and "Reached − target" in report
    # The charts' titles are in plotly's JSON, non-ASCII escaped.
    assert "Flight \\u2212 design: semi-major axis" in report
    assert "flight.csv" in report


def test_the_command_line_flies(case_one_file, tmp_path, capsys):
    out = tmp_path / "case1"
    assert main(["design", str(case_one_file), "-o", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Propagation in point mass and J2" in printed and "flight.csv" in printed
    assert (out / "flight.csv").is_file()


# The full model, where its data are fetched (scripts/fetch_data.py).


@pytest.mark.skipif(
    not HAVE_DATA, reason="data/ has not the full model's data (scripts/fetch_data.py)"
)
def test_gto_to_geo_in_the_full_model():
    case = thrusting(design.read_case(ROOT / "cases" / "gto-geo.yaml"))
    case = dataclasses.replace(
        case, flight=design.Flight(model=str(FULL), epoch="2027-01-01T00:00:00 TDB")
    )
    f = flown.fly(design.fastest(case))
    assert f.frame == "the equator of the Earth at the start"
    assert f.start_iterations <= 10
    assert len(f.t_days) == 109
    # The Sun and the Moon move e and i (lunorbit spec 0028 test 25): within a few per mille of e,
    # a few tenths of a degree, tens of km.
    miss = f.reached_minus_target()
    assert abs(miss["a_m"]) < 100e3
    assert abs(miss["e"]) < 1e-2
    assert abs(miss["inclination_deg"]) < 0.5
    assert math.isnan(f.reached.node_deg) or f.reached.inclination_deg > 1e-4


@pytest.mark.skipif(
    not flown.de432s().is_file(), reason="data/ has not DE432s (scripts/fetch_data.py)"
)
def test_the_built_in_flight_in_the_earths_shadow(tmp_path):
    """With the engine off in eclipses the built-in J2 flight takes the Earth's shadow with it
    (DE432s's Sun, lunorbit spec 0028 (76)): the law flown follows its design."""
    text = BASE.replace("target:", "operations:\n  eclipses: coast\ntarget:", 1)
    case = design.read_case(write(tmp_path, text + "flight:\n  model: j2\n"))
    assert case.operations.shadowed
    f = flown.fly(design.fastest(case))
    assert "with the Earth's shadow" in f.summary()
    a, e, i = f.last()
    assert abs(a) < 1e-3 * 500e3
