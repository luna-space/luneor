# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Sweeps: a design case solved over a grid of its values.

A sweep takes a design case and varies some of its values, every combination of them (a grid),
each point a design of its own, and its law flown where the sweep asks. The variables are keys of
the case file as written (`spacecraft.thrust`, `target.altitude`, `flight.epoch`), their values
with units, listed or spaced evenly:

    kind: sweep
    name: GTO to GEO over thrust and mass
    design: gto-geo.yaml
    variables:
      - key: spacecraft.thrust
        values:
          - 200 mN
          - 300 mN
          - 400 mN
      - key: spacecraft.mass
        from: 800 kg
        to: 1200 kg
        count: 5

In Python:

    from luneor import sweeps

    sweep = sweeps.read_sweep("cases/gto-geo-sweep.yaml")
    result = sweeps.run(sweep)
    result.write("results/gto-geo-sweep")

The points run in processes, the cores shared among them (lunorbit's answers do not depend on the
number of threads).
"""

from __future__ import annotations

import copy
import itertools
import math
import multiprocessing
import re
import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import lunorbit
from lunorbit import config

from luneor import cases, design, tables
from luneor.results import Results, cores, provenance, single_threaded_workers

KIND = tables.SWEEP

_NUMBER = re.compile(r"\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*(.*?)\s*")
_EPOCH = re.compile(r"\s*(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s+(\w+)\s*")
#: Time scales without leap seconds: an even spacing of epochs is a calendar's.
UNIFORM_SCALES = ("TDB", "TT", "TAI", "GPS")


@dataclass(frozen=True)
class Variable:
    """A value of the case varied: its key in the case file (dotted) and its values as written.

    kind: "number" (each value a number with the unit `unit`, or without one), "epoch" (each an
        epoch in the time scale `unit`), or "text".
    numbers: each value in `unit` (numbers only).
    """

    key: str
    values: tuple[Any, ...]
    kind: str = "text"
    unit: str = ""
    numbers: tuple[float, ...] = ()

    @property
    def label(self) -> str:
        """The key with its unit, as a column's or an axis's title."""
        return f"{self.key} [{self.unit}]" if self.unit else self.key

    @classmethod
    def of(cls, key: str, values: Sequence[Any]) -> Variable:
        """A variable of values as a case file has them: numbers with one unit (converted to the
        first value's), epochs in one time scale, or text."""
        values = tuple(values)
        texts = [str(v) for v in values]
        epochs = [_EPOCH.fullmatch(t) for t in texts]
        if all(epochs) and len({m.group(2) for m in epochs}) == 1:
            return cls(key, values, "epoch", epochs[0].group(2))
        numbers = [_NUMBER.fullmatch(t) for t in texts]
        if all(numbers):
            unit = numbers[0].group(2)
            try:
                converted = tuple(_in_unit(t, unit) for t in texts)
            except ValueError:
                return cls(key, values)
            if not unit and any(m.group(2) for m in numbers):
                return cls(key, values)
            return cls(key, values, "number", unit, converted)
        return cls(key, values)

    def axis_values(self) -> list[Any]:
        """The values on a chart's axis: numbers, epochs as ISO text (without their scale), or
        the text."""
        if self.kind == "number":
            return list(self.numbers)
        if self.kind == "epoch":
            return [_EPOCH.fullmatch(str(v)).group(1) for v in self.values]
        return [str(v) for v in self.values]

    def column(self, k: int) -> float | str:
        """The k-th value in a table: the number in `unit`, else as written."""
        return self.numbers[k] if self.kind == "number" else str(self.values[k])


def _in_unit(text: str, unit: str) -> float:
    """A value as written in `unit`: lunorbit's grammar, a bare number, or a percentage ("80 %")."""
    if unit == "%":
        m = _NUMBER.fullmatch(text)
        if m is None or m.group(2) != "%":
            raise ValueError(f"'{text}': a percentage")
        return float(m.group(1))
    if not unit:
        return float(text)
    return lunorbit.quantity(text, unit)


def spaced(start: str, end: str, count: int) -> list[str]:
    """`count` values evenly from `start` to `end`, both included: numbers with a unit (in the
    start's unit), or epochs in a time scale without leap seconds."""
    if count < 2:
        raise ValueError(f"count {count}: at least 2")
    first, last = _EPOCH.fullmatch(start), _EPOCH.fullmatch(end)
    number = _NUMBER.fullmatch(start)
    if not first and number:
        unit = number.group(2)
        a = float(number.group(1))
        b = _in_unit(end, unit)
        return [f"{a + (b - a) * k / (count - 1):.12g} {unit}".rstrip() for k in range(count)]
    if not (first and last):
        raise ValueError(f"'{start}' to '{end}': numbers with a unit, or two epochs")
    scale = first.group(2)
    if last.group(2) != scale:
        raise ValueError(f"'{start}' to '{end}': two time scales")
    if scale not in UNIFORM_SCALES:
        raise ValueError(
            f"epochs in {scale}: spaced evenly only in a scale without leap seconds "
            f"({', '.join(UNIFORM_SCALES)})"
        )
    t0, t1 = (datetime.fromisoformat(m.group(1)) for m in (first, last))
    step = (t1 - t0) / (count - 1)
    out = []
    for k in range(count):
        t = t0 + step * k
        text = t.isoformat(timespec="microseconds" if t.microsecond else "seconds")
        out.append(f"{text} {scale}")
    return out


@dataclass(frozen=True)
class Point:
    """A point of the grid: its values (one per variable, as written) and its design case."""

    index: int
    values: tuple[Any, ...]
    case: design.Case


@dataclass(frozen=True)
class Sweep:
    """A sweep: the variables, the grid's points, whether each point's law is flown, the
    processes (0: one per core), and whether each point's full results are written."""

    name: str
    variables: tuple[Variable, ...]
    points: tuple[Point, ...]
    fly: bool = False
    processes: int = 0
    details: bool = False
    base: dict[str, str] | None = None  # the base case file: path and SHA-256


def _set(data: dict[str, Any], key: str, value: Any) -> None:
    """Sets a dotted key of a case file's data, making the sections on the way."""
    parts = key.split(".")
    node = data
    for k, part in enumerate(parts[:-1]):
        child = node.setdefault(part, {})
        if not isinstance(child, dict):
            raise ValueError(f"{'.'.join(parts[: k + 1])} is a value, not a section")
        node = child
    if isinstance(node.get(parts[-1]), dict):
        raise ValueError(f"{key} is a section: vary one of its values")
    node[parts[-1]] = value


def grid(
    base: cases.Document, variables: Sequence[Variable], where: str | None = None
) -> list[Point]:
    """The design case of every combination of the variables' values (the first varying
    slowest), each read from the base case file with the values set. Errors name the point and
    `where` (the sweep file) if given."""
    name = base.data.get("name") or base.path.stem
    points = []
    for index, values in enumerate(itertools.product(*(v.values for v in variables))):
        data = copy.deepcopy(base.data)
        label = ", ".join(f"{v.key} {value}" for v, value in zip(variables, values, strict=True))
        data["name"] = f"{name} ({label})"
        try:
            for variable, value in zip(variables, values, strict=True):
                _set(data, variable.key, value)
            case = design.case_of(cases.Document(base.path, base.sha256, data))
        except (ValueError, cases.CaseError) as e:
            prefix = f"{where}: " if where else ""
            raise cases.CaseError(f"{prefix}point {index} ({label}): {e}") from e
        points.append(Point(index, tuple(values), case))
    return points


def _variable(s: config.Values, raw: dict[str, Any]) -> Variable:
    """A variable as its table read it (`tables.VARIABLE`); its listed values as the file's data
    has them (a number a number), to be set into the design case's data."""
    key = s["key"]
    if not re.fullmatch(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*", key):
        raise cases.fail(
            s, "key", f"a dotted key of the design case ('spacecraft.thrust'), not {key!r}"
        )
    if s.chosen("values") == "values":
        values = list(raw["values"])
    else:
        try:
            values = spaced(s["from"], s["to"], s["count"])
        except ValueError as e:
            raise cases.fail(s, "from", str(e)) from None
    if len(set(map(str, values))) != len(values):
        raise cases.fail(s, "values", "a value twice")
    return Variable.of(key, values)


def _base(top: config.Values, document: cases.Document) -> cases.Document:
    """The design case swept: a case file (relative to the sweep's) or the case in place, read
    (its errors its own)."""
    design_ = top["design"]
    if isinstance(design_, str):
        path = Path(design_)
        base = cases.load(path if path.is_absolute() else document.path.parent / path)
        design.case_of(base)
        return base
    data = copy.deepcopy(document.data["design"])
    data.setdefault("kind", design.KIND)
    base = cases.Document(document.path, document.sha256, data)
    design.case_from(design_, base)
    return base


def sweep_of(document: cases.Document) -> Sweep:
    """The sweep of a parsed case file (`kind: sweep`), read by its table (`tables.SWEEP_CASE`):
    every point's case read and checked."""
    if isinstance(in_place := document.data.get("design"), dict):
        cases.refuse_renamed(
            cases.Document(document.path, document.sha256, in_place),
            design.RENAMED,
            design.RENAMED_IN,
        )
    top = cases.read(document, tables.SWEEP_CASE)
    base = _base(top, document)
    fly = top["fly"]
    raw = document.data["variables"]
    variables = [_variable(s, raw[k]) for k, s in enumerate(top["variables"])]
    keys = [v.key for v in variables]
    if len(set(keys)) != len(keys):
        raise cases.fail(top, "variables", "a key twice")
    for v in variables:
        if v.key.startswith("flight.") and not fly:
            raise cases.fail(
                top,
                "fly",
                f"{v.key} varies but the law is not flown (fly: true): every point would be the "
                "same design",
            )
    if fly and "flight" not in base.data:
        raise cases.fail(top, "fly", "the design case has no flight section: where to fly the law")
    points = grid(base, variables, str(document.path))
    return Sweep(
        name=top["name"] or document.path.stem,
        variables=tuple(variables),
        points=tuple(points),
        fly=fly,
        processes=top["processes"],
        details=top["details"],
        base={"path": str(base.path), "sha256": base.sha256},
    )


def read_sweep(path: str | Path) -> Sweep:
    """Reads a sweep case file."""
    return sweep_of(cases.load(path))


# Running the points.


@dataclass(frozen=True)
class Outcome:
    """A point's design: its numbers, the solver's status, the orbit reached against the target
    where its law was flown, the error where the design failed outright, the time it took."""

    index: int
    values: tuple[Any, ...]
    duration_days: float = math.nan
    delta_v_m_s: float = math.nan
    propellant_kg: float = math.nan
    final_mass_kg: float = math.nan
    revolutions: float = math.nan
    converged: bool = False
    met: bool = False
    iterations: int = 0
    intervals: int = 0
    reached_minus_target: dict[str, float] | None = None
    error: str = ""
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        """Converged, the target met, and flown where asked."""
        return self.converged and self.met and not self.error


def _solve(point: Point, fly: bool, threads: int | None, details: str | None) -> Outcome:
    """One point (in a worker process, or inline)."""
    from luneor import flown  # the worker imports what it needs

    clock = time.perf_counter()
    case = point.case
    if threads is not None:
        case = replace(case, settings=replace(case.settings, threads=threads))
    try:
        t = design.solve(case)
    except design.DesignError as e:
        return Outcome(point.index, point.values, error=str(e), seconds=time.perf_counter() - clock)
    result, error = None, ""
    if fly and t.met:
        try:
            result = flown.fly(t)
        except design.DesignError as e:
            error = str(e)
    if details is not None:
        t.write(details, None, result)
    return Outcome(
        index=point.index,
        values=point.values,
        duration_days=t.duration_days,
        delta_v_m_s=t.delta_v_m_s,
        propellant_kg=t.propellant_kg,
        final_mass_kg=t.final_mass_kg,
        revolutions=t.revolutions,
        converged=t.converged,
        met=t.met,
        iterations=t.iterations,
        intervals=t.accuracy.intervals,
        reached_minus_target=None if result is None else result.reached_minus_target(),
        error=error,
        seconds=time.perf_counter() - clock,
    )


def run(
    sweep: Sweep, processes: int | None = None, details: str | Path | None = None
) -> SweepResult:
    """Every point of the sweep: in `processes` worker processes (None: the sweep's; 0: 80 % of the
    cores, at most one per point), the cores shared among them; with one process, inline on the
    case's threads. With `details`, each point's full results go to details/<index> (the design
    tool's directory)."""
    clock = time.perf_counter()
    machine = cores()
    count = sweep.processes if processes is None else processes
    count = min(count or machine, len(sweep.points))
    where = [
        None if details is None else str(Path(details) / f"{p.index:03d}") for p in sweep.points
    ]
    if count <= 1:
        outcomes = [_solve(p, sweep.fly, None, d) for p, d in zip(sweep.points, where, strict=True)]
    else:
        # Spawned, not forked: lunorbit's threads do not survive a fork.
        single_threaded_workers()
        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=count, mp_context=context) as pool:
            futures = [
                pool.submit(_solve, p, sweep.fly, max(1, machine // count), d)
                for p, d in zip(sweep.points, where, strict=True)
            ]
            outcomes = [f.result() for f in futures]
    return SweepResult(sweep, tuple(outcomes), count, time.perf_counter() - clock)


#: The outputs of a point: attribute, title, unit, the format of its value.
OUTPUTS = (
    ("duration_days", "Duration", "days", ".3f"),
    ("delta_v_m_s", "Δv", "m/s", ".2f"),
    ("propellant_kg", "Propellant", "kg", ".4f"),
    ("revolutions", "Revolutions", "", ".1f"),
)
#: The orbit reached against the target, where the law is flown: key, title, unit, format.
REACHED = (
    ("a_m", "Orbit reached − target: semi-major axis", "m", ".1f"),
    ("e", "Orbit reached − target: eccentricity", "", ".2e"),
    ("inclination_deg", "Orbit reached − target: inclination", "deg", ".2e"),
)


@dataclass(frozen=True)
class SweepResult:
    """The sweep's outcomes, one per point in the grid's order."""

    sweep: Sweep
    outcomes: tuple[Outcome, ...]
    processes: int
    seconds: float

    @property
    def ok(self) -> int:
        return sum(o.ok for o in self.outcomes)

    def summary(self) -> str:
        n = len(self.outcomes)
        good = [o for o in self.outcomes if o.ok]
        text = f"{self.sweep.name}: {n} points, {self.ok} converged with the target met"
        if good:
            d = [o.duration_days for o in good]
            m = [o.propellant_kg for o in good]
            text += (
                f"; duration {min(d):.2f} to {max(d):.2f} days, "
                f"propellant {min(m):.3f} to {max(m):.3f} kg"
            )
        failed = n - len(good)
        if failed:
            text += f"; {failed} not (see the table)"
        return text + f"; {self.seconds:.1f} s on {self.processes} processes"

    def columns(self) -> list[str]:
        out = ["index", *[v.label for v in self.sweep.variables]]
        out += [name for name, *_ in OUTPUTS]
        out += ["final_mass_kg", "converged", "met", "iterations", "intervals"]
        if self.sweep.fly:
            out += [f"reached_minus_target_{key}" for key, *_ in REACHED]
        return [*out, "seconds", "error"]

    def rows(self) -> list[list[Any]]:
        positions = {}
        for k, v in enumerate(self.sweep.variables):
            positions[k] = {str(value): j for j, value in enumerate(v.values)}
        out = []
        for o in self.outcomes:
            row: list[Any] = [o.index]
            for k, v in enumerate(self.sweep.variables):
                row.append(v.column(positions[k][str(o.values[k])]))
            row += [getattr(o, name) for name, *_ in OUTPUTS]
            row += [o.final_mass_kg, o.converged, o.met, o.iterations, o.intervals]
            if self.sweep.fly:
                miss = o.reached_minus_target or {}
                row += [miss.get(key, math.nan) for key, *_ in REACHED]
            out.append([*row, o.seconds, o.error])
        return out

    def to_dict(self) -> dict:
        s = self.sweep
        return {
            "name": s.name,
            "base": s.base,
            "fly": s.fly,
            "variables": [
                {"key": v.key, "kind": v.kind, "unit": v.unit, "values": [str(x) for x in v.values]}
                for v in s.variables
            ],
            "points": [{**asdict(o), "values": [str(x) for x in o.values]} for o in self.outcomes],
            "processes": self.processes,
            "seconds": self.seconds,
        }

    def write(self, directory: str | Path, case_file: cases.Document | None = None) -> Path:
        """Writes the results directory: sweep.json, sweep.csv (a row per point) and report.html.
        Returns the directory."""
        from luneor import reports

        out = Results(directory)
        out.write_json("sweep.json", {"provenance": provenance(case_file), "sweep": self.to_dict()})
        out.write_csv("sweep.csv", self.columns(), self.rows())
        out.write_text("report.html", reports.sweep_report(self))
        return out.directory
