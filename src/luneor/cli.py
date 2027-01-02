# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The command line: `luneor COMMAND`.

- `luneor init [DIR]` makes a folder with the example case, the models and their data.
- `luneor check CASE...` reads case files, and shows their errors.
- `luneor design CASE` designs a transfer. If the case has a section `flight`, the command also
  propagates the thrust law.
- `luneor sweep CASE` designs a transfer for many values.
- `luneor budget CASE` calculates the propellant and the duration of each part of a mission.
- `luneor schema KIND` writes the JSON Schema of a kind of case file, for an editor.
- `luneor --version` shows the versions of luneor and lunorbit.

`luneor COMMAND --help` shows the arguments of a command.

The exit status of a command is one of these numbers:

- 0: The command was successful.
- 1: `check` found an error in a file, or `init` could not copy the data files.
- 2: An argument or a case file is not correct, or a design failed, or the propagation of a thrust
  law failed.
- 3: A solver did not converge, or a transfer does not reach its target. For a budget, this is
  also the status if the propellant does not fit in the tank.

With the status 3, the command writes all its results. With the status 2, `sweep` also writes the
results of all points, and `design` writes the design if only the propagation failed.

If a transfer does not reach its target, luneor does not propagate its thrust law.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import lunorbit
from lunorbit import config

import luneor
from luneor import attitude, budgets, cases, data, design, run, sweeps, tables

#: A case's kind -> its reader (which checks every value).
KINDS: dict[str, Callable[[cases.Document], object]] = {
    design.KIND: design.case_of,
    sweeps.KIND: sweeps.sweep_of,
    budgets.KIND: budgets.budget_of,
}


def _error(e: Exception) -> None:
    """Print an error, with one line for each error of a case file."""
    for line in str(e).splitlines() or [""]:
        print(f"error: {line}", file=sys.stderr)


def _schema(kind: str, out: str | None, table: bool = False) -> int:
    """Write the JSON Schema of a kind, or its table, to a file or to the standard output."""
    document = (config.tables if table else config.schema)(tables.KINDS[kind])
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if out is None:
        sys.stdout.write(text)
    else:
        Path(out).write_text(text, encoding="utf-8")
        print(f"The {'table' if table else 'JSON Schema'} of the kind {kind} is in {out}.")
    return 0


def _read(path: str) -> tuple[cases.Document, object]:
    document = cases.load(path)
    kind = document.kind
    reader = KINDS.get(kind)
    if reader is None:
        known = ", ".join(sorted(KINDS))
        raise cases.CaseError(f"{path}: The kind is {kind!r}. It must be one of: {known}.")
    return document, reader(document)


def _check(paths: Sequence[str]) -> int:
    failed = 0
    for path in paths:
        try:
            document, _ = _read(path)
        except cases.CaseError as e:
            _error(e)
            failed += 1
            continue
        print(f"{path}: no errors (kind: {document.kind})")
    return 1 if failed else 0


class _SolverLog:
    """Print each iteration of the solver when it ends, and one line for each attitude solve.

    Each solve of the transfer has its own title and heading. With `joint`, the attitude solves are
    the first guess of the joint solve.
    """

    def __init__(self, joint: bool = False) -> None:
        self.solve = -1
        self.points = 0
        self.joint = joint

    def __call__(self, solve: design.Solve, it: design.Iteration) -> None:
        if it.solve != self.solve:
            self.solve = it.solve
            print(f"{'' if it.solve == 0 else chr(10)}Solve: {solve.label}")
            print(design.Iteration.HEADING)
        print(it.line(), flush=True)

    def point(self, solve: attitude.PointSolve, count: int) -> None:
        if self.points == 0:
            if self.joint:
                print(f"\nAttitude at {count} points, as the first guess of the joint solve")
            else:
                print(f"\nAttitude at {count} points, with one solve for each point")
            print(attitude.PointSolve.HEADING)
        self.points += 1
        print(solve.line(), flush=True)


def _stage(text: str) -> None:
    """Print the title and the heading of the solve in the full dynamics.

    The other stages print their own titles.
    """
    if text.startswith("solving again"):
        print(f"\n{text}\n{lunorbit.problem.sqp_heading()}", flush=True)


