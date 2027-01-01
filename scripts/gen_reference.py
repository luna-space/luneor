#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The reference pages, docs/reference/: a page for each kind of case file, made from the field
tables that read it (`luneor.tables`), and one for the commands, from their parser. Run after
changing either, then commit the pages; tests/test_docs.py checks that they are current.

    .venv/bin/python scripts/gen_reference.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from lunorbit import config

from luneor import cli, tables

OUT = Path(__file__).resolve().parent.parent / "docs" / "reference"
MADE = "<!-- Made by scripts/gen_reference.py; do not edit. -->"
TITLES = {
    "design": "The design case",
    "sweep": "The sweep",
    "budget": "The budget",
}
COMMANDS = {
    "check": "reads case files and reports what is wrong in them",
    "design": "the low-thrust transfer of a design case",
    "sweep": "a design case over a grid of its values",
    "budget": "the propellant and the time, line by line",
    "init": "a workspace: the example case, the models and their public data",
    "schema": "a kind's JSON Schema, for an editor's checks",
}


def type_text(f: dict[str, Any], link) -> str:
    """A field's type in words, with what it takes besides a value."""
    others = [
        words
        for key, words in (("free", "`free`"), ("range", "a range of `min` and `max`"))
        if f.get(key)
    ]
    return ", ".join([plain_type(f, link), *others[:-1]]) + (f" or {others[-1]}" if others else "")


def plain_type(f: dict[str, Any], link) -> str:
    kind = f["type"]
    if kind == "choice":
        return "one of " + ", ".join(f"`{c}`" for c in f["choices"])
    if kind == "object":
        return link(f["of"])
    if kind == "list":
        return "list of " + (link(f["of"]) if "of" in f else type_text(f["item"], link))
    if kind == "bounds":
        return f"a range: `min`, `max`, or both ({type_text(f['item'], link)})"
    if kind == "part":
        return f"path of its file, or {link(f['of'])} in place"
    if kind == "ratio":
        return "percentage" if f.get("percent") else "number or percentage"
    if kind == "epoch":
        return f"epoch ({f['scale']})"
    return "true or false" if kind == "boolean" else kind


def inner(f: dict[str, Any], key: str) -> Any:
    """A key of a field, or of its item where it is a list or a range."""
    return f.get(key, (f.get("item") or {}).get(key))


def value_text(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def default_text(f: dict[str, Any]) -> str:
    if f["required"]:
        return "required"
    default = f.get("default")
    if default is None or default == "":
        return ""
    if isinstance(default, str | bool | int | float):
        return f"`{value_text(default)}`"
    return ""


def limits_text(f: dict[str, Any]) -> str:
    unit = f" {inner(f, 'unit')}" if inner(f, "unit") else ""
    parts = []
    for bound, strict, loose in (("lower", ">", "≥"), ("upper", "<", "≤")):
        limit = inner(f, bound)
        if limit:
            value = (
                value_text(limit["value"] * 100) + " %"
                if f.get("percent")
                else value_text(limit["value"]) + unit
            )
            parts.append(f"{strict if limit['exclusive'] else loose} {value}")
    return ", ".join(parts)


def row(*cells: str) -> str:
    return "| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in cells) + " |"


def type_section(name: str, t: dict[str, Any], link) -> list[str]:
    lines = ["", f"## {name}", "", t["doc"]]
    for group in t.get("one_of", ()):
        ways = ", or ".join(" and ".join(f"`{key}`" for key in keys) for keys in group["groups"])
        lines += ["", f"One of: {ways}."]
    lines += [
        "",
        row("Key", "Type", "Units", "Default", "Limits", "Description"),
        "|---|---|---|---|---|---|",
    ]
    lines += [
        row(
            f"`{f['key']}`",
            type_text(f, link),
            ", ".join(inner(f, "units") or ()),
            default_text(f),
            limits_text(f),
            f["doc"],
        )
        for f in t["fields"]
    ]
    return lines


def kind_page(kind: str) -> str:
    types = config.tables(tables.KINDS[kind])["types"]
    # A design in a sweep is a design case: its own page has its types.
    elsewhere = set(config.tables(tables.KINDS["design"])["types"]) if kind != "design" else set()

    def link(name: str) -> str:
        return f"[{name}]({'design.md' if name in elsewhere else ''}#{name.lower()})"

    lines = [
        f"# {TITLES[kind]}: `kind: {kind}`",
        "",
        MADE,
        "",
        "A quantity is written with its unit (`500 km`, `300 mN`), in any unit of its dimension; the "
        "units column lists the usual ones.",
    ]
    for name, t in types.items():
        if name not in elsewhere:
            lines += type_section(name, t, link)
    return "\n".join(lines) + "\n"


def usage(p: argparse.ArgumentParser) -> str:
    return " ".join(p.format_usage().removeprefix("usage: ").split())


def commands_page() -> str:
    parser = cli.parser()
    (subparsers,) = (a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    lines = [
        "# The commands",
        "",
        MADE,
        "",
        f"`{usage(parser).split(' [')[0]} --version` prints luneor's version and lunorbit's; `--help` after any "
        "command prints what is below.",
        "",
        row("Command", "What it does"),
        "|---|---|",
        *(row(f"[`luneor {name}`](#luneor-{name})", COMMANDS[name]) for name in subparsers.choices),
    ]
    for name, p in subparsers.choices.items():
        lines += [
            "",
            f"## `luneor {name}`",
            "",
            "```",
            usage(p),
            "```",
            "",
            row("Argument", "What it is"),
            "|---|---|",
        ]
        for action in p._actions:
            if isinstance(action, argparse._HelpAction):
                continue
            shown = (
                ", ".join(f"`{o}`" for o in action.option_strings)
                or f"`{action.metavar or action.dest.upper()}`"
            )
            if action.option_strings and action.nargs != 0:
                shown += f" `{action.metavar}`"
            choices = f" ({', '.join(action.choices)})" if action.choices else ""
            lines.append(row(shown, f"{action.help}{choices}"))
    lines += [
        "",
        "`design`, `sweep` and `budget` exit 0 when every transfer was solved and reached its target (and a budget's "
        "propellant fits its tank), 3 when not, the results written all the same, and 2 when a file, an argument or "
        "a flight is wrong. `check` exits 1 when a file is wrong, `init` when the workspace could not be made.",
    ]
    return "\n".join(lines) + "\n"


def index_page() -> str:
    lines = [
        "# Reference",
        "",
        MADE,
        "",
        "What the case files take, key by key, and the commands.",
        "",
    ]
    lines += [f"- [{TITLES[kind]}]({kind}.md): `kind: {kind}`" for kind in TITLES]
    lines += ["- [The commands](commands.md)", ""]
    lines += [
        "`luneor schema KIND` writes the JSON Schema of a kind, with which an editor checks a case as it is typed.",
    ]
    return "\n".join(lines) + "\n"


def pages() -> dict[str, str]:
    """Every page by its file's name."""
    return {
        "README.md": index_page(),
        **{f"{kind}.md": kind_page(kind) for kind in TITLES},
        "commands.md": commands_page(),
    }


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in pages().items():
        (OUT / name).write_text(text, encoding="utf-8")
