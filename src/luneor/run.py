# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""A design case carried out (docs/guide/design.md): the case designed, its law flown and the
transfer solved again in the full dynamics where the case says so, and its figures read back from
its files. `carry_out` is the whole sequence, what `luneor design` runs; the design itself is
`luneor.design`'s."""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from luneor import attitude, cases, design, flown, resolved

#: A design's numbers in its results directory (`design.Transfer.write`).
TRANSFER_FILE = "transfer.json"

#: The figures a design may have, by the design's own names (`figures`).
FIGURES = (
    "duration_days",
    "delta_v_m_s",
    "propellant_kg",
    "final_mass_kg",
    "revolutions",
    "thrust_fraction_percent",
    "start_node_deg",
    "flown_a_m",
    "flown_e",
    "flown_inclination_deg",
    "flown_node_deg",
    "resolved_duration_days",
    "resolved_propellant_kg",
    "attitude_unsolved",
    "optimum",
    "iterations",
    "seconds",
)


@dataclass(frozen=True)
class Outcome:
    """A case carried out: the transfer, its law flown, the transfer solved again in the flight's
    model (none where the case does not ask, or the target was not met), and what went wrong after
    the design."""

    transfer: design.Transfer
    flight: flown.Flown | None = None
    again: resolved.Resolved | None = None
    error: str | None = None


def carry_out(
    case: design.Case,
    stage: Callable[[str], None] | None = None,
    iterations: Callable[[design.Solve, design.Iteration], None] | None = None,
    attitudes: Callable[[attitude.PointSolve, int], None] | None = None,
    again: Callable[[Any], None] | None = None,
) -> Outcome:
    """Designs a case, then flies its law and solves it again where its flight section says so.
    `stage` hears each stage as it begins, `iterations` and `attitudes` the design's solves
    (`design.solve`), `again` the iterations of the solve in the full dynamics. A design that fails
    raises; a flight or a second solve that fails is the outcome's `error`."""

    def says(text: str) -> None:
        if stage is not None:
            stage(text)

    transfer = design.solve(case, progress=stage, iterations=iterations, attitudes=attitudes)
    flight = transfer.case.flight
    if flight is None or not transfer.met:
        return Outcome(transfer)
    says("flying the law in its model")
    try:
        result = flown.fly(transfer)
    except design.DesignError as e:
        return Outcome(transfer, error=f"the flight failed: {e}")
    if flight.resolve is None:
        return Outcome(transfer, result)
    says("solving again in the full dynamics (multiple shooting)")
    try:
        return Outcome(transfer, result, resolved.resolve(transfer, progress=again))
    except design.DesignError as e:
        return Outcome(transfer, result, error=f"solving again in the full dynamics failed: {e}")


def expect(document: cases.Document) -> list[tuple[str, float, str]]:
    """What the first guess expects of a case: names, values and units, for the form beside it."""
    case = design.case_of(document)
    rate, _ = design.target_drift(case)
    out: list[tuple[str, float, str]] = [
        ("Duration", design.expected_duration_days(case), "d"),
        ("Δv", design.expected_delta_v_m_s(case), "m/s"),
        ("Mesh", case.settings.intervals or design.initial_intervals(case), "intervals"),
        ("Law", case.settings.nodes, "nodes"),
        ("Averaged over", case.samples, "points a revolution"),
    ]
    if rate:
        out.append(("Target's plane drifts", math.degrees(rate) * 86400.0, "deg a day"))
    return [(name, value, unit) for name, value, unit in out if math.isfinite(value)]


def _thrust_fraction(transfer: dict[str, Any]) -> float:
    """The thrust fraction's mean over the transfer's time: the free one found, linear between the
    law's nodes, else the operations'."""
    f = transfer.get("fractions") or []
    if not f:
        operations = transfer["case"].get("operations") or {}
        return float(operations.get("thrust_fraction", 1.0))
    if len(f) == 1:
        return float(f[0])
    t = transfer["law"]["t_days"]
    return float(np.trapezoid(f, t) / (t[-1] - t[0]))


def _solving(path: Path) -> tuple[int, float] | None:
    """The iterations of the design's solves and their time, from iterations.csv. A solve in
    rounds (the Sun exclusion's places added) counts both from nothing again in each."""
    if not path.is_file():
        return None
    ends: list[tuple[int, float]] = []
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            end = int(row["iteration"]), float(row["seconds"])
            if end[0] == 0 or not ends:
                ends.append(end)
            ends[-1] = end
    return (sum(n for n, _ in ends), sum(s for _, s in ends)) if ends else None


def figures(folder: Path) -> dict[str, Any]:
    """The figures of a design, those it has, from its files."""
    content = json.loads((folder / TRANSFER_FILE).read_text(encoding="utf-8"))
    t = content["transfer"]
    solver = t["solver"]
    values: dict[str, Any] = {
        name: t[name]
        for name in (
            "duration_days",
            "delta_v_m_s",
            "propellant_kg",
            "final_mass_kg",
            "revolutions",
        )
    }
    values["thrust_fraction_percent"] = 100.0 * _thrust_fraction(t)
    stop = solver.get("stop") or "not converged"
    values["optimum"] = "yes" if solver["converged"] else f"no, stopped: {stop}"
    solving = _solving(folder / "iterations.csv")
    values["iterations"], values["seconds"] = solving or (int(solver["iterations"]), None)
    if t.get("start_node_free"):
        values["start_node_deg"] = t["case"]["start"]["node_deg"]
    if profile := t.get("attitude"):
        values["attitude_unsolved"] = profile["points"] - profile["converged"]
    off = (content.get("flight") or {}).get("reached_minus_target") or {}
    values.update({f"flown_{name}": value for name, value in off.items()})
    if again := content.get("resolved"):
        values["resolved_duration_days"] = again["duration_days"]
        values["resolved_propellant_kg"] = again["propellant_kg"]
    return {k: v for k, v in values.items() if v is not None and k in FIGURES}
