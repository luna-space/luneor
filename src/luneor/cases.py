# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Read and write case files.

A case file is a YAML file in block style. It contains a `kind`, for example `design`, and sections
with keys. A value with a dimension contains its unit: `altitude: 500 km`, `thrust: 15 mN`.

To read a case, use the function of its module, for example `luneor.design.read_case`. The functions
here are for a tool of your own:

- `load` reads a file, and `parse` reads a text. They return a `Document`.
- `read` reads the values of a document with a table from `luneor.tables`. It finds all the errors
  in the file at the same time.
- `dump` writes a case as text. `blank` writes an empty case.

Example:
    from luneor import cases, design, tables

    document = cases.load("cases/gto-geo.yaml")
    values = cases.read(document, tables.DESIGN_CASE)
    print(values["spacecraft"]["thrust"])  # [mN]

    case = design.case_of(document)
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
    """luneor cannot read a case file.

    The message has one line for each error. Each line gives the place of the error and what is not
    correct.

    Arguments:
        message: The message.
        errors: The errors with their places.

    Attributes:
        errors: The errors. Each is a `lunorbit.config.Located` with the path of the key, the line
            and the column.
    """

    def __init__(self, message: str, errors: Sequence[config.Located] = ()) -> None:
        super().__init__(message)
        self.errors = list(errors)


@dataclass(frozen=True)
class Document:
    """A parsed case file.

    Attributes:
        path: The path of the file.
        sha256: The SHA-256 of the text.
        data: The contents of the file as a dictionary.
        text: The text of the file. It is `None` if the case does not come from a text. Then the
            errors do not contain lines and columns.
    """

    path: Path
    sha256: str
    data: dict[str, Any]
    text: str | None = None

    @property
    def kind(self) -> str:
        """The kind of the case file, for example `"design"`."""
        kind = self.data.get("kind")
        if not isinstance(kind, str):
            raise CaseError(
                f"{self.path}: the key 'kind' is missing, or its value is not a text. It gives the "
                "type of the case, for example 'kind: design'."
            )
        return kind


def beside(document: Document, path: str | Path) -> Path:
    """Return the path of a file that a case names. The path is relative to the directory of the
    case file.
    """
    return Path(os.path.normpath(document.path.parent / path))


def load(path: str | Path) -> Document:
    """Read a case file.

    The function finds errors in the YAML syntax only. `read` finds the errors in the keys and the
    values.

    Arguments:
        path: The path of the file.

    Raises:
        CaseError: luneor cannot open the file, or the file is not a YAML mapping.
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise CaseError(f"{path}: {e.strerror or e}") from e
    return parse(text, path)


def parse(text: str, path: str | Path) -> Document:
    """Read the text of a case file.

    Arguments:
        text: The text.
        path: The path of the file to which the text belongs. The file does not have to exist.
            luneor uses the path in the messages, and as the start of relative paths.

    Raises:
        CaseError: The text is not a YAML mapping.
    """
    path = Path(path)
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise CaseError(f"{path}: the file is not correct YAML: {e}") from e
    if not isinstance(data, dict):
        raise CaseError(f"{path}: a case file must be a mapping of sections.")
    return Document(path, hashlib.sha256(text.encode()).hexdigest(), data, text)


def read(document: Document, table: config.Table | Mapping[str, config.Table]) -> config.Values:
    """Read the values of a document with the table of its kind.

    Arguments:
        document: The document.
        table: The table from `luneor.tables`, or a dictionary with a table for each kind.

    Returns:
        The values, in the units of the table. `values["start"]["altitude"]` is the altitude [km].

    Raises:
        CaseError: The document has one or more errors. The message gives the line and the column of
            each error.
    """
    source = document.text if document.text is not None else document.data
    try:
        return config.read(source, table, document.path)
    except config.ReadError as e:
        raise CaseError(str(e), e.errors) from None


def fail(values: config.Values, key: str | None, message: str) -> CaseError:
    """Return the error for a value that does not agree with a different value.

    Arguments:
        values: The section that contains the key.
        key: The key. `None` is the full section.
        message: What is not correct.

    Example:
        raise cases.fail(section, "apogee_altitude", "the value is less than the perigee altitude")
    """
    e = values.error(key, message)
    return CaseError(str(e), e.errors)


def refuse_renamed(
    document: Document, renamed: Mapping[str, tuple[str, str]], sections: Iterable[str]
) -> None:
    """Raise an error if a case has keys from an old version of the file format.

    Arguments:
        document: The document.
        renamed: For each old key, the new key and the unit. The unit can be an empty text.
        sections: The names of the sections to examine.

    Raises:
        CaseError: A section has an old key. The message gives the correct line.
    """
    for name in sections:
        section = document.data.get(name)
        if not isinstance(section, dict):
            continue
        hints = []
        for key, (new, unit) in renamed.items():
            if key in section:
                value = f"{section[key]} {unit}".rstrip()
                hints.append(f"'{new}: {value}' in place of '{key}: {section[key]}'")
        if hints:
            raise CaseError(
                f"{document.path}: {name}: the unit must be in the value, not in the key. Write "
                + ", and ".join(hints)
            )


def ordered(data: Any, table: config.Table) -> Any:
    """Return the data of a case with the keys in the sequence of the table.

    `kind` is the first key. Keys that are not in the table are at the end.

    Arguments:
        data: The data of the case.
        table: The table of its kind.
    """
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
    """Return the keys that have different values in some cases of one kind.

    Arguments:
        cases: The data of each case.
        table: The table of their kind, or `None`.

    Returns:
        For each key with a difference, its path and its value in each case. An example of a path is
        `objective.duration`. If a case does not contain the key, the value is the default, with the
        word "(default)". It is `None` if there is no default, or if the case does not contain the
        section. The function does not compare the names of the cases.
    """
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
    """Return the text of a case file from the data of a case.

    Arguments:
        data: The data of the case. The text has the keys in the same sequence.
    """
    return yaml.dump(
        _empty(data),
        Dumper=_BlockDumper,
        default_flow_style=False,
        sort_keys=False,
        allow_unicode=True,
    )


def blank(table: config.Table, kind: str | None = None) -> str:
    """Return the text of a case file with only the necessary keys, without values.

    If there is more than one way to give a value, the text contains the first way. You must write
    the values before luneor can read the file.

    Arguments:
        table: The table of the kind, from `luneor.tables`.
        kind: The kind, for the first line of the text.

    Example:
        print(cases.blank(tables.DESIGN_CASE, "design"))
    """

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
    """Return a document from the data of a case.

    Arguments:
        data: The data, with the values as a case file has them: `"500 km"`.
        path: The path of the file to which the data belong. The file does not have to exist. luneor
            uses the path in the messages, and as the start of relative paths.

    Raises:
        CaseError: `data` is not a dictionary.
    """
    if not isinstance(data, dict):
        raise CaseError(f"{path}: a case file must be a mapping of sections.")
    return Document(Path(path), hashlib.sha256(dump(data).encode()).hexdigest(), data)
