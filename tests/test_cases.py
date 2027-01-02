# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Case files read by their kinds' tables (`luneor.tables`, lunorbit's `config`): block style
only, units in the values by lunorbit's grammar, every error found at once and located by line and
column, unknown keys refused with "did you mean", keys of the older form shown their new line."""

import json
from pathlib import Path

import pytest
from lunorbit import config

from luneor import cases, cli, design, tables
from tests.helpers import HAVE_DATA

ROOT = Path(__file__).resolve().parent.parent

START = "kind: design\nstart:\n  altitude: 500 km\n  inclination: 53 deg\n"
CASE = (
    START + "target:\n  altitude: 550 km\n  inclination: 53 deg\n"
    "spacecraft:\n  mass: 100 kg\n  thrust: 15 mN\n  specific_impulse: 1500 s\n"
)


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "case.yaml"
    path.write_text(text)
    return path


def read(tmp_path: Path, text: str) -> config.Values:
    return cases.read(cases.load(write(tmp_path, text)), tables.DESIGN_CASE)


def messages(tmp_path: Path, text: str) -> list[str]:
    with pytest.raises(cases.CaseError) as e:
        read(tmp_path, text)
    assert str(e.value) == "\n".join(str(x) for x in e.value.errors)
    return [str(x) for x in e.value.errors]


def test_block_style_reads(tmp_path):
    doc = cases.load(write(tmp_path, CASE))
    assert doc.kind == "design"
    assert len(doc.sha256) == 64
    v = cases.read(doc, tables.DESIGN_CASE)
    assert v["start"]["altitude"] == 500.0
    assert v["start"].chosen("size") == "altitude"
    assert v["spacecraft"]["thrust"] == 15.0
    assert v["operations"]["thrust_fraction"] == 1.0  # a section left out: its defaults
    assert v["flight"] is None  # an optional one: none


def test_a_number_without_a_dot(tmp_path):
    # YAML 1.1 (PyYAML) reads 1e-7 as text; a number is a number however it is written.
    v = read(tmp_path, CASE + "settings:\n  mesh_tolerances:\n    eccentricity: 1e-7\n")
    assert v["settings"]["mesh_tolerances"]["eccentricity"] == 1e-7


@pytest.mark.parametrize(
    ("text", "place"),
    [(CASE + "path:\n  eccentricity: {max: 0.1}\n", "13:3"), (CASE + "x:\n  - [1, 2]\n", "13:5")],
)
def test_flow_style_is_refused_at_its_place(tmp_path, text, place):
    found = messages(tmp_path, text)
    assert any(m.startswith(f"{tmp_path / 'case.yaml'}:{place}: config: flow style") for m in found)


def test_not_a_mapping(tmp_path):
    with pytest.raises(cases.CaseError, match="a mapping of sections"):
        cases.load(write(tmp_path, "- 1\n- 2\n"))


def test_every_error_at_once_and_located(tmp_path):
    text = (
        "kind: design\nstart:\n  altitude: -5 km\n  inclination: 30 m\n"
        "target:\n  altitude: 550\n  inclination: 53 deg\n"
        "spacecraft:\n  mass: 100 kg\n  thrust: 15 mN\n  specific_impulse: 1500 s\n"
        "  thrus: 1 mN\n"
    )
    found = [m.removeprefix(f"{tmp_path / 'case.yaml'}:") for m in messages(tmp_path, text)]
    assert found == [
        "3:13: config: start.altitude: -5 km must be greater than 0 km",
        "4:16: config: start.inclination: unit 'm' is a length, expected an angle (deg)",
        "6:13: config: target.altitude: '550' needs a unit of length (km)",
        "12:3: config: spacecraft.thrus: unknown key 'thrus' (expected: mass, thrust, "
        "specific_impulse); did you mean 'thrust'?",
    ]


def test_a_check_across_keys_is_located(tmp_path):
    text = CASE.replace(
        "  altitude: 550 km\n", "  perigee_altitude: 600 km\n  apogee_altitude: 550 km\n"
    )
    with pytest.raises(cases.CaseError) as e:
        design.case_of(cases.load(write(tmp_path, text)))
    assert str(e.value) == (
        f"{tmp_path / 'case.yaml'}:7:20: config: target.apogee_altitude: "
        "550 km must be at least the perigee altitude, 600 km"
    )
    assert e.value.errors[0].path == "target.apogee_altitude"


def test_one_way_of_an_orbit_size(tmp_path):
    found = messages(tmp_path, START + "  semi_major_axis: 7000 km\n" + CASE[len(START) :])
    assert any(
        "start.semi_major_axis: give one of 'altitude', 'perigee_altitude', 'semi_major_axis'" in m
        for m in found
    )


def test_keys_of_the_older_form_show_the_new_line(tmp_path):
    doc = cases.load(write(tmp_path, "kind: design\nstart:\n  altitude_km: 500\n"))
    with pytest.raises(
        cases.CaseError,
        match=r"start: the unit must be in the value, not in the key. Write 'altitude: 500 km' "
        r"in place of 'altitude_km: 500'",
    ):
        design.case_of(doc)


def test_data_is_read_by_the_same_rules(tmp_path):
    # A case given as data (a form's values, a sweep's point): the same values, errors by path.
    data = cases.load(write(tmp_path, CASE)).data
    document = cases.document_of(data, tmp_path / "case.yaml")
    assert design.case_of(document) == design.case_of(cases.load(tmp_path / "case.yaml"))
    data["spacecraft"]["mass"] = "100 m"
    with pytest.raises(cases.CaseError) as e:
        design.case_of(cases.document_of(data, tmp_path / "form.yaml"))
    assert str(e.value) == (
        f"{tmp_path / 'form.yaml'}: config: spacecraft.mass: unit 'm' is a length, expected a "
        "mass (kg)"
    )


def test_every_kind_has_its_reader():
    assert set(cli.KINDS) == set(tables.KINDS)


def test_every_case_file_reads():
    for path in sorted((ROOT / "cases").glob("*.yaml")):
        document = cases.load(path)
        cases.read(document, tables.KINDS)  # by its kind's table
        if "\nbody: moon\n" in path.read_text() and not HAVE_DATA:
            continue  # about the Moon its constants are the flight universe's data
        cli.KINDS[document.kind](document)


@pytest.mark.parametrize("kind", sorted(tables.KINDS))
def test_schema(kind, capsys):
    assert cli.main(["schema", kind]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert schema["$schema"].startswith("https://json-schema.org/")
    assert "kind" in schema["properties"]
