# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Design a case for a grid of values.

A sweep contains a design case and some variables. Each variable is a key of the case file with a
list of values. luneor designs the transfer for each combination of the values. If the sweep asks
for it, luneor also propagates the thrust law of each transfer.

Example:
    kind: sweep
    name: GTO to GEO for different thrusts and masses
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

Notes:
    luneor calculates the points in parallel processes, and divides the CPU cores between them. The
    number of processes does not change the results.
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
    """One key of the design case, with its values.

    Use `Variable.of` to make a variable. It finds the type and the unit of the values.

    Attributes:
        key: The key with its section, for example `spacecraft.thrust`.
        values: The values, as you write them in a case file.
        kind: The type of the values: `"number"`, `"epoch"` or `"text"`.
        unit: The unit of the numbers, or the time scale of the epochs.
        numbers: For the type `"number"`, the values in `unit`.
    """

    key: str
    values: tuple[Any, ...]
    kind: str = "text"
    unit: str = ""
    numbers: tuple[float, ...] = ()

    @property
    def label(self) -> str:
        """The key with its unit, for the title of a column or of an axis."""
        return f"{self.key} [{self.unit}]" if self.unit else self.key

    @classmethod
    def of(cls, key: str, values: Sequence[Any]) -> Variable:
        """Return a variable from values as you write them in a case file.

        If the values have different units, `Variable.numbers` contains them in the unit of the
        first value.

        Arguments:
            key: The key with its section, for example `"spacecraft.thrust"`.
            values: The values: numbers with a unit, numbers without a unit, epochs in one time
                scale, or other texts.

        Example:
            thrust = sweeps.Variable.of("spacecraft.thrust", ["200 mN", "300 mN", "0.4 N"])
        """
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
        """Return the values for the axis of a chart: numbers, epochs without the time scale, or
        text.
        """
        if self.kind == "number":
            return list(self.numbers)
        if self.kind == "epoch":
            return [_EPOCH.fullmatch(str(v)).group(1) for v in self.values]
        return [str(v) for v in self.values]

    def column(self, k: int) -> float | str:
        """Return one value for a table: the number in `unit`, or the text.

        Arguments:
            k: The index of the value.
        """
        return self.numbers[k] if self.kind == "number" else str(self.values[k])


def _in_unit(text: str, unit: str) -> float:
    """A value as written in `unit`: lunorbit's grammar, a bare number, or a percentage ("80 %")."""
    if unit == "%":
        m = _NUMBER.fullmatch(text)
        if m is None or m.group(2) != "%":
            raise ValueError(f"'{text}' must be a percentage, for example '80 %'.")
        return float(m.group(1))
    if not unit:
        return float(text)
    return lunorbit.quantity(text, unit)


