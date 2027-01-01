# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Case files: YAML in block style (the workspace's convention), every value checked as it is read.

A case file is a mapping with a `kind` (what it describes, such as `design`) and sections. Values
with a dimension carry their unit, as in lunorbit's own files: `altitude: 500 km`, `thrust: 15 mN`
(lunorbit's unit grammar). Each kind's keys are declared once, in `tables` (lunorbit's `config`
tables): `load` parses a file, `read` reads it by its kind's table with lunorbit's parser (block
style only, every error found at once, each located by line and column, a misspelt key refused with
"did you mean"), and the kind's reader then checks what spans several keys (`fail` for its errors).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from lunorbit import config


class CaseError(ValueError):
    """A case file that cannot be read: the file and the places in it are in the message, one error
    a line; `errors` has each one located (lunorbit's `config.Located`: its path, line and
    column)."""

    def __init__(self, message: str, errors: Sequence[config.Located] = ()) -> None:
        super().__init__(message)
        self.errors = list(errors)


@dataclass(frozen=True)
class Document:
    """A parsed case file: its path, its SHA-256, its top-level mapping and, where it was read
    from a file, its text (whose lines the errors name)."""

    path: Path
    sha256: str
    data: dict[str, Any]
    text: str | None = None

    @property
    def kind(self) -> str:
        kind = self.data.get("kind")
        if not isinstance(kind, str):
            raise CaseError(
                f"{self.path}: missing key 'kind' (what the file describes: design, ...)"
            )
        return kind


def beside(document: Document, path: str | Path) -> Path:
    """A path a case names, which starts at the case file's folder. Worked out on the names alone:
    the folder of a case being written is not there yet."""
    return Path(os.path.normpath(document.path.parent / path))


def load(path: str | Path) -> Document:
    """Parses a case file: a mapping (its block style is checked when it is read, `read`)."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise CaseError(f"{path}: {e.strerror or e}") from e
    return parse(text, path)


def parse(text: str, path: str | Path) -> Document:
    """A case file's text parsed, as if read from `path` (where its messages point and its paths
    start): what `load` does with a file, for a text that is not written yet."""
    path = Path(path)
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise CaseError(f"{path}: not YAML: {e}") from e
    if not isinstance(data, dict):
        raise CaseError(f"{path}: a case file is a mapping of sections")
    return Document(path, hashlib.sha256(text.encode()).hexdigest(), data, text)


def read(document: Document, table: config.Table | Mapping[str, config.Table]) -> config.Values:
    """The document read by its kind's table (or by the table of its `kind`): the file's text where
    it has one (the errors name its lines), else its data (a sweep's point, a form's values: the
    errors name their keys alone)."""
    source = document.text if document.text is not None else document.data
    try:
        return config.read(source, table, document.path)
    except config.ReadError as e:
        raise CaseError(str(e), e.errors) from None


def fail(values: config.Values, key: str | None, message: str) -> CaseError:
    """An error of a kind's own check, located at the key's value (the section's where it is left
    out): `raise cases.fail(section, "apogee_altitude", "...")`."""
    e = values.error(key, message)
    return CaseError(str(e), e.errors)


def refuse_renamed(
    document: Document, renamed: Mapping[str, tuple[str, str]], sections: Iterable[str]
) -> None:
    """Refuses keys of an older form in the sections named, showing each one's new line: `renamed`
    maps the old key to its new name and unit ("" for none)."""
    for name in sections:
        section = document.data.get(name)
        if not isinstance(section, dict):
            continue
        hints = []
        for key, (new, unit) in renamed.items():
            if key in section:
                value = f"{section[key]} {unit}".rstrip()
                hints.append(f"'{key}: {section[key]}' is now '{new}: {value}'")
        if hints:
            raise CaseError(
                f"{document.path}: {name}: units go in the values now: " + "; ".join(hints)
            )


def ordered(data: Any, table: config.Table) -> Any:
    """A case's data with its keys in its table's order (`kind` first, each section's keys by its
    own table), any key the table does not know after them (for the reader to refuse): the order
    a file written from a form has."""
    if not isinstance(data, dict):
        return data
    out: dict[str, Any] = {}
    if "kind" in data:
        out["kind"] = data["kind"]
    for f in table.fields:
        if f.key not in data:
            continue
        value = data[f.key]
        if f.type in ("section", "part") and f.table is not None:
            value = ordered(value, f.table)
        elif f.type == "sections" and f.table is not None and isinstance(value, list):
            value = [ordered(item, f.table) for item in value]
        out[f.key] = value
    for key, value in data.items():
        out.setdefault(key, value)
    return out


def differences(
    cases: Sequence[dict[str, Any]], table: config.Table | None
) -> list[tuple[str, tuple[str | None, ...]]]:
    """What differs between cases of one kind: each key whose values are not all the same, by its
    path (`objective.duration`), with each case's value as its file writes it. A key left out says
    its default, marked so, and nothing where it has none or its section is not there. The names
    are not compared."""
    described = config.tables(table) if table is not None else {"root": None, "types": {}}
    found = _differences(list(cases), described["root"], described["types"], "")
    return [(path, values) for path, values in found if path not in ("kind", "name")]


def _differences(
    sections: list[dict[str, Any] | None], name: str | None, types: dict[str, Any], path: str
) -> list[tuple[str, tuple[str | None, ...]]]:
    """The differences in a section, its type's name in `types`; None: a case without it."""
    known = {f["key"]: f for f in types.get(name, {}).get("fields", [])}
    given = [s or {} for s in sections]
    out: list[tuple[str, tuple[str | None, ...]]] = []
    for key in dict.fromkeys([*known, *(k for s in given for k in s)]):
        f = known.get(key, {})
        if f.get("type") == "object":
            inner = [
                None
                if s is None or (key not in s and f.get("optional", False))
                else (s.get(key) or {})
                for s in sections
            ]
            if all(i is None or isinstance(i, dict) for i in inner):
                out += _differences(inner, f["of"], types, f"{path}{key}.")
                continue
        default = _said(f["default"]) if "default" in f else None
        values = [default if key not in s else _said(s[key]) for s in given]
        if len(set(values)) == 1 and not (None in sections and default is not None):
            continue
        left_out = f.get("form", {}).get("empty", default)
        shown = tuple(
            None
            if s is None
            else _said(s[key])
            if key in s
            else (None if left_out is None else f"{left_out} (default)")
            for s in sections
        )
        if len(set(shown)) > 1:
            out.append((path + key, shown))
    return out