def _design(path: str, out: str | None, quiet: bool = False, diagnose: bool = False) -> int:
    try:
        document = cases.load(path)
        case = design.case_of(document)
        joint = case.attitude is not None and case.attitude.option == "joint"
        log = None if quiet else _SolverLog(joint)
        done = run.carry_out(
            case,
            stage=None if quiet else _stage,
            iterations=log,
            attitudes=None if log is None else log.point,
            again=None if quiet else lambda it: print(it, flush=True),
        )
    except (cases.CaseError, design.DesignError) as e:
        _error(e)
        return 2
    transfer = done.transfer
    if not quiet:
        print()
    failed_solve = not (transfer.converged and transfer.met)
    if transfer.diagnosis is not None and (diagnose or failed_solve):
        print("Diagnosis of the last solve, at its last point:")
        print(transfer.diagnosis.text)
        print()
    directory = Path(out) if out else Path("results") / Path(path).stem
    transfer.write(directory, document, done.flight, done.again)
    print(transfer.summary())
    files = "report.html, transfer.json, history.csv, law.csv, iterations.csv"
    if transfer.thrust is not None:
        files += ", thrust.csv"
    if transfer.attitude is not None:
        files += ", attitude.json, attitude.csv"
        if transfer.attitude.attitude.option == "profile":
            files += ", attitude_iterations.csv"
    if done.flight is not None:
        print(f"\n{done.flight.summary()}")
        files += ", flight.csv"
    if done.again is not None:
        print(f"\n{done.again.summary()}")
        files += ", resolved_iterations.csv"
    print(f"results: {directory}/ ({files})")
    if done.error is not None:
        print(f"error: {done.error}", file=sys.stderr)
        return 2
    reached = transfer.converged and transfer.met and (done.again is None or done.again.met)
    return 0 if reached else 3


def _sweep(path: str, out: str | None, processes: int | None) -> int:
    try:
        document = cases.load(path)
        sweep = sweeps.sweep_of(document)
    except (cases.CaseError, design.DesignError) as e:
        _error(e)
        return 2
    directory = Path(out) if out else Path("results") / Path(path).stem
    details = directory / "points" if sweep.details else None
    result = sweeps.run(sweep, processes, details)
    result.write(directory, document)
    print(result.summary())
    print(f"results: {directory}/ (report.html, sweep.json, sweep.csv)")
    if any(o.error for o in result.outcomes):
        return 2
    return 0 if result.ok == len(result.outcomes) else 3


def _budget(path: str, out: str | None) -> int:
    try:
        document = cases.load(path)
        budget = budgets.Budget.of(budgets.budget_of(document))
    except (cases.CaseError, design.DesignError) as e:
        _error(e)
        return 2
    directory = Path(out) if out else Path("results") / Path(path).stem
    budget.write(directory, document)
    print(budget.summary())
    print(f"results: {directory}/ (report.html, budget.json, budget.csv, transfer/)")
    t = budget.transfer
    return 0 if t.converged and t.met and budget.fits is not False else 3


def _init(directory: str, fetch: bool, refresh: bool) -> int:
    """Make a folder with the example cases, the models and their data.

    The function does not replace a file that is already in `cases/` or `models/`. If it cannot get
    a public data file, it shows the name of the file and continues.
    """
    source = data.examples()
    if not (source / "cases").is_dir():
        print(
            f"error: The package has no example cases in {data.PACKAGED}. Install luneor again.",
            file=sys.stderr,
        )
        return 2
    root = Path(directory)
    copied = 0
    for part in ("cases", "models"):
        (root / part).mkdir(parents=True, exist_ok=True)
        for file in sorted((source / part).glob("*.yaml")):
            target = root / part / file.name
            if not target.exists():
                shutil.copyfile(file, target)
                copied += 1
    (root / "results").mkdir(exist_ok=True)
    try:
        shipped = data.copy_shipped(root / "data")
    except (OSError, RuntimeError) as e:
        _error(e)
        return 1
    print(
        f"{root.resolve()}: copied {copied} example files to cases/ and models/, and "
        f"{len(shipped)} files to data/"
    )
    if fetch:
        missing: list[str] = []
        for line in data.fetch(root / "data", refresh, failures=missing):
            print(line)
        if missing:
            print(
                f"luneor could not get these files: {', '.join(missing)}. The example case does "
                "not need them, but models/full.yaml and models/moon.yaml do. To get them, run "
                "`luneor init` again.",
                file=sys.stderr,
            )
    print(f"To design the example, run: luneor design {root}/cases/gto-geo.yaml")
    return 0