def spaced(start: str, end: str, count: int) -> list[str]:
    """Return values with equal distances, from a first value to a last value.

    Arguments:
        start: The first value: a number with its unit, or an epoch.
        end: The last value.
        count: The number of values, with the first and the last value. It is 2 or more.

    Returns:
        The values as text. Numbers have the unit of `start`.

    Raises:
        ValueError: The two values do not have the same type or the same time scale, or `count` is
            less than 2. Epochs must have a time scale without leap seconds: TDB, TT, TAI or GPS.

    Example:
        sweeps.spaced("200 mN", "400 mN", 3)  # ["200 mN", "300 mN", "400 mN"]
    """
    if count < 2:
        raise ValueError(f"count is {count}. It must be at least 2.")
    first, last = _EPOCH.fullmatch(start), _EPOCH.fullmatch(end)
    number = _NUMBER.fullmatch(start)
    if not first and number:
        unit = number.group(2)
        a = float(number.group(1))
        b = _in_unit(end, unit)
        return [f"{a + (b - a) * k / (count - 1):.12g} {unit}".rstrip() for k in range(count)]
    if not (first and last):
        raise ValueError(
            f"'{start}' and '{end}' must be two numbers with their units, or two epochs."
        )
    scale = first.group(2)
    if last.group(2) != scale:
        raise ValueError(
            f"'{start}' and '{end}' have two time scales. Use the same time scale for the two "
            "epochs."
        )
    if scale not in UNIFORM_SCALES:
        raise ValueError(
            f"'{start}' has the time scale {scale}. Epochs with equal distances must have a time "
            f"scale without leap seconds: {', '.join(UNIFORM_SCALES)}."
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
    """One point of the grid.

    Attributes:
        index: The index of the point.
        values: One value for each variable.
        case: The design case with these values.
    """

    index: int
    values: tuple[Any, ...]
    case: design.Case


@dataclass(frozen=True)
class Sweep:
    """The variables of a sweep and the points of its grid.

    Attributes:
        name: The name of the sweep in the results.
        variables: The variables.
        points: The points of the grid, from `grid`.
        fly: With `True`, luneor propagates the thrust law at each point (`luneor.flown`).
        processes: The number of processes. 0 uses one process for each core that luneor can use,
            and a maximum of one for each point.
        details: With `True`, the command `luneor sweep` writes the full results of each point.
        base: The path and the SHA-256 of the file of the design case.
    """

    name: str
    variables: tuple[Variable, ...]
    points: tuple[Point, ...]
    fly: bool = False
    processes: int = 0
    details: bool = False
    base: dict[str, str] | None = None


def _set(data: dict[str, Any], key: str, value: Any) -> None:
    """Sets a dotted key of a case file's data, making the sections on the way."""
    parts = key.split(".")
    node = data
    for k, part in enumerate(parts[:-1]):
        child = node.setdefault(part, {})
        if not isinstance(child, dict):
            raise ValueError(f"{'.'.join(parts[: k + 1])} is a value and not a section.")
        node = child
    if isinstance(node.get(parts[-1]), dict):
        raise ValueError(f"{key} is a section. Give the key of one of its values.")
    node[parts[-1]] = value


def grid(
    base: cases.Document, variables: Sequence[Variable], where: str | None = None
) -> list[Point]:
    """Return the points for all the combinations of the values.

    The value of the last variable changes first from one point to the next.

    Arguments:
        base: The parsed file of the design case.
        variables: The variables.
        where: The name of the sweep file, for the messages.

    Raises:
        luneor.cases.CaseError: The case is not correct with the values of a point. The message
            gives the point.
    """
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
            s,
            "key",
            f"{key!r} is not a key of the design case. Write the section, a dot and the key, for "
            "example 'spacecraft.thrust'",
        )
    if s.chosen("values") == "values":
        values = list(raw["values"])
    else:
        try:
            values = spaced(s["from"], s["to"], s["count"])
        except ValueError as e:
            raise cases.fail(s, "from", str(e)) from None
    if len(set(map(str, values))) != len(values):
        raise cases.fail(s, "values", "two of the values are the same. Remove one of them")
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
    """Return the sweep from a parsed case file of the kind `sweep`.

    Arguments:
        document: The parsed case file.

    Raises:
        luneor.cases.CaseError: The sweep, the design case or a point of the grid has an error.
    """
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
        raise cases.fail(top, "variables", "two variables have the same key. Remove one of them")
    for v in variables:
        if v.key.startswith("flight.") and not fly:
            raise cases.fail(
                top,
                "fly",
                f"the variable {v.key} is a key of the flight, but the sweep does not propagate "
                "the thrust law. Set 'fly: true'",
            )
    if fly and "flight" not in base.data:
        raise cases.fail(
            top,
            "fly",
            "the design case has no flight section. Add it to the design case, or remove "
            "'fly: true'",
        )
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
    """Read a sweep file.

    The function also examines the design case at each point of the grid.

    Arguments:
        path: The path of the file.

    Raises:
        luneor.cases.CaseError: The sweep, the design case or a point of the grid has an error.
    """
    return sweep_of(cases.load(path))


# Running the points.


