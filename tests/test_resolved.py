# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The design solved again in its flight's model by multiple shooting (lunorbit spec 0030): the
case's `flight.resolve`, a small raise on J2 against its
design, the cases the shooting cannot take, the results and the command line."""

import csv
import dataclasses
import json
from pathlib import Path

import pytest

from luneor import cases, design, flown, resolved, run
from luneor.cli import main
from tests.helpers import needs_data

SMALL = """kind: design
start:
  altitude: 500 km
  inclination: 53 deg
  node: 30 deg
target:
  altitude: 560 km
  inclination: 53.05 deg
spacecraft:
  mass: 150 kg
  thrust: 15 mN
  specific_impulse: 1500 s
operations:
  eclipses: thrust
settings:
  nodes: 4
  intervals: 12
flight:
  model: j2
  resolve:
    segment: 1 d
    stages: 2
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "case.yaml"
    path.write_text(text)
    return path


def case_of(tmp_path: Path, text: str) -> design.Case:
    return design.case_of(cases.load(write(tmp_path, text)))


def test_the_case_section(tmp_path):
    r = case_of(tmp_path, SMALL).flight.resolve
    assert r == design.Resolve(segment_days=1.0, stages=2)
    bare = case_of(tmp_path, SMALL.replace("    segment: 1 d\n    stages: 2\n", ""))
    assert bare.flight.resolve == design.Resolve()
    assert case_of(tmp_path, SMALL.split("  resolve:")[0]).flight.resolve is None
    with pytest.raises(cases.CaseError, match="flight.resolve.segments: unknown key 'segments'"):
        case_of(tmp_path, SMALL.replace("segment: 1 d", "segments: 3"))
    with pytest.raises(cases.CaseError, match="flight.resolve.stages"):
        case_of(tmp_path, SMALL.replace("stages: 2", "stages: 0"))


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            (
                "operations:\n  eclipses: thrust\n",
                "operations:\n  eclipses: thrust\n  thrust_fraction: 80 %\n  coasts: effectivity\n",
            ),
            "only coasts at the nodes",
        ),
        (
            ("settings:\n", "objective:\n  minimise: propellant\n  duration: 5 d\nsettings:\n"),
            "only the fastest transfer",
        ),
    ],
    ids=["effectivity", "least propellant"],
)
def test_what_the_shooting_cannot_take(tmp_path, change, reason):
    """Refused before anything is solved again, with the reason."""
    case = case_of(tmp_path, SMALL.replace(*change))
    assert resolved.refusal(case) is not None and reason in resolved.refusal(case)


def test_a_small_raise_solved_again(tmp_path, monkeypatch):
    """500 km to 560 km on J2: the full dynamics' transfer meets the target within minutes of the
    design's duration, its law's nodes near the design's; the results written."""
    case = case_of(tmp_path, SMALL)
    transfer = design.solve(case)
    assert transfer.met
    heard = []
    r = resolved.resolve(transfer, progress=heard.append)
    assert r.met, r.stop
    assert r.stop in ("converged", "feasible")
    assert abs(r.duration_days - transfer.duration_days) * 24.0 < 0.5
    assert abs(r.propellant_kg - transfer.propellant_kg) < 2e-3
    assert r.law_turn_deg < 1.0
    assert r.stages == 2 and r.segments >= 3
    assert len(heard) == len(r.history) > 0
    assert abs(r.arrival.a_km - 6938.137) < 0.2
    assert "Solution in point mass and J2 (built in)" in r.summary()
    out = transfer.write(tmp_path / "out", None, None, r)
    content = json.loads((out / "transfer.json").read_text())
    assert content["resolved"]["met"] and content["resolved"]["stages"] == 2
    # The command's exit status: 3 where this solve misses the target, though the design reaches it.
    for met, status in ((True, 0), (False, 3)):
        done = run.Outcome(transfer, None, dataclasses.replace(r, met=met))
        monkeypatch.setattr(run, "carry_out", lambda *_, _done=done, **__: _done)
        command = [
            "design",
            str(tmp_path / "case.yaml"),
            "--quiet",
            "--out",
            str(tmp_path / "again"),
        ]
        assert main(command) == status
    with (out / "resolved_iterations.csv").open() as f:
        rows = list(csv.reader(f))
    assert rows[0] == list(resolved.Resolved.COLUMNS) and len(rows) == len(r.history) + 1
    assert "Solved again in the full dynamics" in (out / "report.html").read_text()


@needs_data
def test_a_small_raise_with_eclipses_solved_again(tmp_path):
    """The same raise with the engine off in the Earth's shadow (lunorbit spec 0041):
    the built-in j2 flight has the shadow; the solve meets the target with the engine on about two
    thirds of the time, within an hour of the design's duration, its propellant the engine's flow
    over its time on; the law flown by the engine's own switch, its mass the engine's."""
    case = case_of(tmp_path, SMALL.replace("eclipses: thrust", "eclipses: coast"))
    assert resolved.refusal(case) is None
    transfer = design.solve(case)
    assert transfer.met
    r = resolved.resolve(transfer)
    assert r.met, r.stop
    assert 0.5 < r.on_share < 0.9
    assert abs(r.duration_days - transfer.duration_days) * 24.0 < 1.0
    flow = 15e-6 / (9.80665e-3 * 1500.0)  # kg/s
    on = r.on_share * r.duration_days * 86400.0
    assert r.propellant_kg == pytest.approx(flow * on, abs=1e-5)  # the defects' tolerance
    assert "The engine is on for" in r.summary()
    f = flown.fly(transfer)
    assert f.switch == "engine" and 0.5 < f.on_days / f.t_end_days() < 0.9
    assert f.end_mass_kg == pytest.approx(150.0 - flow * f.on_days * 86400.0, abs=1e-9)
    assert "The engine is off in the shadow" in f.summary()


def test_the_command_line(tmp_path, capsys):
    out = tmp_path / "results"
    assert main(["design", str(write(tmp_path, SMALL)), "-o", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "solving again in the full dynamics (multiple shooting)" in printed
    assert "Solution in point mass and J2 (built in), by multiple shooting" in printed
    assert (out / "resolved_iterations.csv").is_file()
    # A case the shooting cannot take: the design written, the refusal said, exit 2 (coasts by
    # the effectivity: no data files needed, as on the CI's runner).
    refused = SMALL.replace(
        "eclipses: thrust\n", "eclipses: thrust\n  thrust_fraction: 80 %\n  coasts: effectivity\n"
    )
    assert main(["design", str(write(tmp_path, refused)), "-o", str(tmp_path / "r2")]) == 2
    assert "only coasts at the nodes" in capsys.readouterr().err