def _said(value: Any) -> str:
    """A value as a file says it, a mapping or a list in a line."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict):
        return ", ".join(f"{k} {_said(v)}" for k, v in value.items())
    if isinstance(value, list):
        return ", ".join(_said(v) for v in value)
    return "" if value is None else str(value)


class _BlockDumper(yaml.SafeDumper):
    """Block style throughout: an empty mapping (a section left at its defaults) as the bare key,
    never the inline `{}`; such a key reads back as a section of defaults (`Section.section` with
    a default). A list's items indented under their key, as the files written by hand have them."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)


def _empty(data: Any) -> Any:
    if isinstance(data, dict):
        return {key: (None if value == {} else _empty(value)) for key, value in data.items()}
    if isinstance(data, list):
        return [_empty(value) for value in data]
    return data


_BlockDumper.add_representer(
    type(None), lambda dumper, _: dumper.represent_scalar("tag:yaml.org,2002:null", "")
)


def dump(data: dict[str, Any]) -> str:
    """A case's mapping as the text of a case file: block style, the keys in their order."""
    return yaml.dump(
        _empty(data),
        Dumper=_BlockDumper,
        default_flow_style=False,
        sort_keys=False,
        allow_unicode=True,
    )


def blank(table: config.Table, kind: str | None = None) -> str:
    """The text of a file from nothing: its `kind` and its table's required keys alone, each left
    empty (a section's with its own required keys, a list of sections' with one such item): a
    file that does not read until they are given."""

    def required(t: config.Table) -> dict[str, Any]:
        # Of values given one of a few ways, the first way's keys.
        keys = set(t.required_keys()) | {k for o in t.one_ofs for k in o.groups[0]}
        out: dict[str, Any] = {}
        for f in t.fields:
            if f.key not in keys:
                continue
            if f.type in ("section", "part") and f.table is not None:
                out[f.key] = required(f.table) or None
            elif f.type == "sections" and f.table is not None:
                item = required(f.table)
                out[f.key] = [item] if item else None
            else:
                out[f.key] = None
        return out

    data = required(table)
    return dump({"kind": kind, **data} if kind else data)


def document_of(data: dict[str, Any], path: str | Path) -> Document:
    """A case given as data (a form's), as if read from a file at `path` (where its messages
    point, and its relative paths start)."""
    if not isinstance(data, dict):
        raise CaseError(f"{path}: a case file is a mapping of sections")
    return Document(Path(path), hashlib.sha256(dump(data).encode()).hexdigest(), data)