@dataclass(frozen=True)
class Outcome:
    """The result at one point of the grid.

    The numbers are NaN if the design failed.

    Attributes:
        index: The index of the point.
        values: One value for each variable.
        duration_days: The duration [days].
        delta_v_m_s: The Δv [m/s].
        propellant_kg: The propellant [kg].
        final_mass_kg: The mass at the end of the transfer [kg].
        revolutions: The number of revolutions.
        converged: `True` if the solver found an optimum.
        met: `True` if the transfer reaches the target.
        iterations: The number of iterations in the last run of the solver.
        intervals: The number of intervals of the collocation mesh.
        reached_minus_target: The differences between the flight and the target, as in
            `luneor.flown.Flown.reached_minus_target`. It is `None` if luneor did not propagate the
            thrust law.
        error: The message if the design or the propagation failed. If not, it is empty.
        seconds: The calculation time [s].
    """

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
        """`True` if the design converged, if it reaches the target, and if there is no error."""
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
    """Design the transfer at each point of the sweep.

    Arguments:
        sweep: The sweep.
        processes: The number of processes. `None` uses the number of the sweep.
        details: A directory for the full results of each point. Each point has its own directory
            there, with its index as the name: `000`, `001`.

    Returns:
        The results. If the design at a point fails, the function does not raise an error. Read
        `Outcome.ok` and `Outcome.error`.

    Example:
        from luneor import sweeps

        result = sweeps.run(sweeps.read_sweep("cases/gto-geo-sweep.yaml"))
        print(result.summary())
        result.write("results/gto-geo-sweep")

    Notes:
        With more than one process, Python starts your script again in each process. Put the call of
        this function below `if __name__ == "__main__":`.
    """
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
    """The results of a sweep.

    Attributes:
        sweep: The sweep.
        outcomes: The result at each point, in the sequence of the grid.
        processes: The number of processes.
        seconds: The calculation time [s].
    """

    sweep: Sweep
    outcomes: tuple[Outcome, ...]
    processes: int
    seconds: float

    @property
    def ok(self) -> int:
        """The number of points that converged and reach the target, without an error."""
        return sum(o.ok for o in self.outcomes)

    def summary(self) -> str:
        """Return the results as text, with one sentence on each line."""
        n = len(self.outcomes)
        good = [o for o in self.outcomes if o.ok]
        lines = [f"{self.sweep.name}: {self.ok} of {n} points converged and reached the target."]
        if good:
            d = [o.duration_days for o in good]
            m = [o.propellant_kg for o in good]
            lines += [
                f"The duration is {min(d):.2f} to {max(d):.2f} days.",
                f"The propellant is {min(m):.3f} to {max(m):.3f} kg.",
            ]
        if len(good) < n:
            lines.append("The table in the report shows the points that failed.")
        lines.append(f"The sweep took {self.seconds:.1f} s on {self.processes} processes.")
        return "\n".join(lines)

    def columns(self) -> list[str]:
        """Return the names of the columns of `sweep.csv`."""
        out = ["index", *[v.label for v in self.sweep.variables]]
        out += [name for name, *_ in OUTPUTS]
        out += ["final_mass_kg", "converged", "met", "iterations", "intervals"]
        if self.sweep.fly:
            out += [f"reached_minus_target_{key}" for key, *_ in REACHED]
        return [*out, "seconds", "error"]

    def rows(self) -> list[list[Any]]:
        """Return the rows of `sweep.csv`, one for each point."""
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
        """Return the results as a dictionary, as in `sweep.json`."""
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
        """Write the results to a directory.

        The function writes `report.html`, `sweep.json` and `sweep.csv`.

        Arguments:
            directory: The directory. The function makes it if it does not exist.
            case_file: The sweep file. `sweep.json` then records its path and its checksum.

        Returns:
            The path of the directory.
        """
        from luneor import reports

        out = Results(directory)
        out.write_json("sweep.json", {"provenance": provenance(case_file), "sweep": self.to_dict()})
        out.write_csv("sweep.csv", self.columns(), self.rows())
        out.write_text("report.html", reports.sweep_report(self))
        return out.directory