def parser() -> argparse.ArgumentParser:
    """Make the parser of the command line."""
    p = argparse.ArgumentParser(
        prog="luneor",
        description="Design low-thrust transfers with many revolutions.",
    )
    p.add_argument(
        "--version",
        action="version",
        version=f"luneor {luneor.__version__} (lunorbit {lunorbit.__version__})",
    )
    commands = p.add_subparsers(dest="command", metavar="command")
    check = commands.add_parser("check", help="Read case files, and show their errors.")
    check.add_argument("cases", nargs="+", metavar="CASE", help="One or more case files.")
    d = commands.add_parser("design", help="Design a low-thrust transfer.")
    d.add_argument("case", metavar="CASE", help="A case file with `kind: design`.")
    d.add_argument(
        "-o",
        "--out",
        metavar="DIR",
        help="The folder for the results. The default is results/ and the name of the case file.",
    )
    d.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Do not show the iterations of the solver.",
    )
    d.add_argument(
        "--diagnose",
        action="store_true",
        help="Always show the diagnosis of the last solve. Without this option, luneor shows it if "
        "the solver did not converge or the transfer does not reach its target.",
    )
    w = commands.add_parser("sweep", help="Design a transfer for many values.")
    w.add_argument("case", metavar="CASE", help="A case file with `kind: sweep`.")
    w.add_argument(
        "-o",
        "--out",
        metavar="DIR",
        help="The folder for the results. The default is results/ and the name of the case file.",
    )
    w.add_argument(
        "--processes",
        type=int,
        metavar="N",
        help="The number of processes. It replaces the number in the case file. With 0, luneor "
        "selects the number.",
    )
    b = commands.add_parser(
        "budget", help="Calculate the propellant and the duration of a mission."
    )
    b.add_argument("case", metavar="CASE", help="A case file with `kind: budget`.")
    b.add_argument(
        "-o",
        "--out",
        metavar="DIR",
        help="The folder for the results. The default is results/ and the name of the case file.",
    )
    i = commands.add_parser(
        "init",
        help="Make a folder with the example case, the models and their data.",
    )
    i.add_argument(
        "directory", nargs="?", default=".", help="The folder. The default is the current folder."
    )
    i.add_argument(
        "--no-data",
        action="store_true",
        help="Do not download data. Copy only the ephemeris that is in the package.",
    )
    i.add_argument(
        "--refresh", action="store_true", help="Download the Earth orientation file again."
    )
    k = commands.add_parser("schema", help="Write the JSON Schema of a case file, for an editor.")
    k.add_argument(
        "kind", choices=sorted(tables.KINDS), metavar="KIND", help="The kind of case file."
    )
    k.add_argument(
        "-o", "--out", metavar="FILE", help="The file. The default is the standard output."
    )
    k.add_argument(
        "--table",
        action="store_true",
        help="Write the table of the keys, from which a program can make a form.",
    )
    return p


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line.

    Arguments:
        argv: The arguments. The default is the arguments of the process.

    Returns:
        The exit status.
    """
    args = parser().parse_args(argv)
    if args.command == "init":
        return _init(args.directory, not args.no_data, args.refresh)
    if args.command in ("design", "sweep", "budget"):
        # A case in a workspace's cases/: the workspace's data/ are the data.
        data.use_workspace(Path(args.case).resolve().parent.parent)
    if args.command == "check":
        return _check(args.cases)
    if args.command == "design":
        return _design(args.case, args.out, args.quiet, args.diagnose)
    if args.command == "sweep":
        return _sweep(args.case, args.out, args.processes)
    if args.command == "budget":
        return _budget(args.case, args.out)
    if args.command == "schema":
        return _schema(args.kind, args.out, args.table)
    parser().print_help()
    return 2
