# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The attitude along a designed transfer (lunorbit spec 0029): the case's attitude section, the
profile after the design (option 1) and its solves' records, the transfer and the attitude designed
together (option 2), and attitude.json."""

import csv
import json
import math

import lunorbit
import pytest

from luneor import attitude, cases, design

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
operations:
  eclipses: thrust
"""


def write(tmp_path, text: str):
    path = tmp_path / "case.yaml"
    path.write_text(text)
    return path


def test_the_profile(tmp_path):
    text = GTO + "attitude:\n  intervals: 16\n  points: 9\n"
    case = design.case_of(cases.load(write(tmp_path, text)))
    assert case.attitude == attitude.Attitude(intervals=16, points=9)
    heard = []
    t = design.solve(case, attitudes=lambda solve, count: heard.append((solve, count)))
    assert t.converged and t.met
    p = t.attitude
    assert p is not None and len(p.points) == 9
    # Each point's solve heard once as it ended, with the number of points; its record kept.
    assert sorted(v.point for v, _ in heard) == list(range(9)) and {n for _, n in heard} == {9}
    solves = p.solves()
    assert [v.index for v in solves] == [q.index for q in p.points]
    assert sorted(heard, key=lambda h: h[0].point)[3][0] == solves[3]
    for v in solves:
        assert v.converged and v.met and v.stop == "converged"
        assert v.iterations >= 1 and v.evaluations > v.iterations and v.seconds > 0.0
        assert v.infeasibility <= 1.0
    assert p.seconds is not None and p.seconds > 0.0
    assert solves[0].line().startswith("      1      0.000")
    assert p.points[0].day == 0.0 and p.points[-1].day == pytest.approx(t.duration_days)
    s = p.summary()
    assert s["mean_power"] > 0.99 and s["pointing_rad"] < 1e-6
    # Between the mesh's points +Z is within the mesh's cone, one and a half at most.
    assert s["midpoint_pointing_rad"] < 1.5 * lunorbit.transfer.mesh_cone(16)
    assert s["max_rate_deg_s"] <= 0.5 * (1 + 1e-9)
    assert "Attitude (profile, 0.5 deg/s, 0.01 deg/s^2)" in t.summary()
    assert f"9 solves and {s['iterations']} iterations. All converged." in t.summary()
    out = t.write(tmp_path / "out")
    data = json.loads((out / "attitude.json").read_text())
    assert data["option"] == "profile" and data["limits"]["rate_deg_s"] == pytest.approx(0.5)
    assert len(data["points"]) == 9
    assert data["summary"]["converged"] == 9
    assert data["summary"]["iterations"] == sum(v.iterations for v in solves)
    assert data["points"][3]["solve"] == solves[3].to_dict()
    # Each point's iterations: a row each, the last its record's.
    with (out / "attitude_iterations.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == list(attitude.ITERATION_COLUMNS)
    assert len(rows) == sum(v.iterations + 1 for v in solves)
    last = [r for r in rows if r["point"] == "3"][-1]
    assert int(last["index"]) == solves[3].index and int(last["iteration"]) == solves[3].iterations
    assert float(last["stationarity"]) == solves[3].stationarity
    assert last["hessian"] in ("0", "1")
    nodes = data["points"][3]["nodes"]
    assert set(nodes) == {
        "time_min",
        "true_longitude_deg",
        "yaw_deg",
        "ideal_yaw_deg",
        "rates_deg_s",
        "accelerations_deg_s2",
        "power",
        "thrust_weight",
        "position_km",
        "thrust",
        "body_y",
        "body_z",
    }
    assert all(len(v) == 32 for v in nodes.values())
    assert len(nodes["position_km"][0]) == 3
    # The thrust on throughout: every node's weight 1, no coast to leave the law on.
    assert set(nodes["thrust_weight"]) == {1.0}
    assert s["coasting_points"] == 0 and s["coast_pointing_rad"] == 0.0
    assert data["points"][3]["coasting_share"] == 0.0
    assert (out / "attitude.csv").read_text().count("\n") == 10
    with (out / "attitude.csv").open() as f:
        row = list(csv.DictReader(f))[3]
    assert (row["stop"], int(row["iterations"])) == ("converged", solves[3].iterations)
    summary = json.loads((out / "transfer.json").read_text())["transfer"]["attitude"]
    assert summary["points"] == 9


def test_the_profile_within_each_solve_s_limits(tmp_path):
    """The case's settings.max_iterations (and time_limit) bound each design point's attitude solve
    as they bound the transfer's: one iteration a point, and the points stop there (or the
    feasibility fallback LUNOPT runs after them finishes one)."""
    text = GTO + "attitude:\n  intervals: 16\n  points: 3\n"
    t = design.fastest(design.case_of(cases.load(write(tmp_path, text))))
    limited = design.fastest(
        design.case_of(
            cases.load(
                write(
                    tmp_path, text.replace("attitude:", "settings:\n  max_iterations: 1\nattitude:")
                )
            )
        )
    )
    assert all(p.revolution.converged for p in t.attitude.points)
    assert any(p.revolution.stop == "iterations" for p in limited.attitude.points)


def test_a_law_the_body_cannot_follow(tmp_path):
    """lunorbit's spec 0029 (38): a profile point whose pointing asks more than the body reaches
    across its thrust axis is answered at once, unsolved, "infeasible", with what it asks."""
    text = GTO + "attitude:\n  intervals: 16\n  points: 3\n"
    t = design.fastest(design.case_of(cases.load(write(tmp_path, text))))
    solves = t.attitude.solves()
    assert all(v.converged and not v.refused for v in solves)
    asked = solves[0].demand
    assert asked is not None and 0.0 < asked.rate_deg_s < asked.reach_deg_s
    assert asked.reach_deg_s == pytest.approx(math.sqrt(2.0) * 0.5)  # the default 0.5 deg/s an axis
    assert not asked.coast and asked.duration_min > 0.0
    assert t.attitude.summary()["refused"] == 0 and "cannot follow" not in t.summary()
    # A body a hundredth as fast as that point's law turns: every point refused, none solved.
    slow = f"{text}  rate_limit: {0.01 * min(v.demand.rate_deg_s for v in solves):.3e} deg/s\n"
    r = design.fastest(design.case_of(cases.load(write(tmp_path, slow))))
    assert r.converged  # the design's own solve: the attitude does not change it
    for v in r.attitude.solves():
        assert v.refused and not v.converged and not v.met
        assert (v.stop, v.iterations) == ("infeasible", 0)
        assert v.demand.rate_deg_s > 1.01 * v.demand.reach_deg_s
        assert v.line().endswith(f"infeasible: {v.demand.text()}")
        assert "with the engine on, and the spacecraft can turn" in v.demand.text()
    assert r.attitude.summary()["refused"] == 3
    assert "At 3 points, the spacecraft cannot follow the thrust law" in r.summary()
    out = r.write(tmp_path / "out")
    data = json.loads((out / "attitude.json").read_text())
    assert data["summary"]["refused"] == 3
    first = data["points"][0]["solve"]
    assert first["refused"] and first["stop"] == "infeasible"
    assert first["demand"]["rate_deg_s"] == r.attitude.solves()[0].demand.rate_deg_s
    assert first["demand"]["coast"] is False
    with (out / "attitude.csv").open() as f:
        row = next(csv.DictReader(f))
    assert row["refused"] == "True" and float(row["asked_deg_s"]) > float(row["reach_deg_s"])


def test_the_transfer_and_the_attitude_together(tmp_path):
    """Option 2 (the attitude's limits constrain the costates and change the thrust law as needed):
    a body too slow for the law at the GTO's perigee."""
    text = GTO + (
        "attitude:\n  option: joint\n  rate_limit: 0.04 deg/s\n  acceleration_limit: 1e-4 deg/s^2\n"
        "  intervals: 8\nsettings:\n  nodes: 4\n  intervals: 6\n  refine: false\n"
    )
    t = design.fastest(design.case_of(cases.load(write(tmp_path, text))))
    assert t.met
    p = t.attitude
    assert len(p.points) == 13
    s = p.summary()
    assert s["max_rate_deg_s"] <= 0.04 * (1 + 1e-9) and s["pointing_rad"] < 1e-6
    assert s["midpoint_pointing_rad"] < 1.5 * lunorbit.transfer.mesh_cone(8)
    assert t.duration_days >= s["alone_duration_days"] * (1 - 1e-9)
    assert [v.label for v in t.solves][-1].endswith("with the attitude")
    # The points were solved with the transfer: its verdict theirs, no solve of their own.
    assert s["converged"] == (13 if t.converged else 0)
    assert p.solves() == [] and s["iterations"] is None
    out = t.write(tmp_path / "out")
    assert not (out / "attitude_iterations.csv").exists()
    point = json.loads((out / "attitude.json").read_text())["points"][0]
    assert point["solve"] is None and point["converged"] == t.converged


COASTING = GTO.replace(
    "  eclipses: thrust\n", "  eclipses: thrust\n  thrust_fraction: 80 %\n  coasts: effectivity\n"
)
SMALL = "settings:\n  nodes: 4\n  intervals: 6\n  refine: false\n  samples: 64\n"


def test_the_coasts_in_the_profile(tmp_path):
    """With coasts (lunorbit spec 0029 increment 4: during a coast the attitude is free, and the
    pointing must already be right when the thrust starts): +Z on the law wherever the
    engine thrusts, free on the coasts. The thrust on for 80 % of each revolution, the coasts where
    it is least effective."""
    text = COASTING + SMALL + "attitude:\n  intervals: 16\n  points: 5\n"
    t = design.fastest(design.case_of(cases.load(write(tmp_path, text))))
    assert t.met
    p = t.attitude
    assert p is not None and len(p.points) == 5
    s = p.summary()
    assert s["coasting_points"] >= 1 and s["pointing_rad"] < 1e-4
    shares = [q.coasting_share() for q in p.points]
    assert all(0.0 <= v < 0.5 for v in shares) and max(shares) > 0.05
    assert f"In the coasts of {s['coasting_points']} points" in t.summary()
    out = t.write(tmp_path / "out")
    data = json.loads((out / "attitude.json").read_text())
    assert data["summary"]["coasting_points"] == s["coasting_points"]
    for k, q in enumerate(data["points"]):
        weights = q["nodes"]["thrust_weight"]
        assert len(weights) == 32 and min(weights) >= 0.0 and max(weights) <= 1.0
        assert q["coasting_share"] == pytest.approx(shares[k])
        assert (min(weights) < attitude.THRUSTING) == (q["coasting_share"] > 0.0)
        assert q["coast_pointing_rad"] <= s["coast_pointing_rad"]
    with (out / "attitude.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert float(rows[0]["coasting_share"]) == pytest.approx(shares[0])
    assert float(rows[0]["coast_pointing_rad"]) == p.points[0].revolution.coast_pointing


@pytest.mark.parametrize(
    "operations",
    [
        "  eclipses: thrust\n  thrust_fraction: 80 %\n  coasts: effectivity\n",
        "  eclipses: coast\n",
    ],
    ids=["a thrust fraction", "eclipses"],
)
def test_the_coasts_with_the_transfer(tmp_path, operations):
    """Option 2 with coasts: a thrust fraction, and the engine off in eclipses."""
    text = (
        GTO.replace("  eclipses: thrust\n", operations)
        + SMALL
        + "attitude:\n  option: joint\n  intervals: 8\n"
    )
    heard = []
    t = design.solve(
        design.case_of(cases.load(write(tmp_path, text))),
        attitudes=lambda solve, count: heard.append((solve, count)),
    )
    assert t.met
    p = t.attitude
    assert p is not None and len(p.points) == 13
    # Each point's attitude alone, the joint solve's first guess, heard as it ends (lunorbit
    # 0.52.0).
    assert sorted(s.index for s, _ in heard) == list(range(13))
    assert {count for _, count in heard} == {13}
    assert all(s.iterations > 0 and math.isfinite(s.day) for s, _ in heard)
    s = p.summary()
    assert s["pointing_rad"] < 1e-4
    assert s["max_rate_deg_s"] <= 0.5 * (1 + 1e-9)
    assert t.duration_days >= s["alone_duration_days"] * (1 - 1e-6)
    assert [v.label for v in t.solves][-1].endswith("with the attitude")
    # The coasts show in the thrust's weight (no node lies deep in a shadow at this mesh: 0.1).
    weights = [w for q in p.points for w in q.revolution.weights]
    assert min(weights) < 0.5 and max(weights) > 1.0 - 1e-9


def test_the_case_section(tmp_path):
    with pytest.raises(
        cases.CaseError,
        match=r"attitude.option: unknown choice 'nested' \(one of: profile, joint\)",
    ):
        design.case_of(cases.load(write(tmp_path, GTO + "attitude:\n  option: nested\n")))
    with pytest.raises(cases.CaseError, match="attitude.limit: unknown key 'limit'"):
        design.case_of(cases.load(write(tmp_path, GTO + "attitude:\n  limit: 1 deg/s\n")))
    a = design.case_of(
        cases.load(write(tmp_path, GTO + "attitude:\n  rate_limit: 0.1 deg/s\n"))
    ).attitude
    assert a.rate_limit_rad_s == pytest.approx(math.radians(0.1))
    # A section left at its defaults: the bare key, in block style, read back as the defaults.
    text = cases.dump({**cases.load(write(tmp_path, GTO)).data, "attitude": {}})
    assert "attitude:\n" in text and "{}" not in text
    assert design.case_of(cases.load(write(tmp_path, text))).attitude == attitude.Attitude()
    assert attitude.kept(5, 9) == [0, 1, 2, 3, 4]
    assert attitude.kept(145, 5) == [0, 36, 72, 108, 144]
