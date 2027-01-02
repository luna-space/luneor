# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The documentation site (Read the Docs; locally `bash scripts/check.sh site`): Sphinx on the
repository's own Markdown (MyST), the Furo theme. The pages are the files as GitHub shows them; two
things are done in the build alone:

- a line `<!-- include: PATH -->` is replaced by that file (the README on the front page, the
  CHANGELOG);
- a link to a file of the repository that is no page of the site (a case, the licence, a module)
  goes to that file on GitHub, and a link to a page is made relative to the page that holds it (an
  included file's links were written from its own directory).

The Python pages (docs/api/) import the package from src/, with lunorbit as installed: the
docstrings and signatures are the source's own."""

import inspect
import os
import pathlib
import re
import sys

DOCS = pathlib.Path(__file__).resolve().parent
ROOT = DOCS.parent
GITHUB = "https://github.com/luna-space/luneor"

sys.path.insert(0, str(ROOT / "src"))


def _version() -> str:
    text = (ROOT / "src" / "luneor" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "(\d+\.\d+\.\d+)"', text).group(1)


project = "luneor"
author = "Luna Space Ltd."
copyright = "2027, Luna Space Ltd."  # noqa: A001 (Sphinx's name)
release = _version()
version = release

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
]
source_suffix = {".md": "markdown"}
root_doc = "index"
exclude_patterns = ["_build"]

myst_heading_anchors = 3
highlight_language = "none"

autodoc_member_order = "bysource"
autodoc_typehints = "signature"
autodoc_preserve_defaults = True
add_module_names = False
toc_object_entries_show_parents = "hide"
python_use_unqualified_type_names = True
python_maximum_signature_line_length = 90
default_role = "literal"  # `x` in a docstring is code

html_theme = "furo"
html_title = f"luneor {release}"
html_theme_options = {
    "source_repository": f"{GITHUB}/",
    "source_branch": "main",
    "source_directory": "docs/",
}


def _literal(code: str) -> str:
    return f"``{code}``"


def _escaped(text: str) -> str:
    """Plain text as reStructuredText: `code` spans literal, other markup characters escaped."""
    parts = re.split(r"(`[^`]+`)", text)
    for i, part in enumerate(parts):
        if i % 2:
            code = part[1:-1].strip()
            parts[i] = _literal(code) + ("\\ " if parts[i + 1][:1].isalnum() else "")
        else:
            part = (
                part.replace("\\", "\\\\")
                .replace("*", r"\*")
                .replace("|", r"\|")
                .replace("`", r"\`")
            )
            parts[i] = re.sub(r"_(?=\W|$)", r"\_", part)
    return "".join(parts)


_SECTION = re.compile(r"^(Arguments|Attributes|Returns|Raises|Example|Notes):$")
_ENTRY = re.compile(r"^(\*{0,2}[\w.]+(?:, \*{0,2}[\w.]+)*): (.*)$")
_YAML = re.compile(r"^[\w-]+:( |$)")


def _entries(lines: list[str]) -> list[str]:
    """The entries `name: text` of a section as a list. An entry can have a list of its own, in
    lines that start with "- " below it."""
    out = []  # (the indentation of the item, its names, its text)
    for line in lines:
        text = line.strip()
        if not text:
            continue
        m = _ENTRY.match(text) if not line.startswith(" ") else None
        if m:
            names = ", ".join(_literal(n) for n in m.group(1).split(", "))
            out.append((0, f"{names}: ", m.group(2)))
        elif text.startswith("- "):
            out.append((2, "", text[2:]))
        else:
            indent, names, before = out.pop() if out else (0, "", "")
            out.append((indent, names, f"{before} {text}".strip()))
    rows, last = [], 0
    for indent, names, text in out:
        if indent != last:  # a list in a list stands between blank lines
            rows.append("")
        rows.append(" " * indent + "- " + names + _escaped(text))
        last = indent
    return [*rows, ""]


def _docstring(app, what, name, obj, options, lines: list) -> None:
    """A docstring as reStructuredText: the text, then the sections Arguments, Attributes, Returns,
    Raises, Example and Notes, each with its lines indented."""
    out, body, section = [], [], None

    def flush() -> None:
        rows = inspect.cleandoc("\n" + "\n".join(body)).split("\n") if section else body
        if section:
            out.extend([f"**{section}**", ""])
        if section in ("Arguments", "Attributes", "Raises"):
            out.extend(_entries(rows))
        elif section == "Example":  # a part of a case file, or Python
            language = "yaml" if _YAML.match(rows[0]) else "python"
            out.extend([f".. code-block:: {language}", ""])
            out.extend([*(f"    {row}".rstrip() for row in rows), ""])
        else:
            out.extend(_prose(rows))

    for line in lines:
        m = _SECTION.match(line)
        if m or (section and line.strip() and not line.startswith(" ")):
            flush()
            body, section = [], m.group(1) if m else None
            if m:
                continue
        body.append(line)
    flush()
    lines[:] = out


def _prose(lines: list[str]) -> list[str]:
    """Plain text as reStructuredText. Between blank lines: a group indented as a whole is code;
    lines that start with "- " are a list; a line with its indented continuation is an entry, and a
    group that has one a list of entries; anything else is a paragraph."""
    groups, group = [], []
    for line in [*lines, ""]:
        if line.strip():
            group.append(line.rstrip())
        elif group:
            groups.append(group)
            group = []
    out = []
    code = False
    for group in groups:
        if all(line.startswith("    ") for line in group):
            if code:  # a blank line within it
                out += [*group, ""]
            else:
                out += [".. code-block:: python", "", *group, ""]
            code = True
            continue
        code = False
        entries, bulleted = [], any(line.startswith("- ") for line in group)
        for line in group:
            starts = line.startswith("- ") if bulleted else not line.startswith(" ")
            if starts or not entries:
                entries.append([line.removeprefix("- ").strip()])
            else:
                entries[-1].append(line.strip())
        if bulleted and not group[0].startswith("- "):  # a sentence, then its list
            out += [_escaped(" ".join(entries.pop(0))), ""]
        if bulleted or any(len(entry) > 1 for entry in entries):
            out += [f"- {_escaped(' '.join(entry))}" for entry in entries] + [""]
        else:
            out += [_escaped(" ".join(line.strip() for line in group)), ""]
    return out


_PAGES = {
    "README.md": "index.md",
    "CHANGELOG.md": "project/changelog.md",
    "CONTRIBUTING.md": "project/contributing.md",
}
_INDICES = ("api/README", "reference/README")
_LINK = re.compile(r"(\]\()([^)\s]+)(\))")
_INCLUDE = re.compile(r"^<!-- include: (\S+) -->$", re.MULTILINE)
_FENCE = re.compile(r"^\s*(```|~~~)")
_OWN = re.compile(re.escape(GITHUB) + r"/(?:blob|tree)/main/")


def _target(target: str, written_from: pathlib.Path, page_dir: pathlib.Path) -> str:
    """A link's target written from the directory `written_from`, for the page in `page_dir`."""
    if own := _OWN.match(
        target
    ):  # the repository's own address, in a page that a package index shows too
        target, written_from = target[own.end() :], ROOT
    elif re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
        return target
    path, hash_, anchor = target.partition("#")
    resolved = (written_from / path).resolve()
    if not resolved.exists():
        return target  # not a file: code that looks like a link, or a link the build will report
    relative = resolved.relative_to(ROOT)
    if relative.as_posix() in _PAGES:  # a file at the root whose page includes it
        resolved = DOCS / _PAGES[relative.as_posix()]
        relative = resolved.relative_to(ROOT)
    if relative.parts[:1] == ("docs",) and resolved.suffix == ".md":
        return os.path.relpath(resolved, page_dir) + hash_ + anchor
    kind = "tree" if resolved.is_dir() else "blob"
    return f"{GITHUB}/{kind}/main/{relative.as_posix()}" + hash_ + anchor


def _links(text: str, written_from: pathlib.Path, page_dir: pathlib.Path) -> str:
    """The text's Markdown links rewritten (_target), outside fenced code."""
    out, fenced = [], False
    for line in text.splitlines(keepends=True):
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            line = _LINK.sub(
                lambda m: m.group(1) + _target(m.group(2), written_from, page_dir) + m.group(3),
                line,
            )
        out.append(line)
    return "".join(out)


def _source_read(app, docname: str, source: list) -> None:
    page_dir = (DOCS / docname).parent

    def include(m):
        path = (page_dir / m.group(1)).resolve()
        return _links(path.read_text(encoding="utf-8"), path.parent, page_dir)

    # The page's own links first: an included file's were rewritten from its own directory.
    source[0] = _INCLUDE.sub(include, _links(source[0], page_dir, page_dir))
    if docname in _INDICES:  # the folder's other pages, in the side bar below this one
        pages = list(
            dict.fromkeys(re.findall(r"\]\(([\w-]+)\.md\)", source[0]))
        )  # in the order it links them
        source[0] += "\n```{toctree}\n:hidden:\n\n" + "\n".join(pages) + "\n```\n"


def _signature(app, what, name, obj, options, signature, returns):
    """A dataclass's default made by a factory, as Python writes one left out."""
    return (signature.replace("<factory>", "..."), returns) if signature else None


def setup(app):
    app.connect("source-read", _source_read)
    app.connect("autodoc-process-docstring", _docstring)
    app.connect("autodoc-process-signature", _signature)
