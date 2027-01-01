# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The command line: `luneor <command>`.

    luneor --version              this package's and lunorbit's versions
    luneor check CASE...          reads case files and reports what is wrong in them
    luneor design CASE [-o DIR]   the transfer of a design case, its results in DIR; with the
                                  case's flight section, its law flown too
    luneor sweep CASE [-o DIR] [--processes N]
                                  a design case over a grid of its values (a sweep case)
    luneor budget CASE [-o DIR]   the propellant and the time, line by line (a budget case)
    luneor init [DIR] [--no-data] a workspace in DIR: the example case and the models, the
                                  ephemeris the case needs in its data/, and the models' other
                                  public data fetched there
    luneor schema KIND [-o FILE] [--table]
                                  a kind's JSON Schema (design, sweep, budget), for an
                                  editor's checks and completion; or its table document
                                  (lunorbit's), which a form can be made from

Exit codes: 0 done, 1 a case file is wrong (check), 2 a case cannot be read or designed, or its
law cannot be flown (the design's results are written), 3 the solve stopped without converging or
without reaching the target (the results are written, marked so; the law is not flown). A sweep
exits 2 where a point failed outright and 3 where one did not converge or meet its target (the
results of every point are written). A budget exits 3 where its transfer is not an optimum
reaching the target or its load exceeds the tank (the results are written).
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
    """An error printed a line each (a case file's every error, each at its line and column)."""
    for line in str(e).splitlines() or [""]:
        print(f"error: {line}", file=sys.stderr)


def _schema(kind: str, out: str | None, table: bool = False) -> int:
    """A kind's JSON Schema (`tables.KINDS`), or its table document (lunorbit's, which a form can
    be made from), to a file or the standard output."""
    document = (config.tables if table else config.schema)(tables.KINDS[kind])
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if out is None:
        sys.stdout.write(text)
    else:
        Path(out).write_text(text, encoding="utf-8")
        print(f"{kind}'s {'table' if table else 'schema'} in {out}")
    return 0


def _read(path: str) -> tuple[cases.Document, object]:
    document = cases.load(path)
    kind = document.kind
    reader = KINDS.get(kind)
    if reader is None:
        known = ", ".join(sorted(KINDS))
        raise cases.CaseError(f"{path}: kind: {kind!r} is not one of {known}")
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
        print(f"{path}: {document.kind}, fine")
    return 1 if failed else 0


class _SolverLog:
    """The solver's iterations printed as they end, each solve under its label and the heading;
    the attitude's points' solves a line each as they end (the profile's, or each point alone
    before the joint solve: `joint`)."""

    def __init__(self, joint: bool = False) -> None:
        self.solve = -1
        self.points = 0
        self.joint = joint

    def __call__(self, solve: design.Solve, it: design.Iteration) -> None:
        if it.solve != self.solve:
            self.solve = it.solve
            print(f"{'' if it.solve == 0 else chr(10)}solving on {solve.label}")
            print(design.Iteration.HEADING)
        print(it.line(), flush=True)

    def point(self, solve: attitude.PointSolve, count: int) -> None:
        if self.points == 0:
            if self.joint:
                print(f"\neach point's attitude alone, the joint's first guess: {count} points")
            else:
                print(f"\nthe attitude along the transfer: {count} points, a solve each")
            print(attitude.PointSolve.HEADING)
        self.points += 1
        print(solve.line(), flush=True)


def _stage(text: str) -> None:
    """The second solve's heading, before its iterations: the other stages say themselves."""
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
        print("what holds the last solve back, at its last point:")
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
        print(done.flight.summary())
        files += ", flight.csv"
    if done.again is not None:
        print(done.again.summary())
        files += ", resolved_iterations.csv"
    print(f"results: {directory}/ ({files})")
    if done.error is not None:
        print(f"error: {done.error}", file=sys.stderr)
        return 2
    return 0 if transfer.converged and transfer.met else 3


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
    """A workspace: cases/ and models/ with the package's examples (a file already there is
    kept), results/, and data/ with the ephemeris that comes with the package and, fetched, the
    models' other public data (a publisher that does not answer is reported, and the workspace is
    made all the same: the example case needs none of those)."""
    source = data.examples()
    if not (source / "cases").is_dir():
        print(
            f"error: the package has no example cases ({data.PACKAGED})",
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
        f"the workspace {root.resolve()}: {copied} example files copied into cases/ and models/, "
        f"{len(shipped)} into data/"
    )
    if fetch:
        missing: list[str] = []
        for line in data.fetch(root / "data", refresh, failures=missing):
            print(line)
        if missing:
            print(
                f"not fetched: {', '.join(missing)}. The example case needs none of them; a "
                "flight in models/full.yaml or models/moon.yaml does. `luneor init` again "
                "fetches what is missing.",
                file=sys.stderr,
            )
    print(f"next: luneor design {root}/cases/gto-geo.yaml")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="luneor",
        description="Low-thrust transfers of many revolutions, designed on lunorbit.",
    )
    p.add_argument(
        "--version",
        action="version",
        version=f"luneor {luneor.__version__} (lunorbit {lunorbit.__version__})",
    )
    commands = p.add_subparsers(dest="command", metavar="command")
    check = commands.add_parser("check", help="read case files and report what is wrong in them")
    check.add_argument("cases", nargs="+", metavar="CASE", help="case files (YAML)")
    d = commands.add_parser("design", help="the low-thrust transfer of a design case")
    d.add_argument("case", metavar="CASE", help="a case file of kind design (YAML)")
    d.add_argument(
        "-o",
        "--out",
        metavar="DIR",
        help="the results directory (default results/<case name>)",
    )
    d.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="without the solver's iterations as they end",
    )
    d.add_argument(
        "--diagnose",
        action="store_true",
        help="what holds the solve back, printed even where it converged (always where not)",
    )
    w = commands.add_parser("sweep", help="a design case over a grid of its values")
    w.add_argument("case", metavar="CASE", help="a case file of kind sweep (YAML)")
    w.add_argument(
        "-o",
        "--out",
        metavar="DIR",
        help="the results directory (default results/<case name>)",
    )
    w.add_argument(
        "--processes",
        type=int,
        metavar="N",
        help="worker processes (0: one per core; default the case file's, else one per core)",
    )
    b = commands.add_parser("budget", help="the propellant and the time, line by line")
    b.add_argument("case", metavar="CASE", help="a case file of kind budget (YAML)")
    b.add_argument(
        "-o",
        "--out",
        metavar="DIR",
        help="the results directory (default results/<case name>)",
    )
    i = commands.add_parser(
        "init",
        help="a workspace: the example case, the models and their public data",
    )
    i.add_argument("directory", nargs="?", default=".", help="the workspace (default: here)")
    i.add_argument(
        "--no-data", action="store_true", help="fetch nothing: the ephemeris in the package alone"
    )
    i.add_argument("--refresh", action="store_true", help="download the EOP file again")
    k = commands.add_parser("schema", help="a kind's JSON Schema, for an editor's checks")
    k.add_argument("kind", choices=sorted(tables.KINDS), metavar="KIND", help="the kind of file")
    k.add_argument("-o", "--out", metavar="FILE", help="the file (default the standard output)")
    k.add_argument("--table", action="store_true", help="its table document (a form's) instead")
    return p


def main(argv: Sequence[str] | None = None) -> int:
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
