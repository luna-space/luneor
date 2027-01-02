# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Do all the calculations of a design case.

`carry_out` does the same steps as the command `luneor design`:

- It designs the transfer.
- If the case has a flight, it propagates the thrust law in the model of the flight.
- If the flight has the section `resolve`, it solves the transfer again in this model.

Example:
    from luneor import design, run

    outcome = run.carry_out(design.read_case("cases/gto-geo.yaml"))
    print(outcome.transfer.summary())
    if outcome.flight is not None:
        print(outcome.flight.summary())
    outcome.transfer.write("results/gto-geo", flown=outcome.flight, resolved=outcome.again)
"""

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
    """The results of a design case.

    Attributes:
        transfer: The designed transfer.
        flight: The flight of the thrust law. It is `None` if the case has no flight, if the
            transfer does not reach the target, or if the propagation failed.
        again: The transfer that multiple shooting found in the model of the flight. It is `None` if
            the case does not ask for it, or if there is no result.
        error: The message of a propagation or a multiple shooting that failed. If there was no
            error, it is `None`.
    """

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
    """Design a transfer, and then do the steps that the flight of the case asks for.

    Arguments:
        case: The case.
        stage: A function that luneor calls at the start of each stage, with a text.
        iterations: A function that luneor calls after each iteration of the design. See
            `luneor.design.solve`.
        attitudes: A function that luneor calls each time that the attitude at one point is
            complete. See `luneor.design.solve`.
        again: A function that lunorbit calls after each iteration of the multiple shooting, with a
            `lunorbit.problem.SqpIteration`.

    Returns:
        The results. If a step after the design fails, the function does not raise an error, and
        `Outcome.error` contains the message.

    Raises:
        luneor.design.DesignError: The design failed.
    """

    def says(text: str) -> None:
        if stage is not None:
            stage(text)

    transfer = design.solve(case, progress=stage, iterations=iterations, attitudes=attitudes)
    flight = transfer.case.flight
    if flight is None or not transfer.met:
        return Outcome(transfer)
    says("propagating the thrust law in the model of the flight")
    try:
        result = flown.fly(transfer)
    except design.DesignError as e:
        return Outcome(transfer, error=str(e))
    if flight.resolve is None:
        return Outcome(transfer, result)
    says("solving again in the full dynamics (multiple shooting)")
    try:
        return Outcome(transfer, result, resolved.resolve(transfer, progress=again))
    except design.DesignError as e:
        return Outcome(transfer, result, error=str(e))


def expect(document: cases.Document) -> list[tuple[str, float, str]]:
    """Return estimates for a case before the design.

    Arguments:
        document: The parsed case file.

    Returns:
        The name, the value and the unit of each estimate, for example the duration, the Δv and the
        number of mesh intervals.

    Raises:
        luneor.cases.CaseError: The case has an error.
    """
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
    """Return the numbers of a design from its results directory.

    Arguments:
        folder: The directory that `Transfer.write` or the command `luneor design` wrote.

    Returns:
        A dictionary with the numbers that the design has. `FIGURES` contains all the possible
        names.
    """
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
