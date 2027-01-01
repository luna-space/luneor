# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The guide's Python examples run as written; the reference pages are the tables' and the parser's;
and what a user reads cites no internal document."""

import ast
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "guide"


def python_blocks(page: Path) -> list[str]:
    return re.findall(r"```python\n(.*?)```", page.read_text(), flags=re.S)


@pytest.mark.parametrize("page", sorted(GUIDE.glob("*.md")), ids=lambda p: p.name)
def test_guide_examples_run(page, tmp_path, capsys):
    # A page's blocks are read in order: a later one has the names of the ones before.
    names = {"output": tmp_path}
    for block in python_blocks(page):
        exec(compile(block, str(page), "exec"), names)  # noqa: S102


def test_reference_is_current():
    """docs/reference/ is what scripts/gen_reference.py makes."""
    script = ROOT / "scripts" / "gen_reference.py"
    spec = importlib.util.spec_from_file_location("gen_reference", script)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    made = generator.pages()
    folder = ROOT / "docs" / "reference"
    assert sorted(made) == sorted(p.name for p in folder.glob("*.md"))
    for name, text in made.items():
        assert (folder / name).read_text(encoding="utf-8") == text, f"{name}: run {script.name}"


def read_by_users():
    """(where, text) of what a user reads: pages, cases and models, the package's strings."""
    for pattern in ("*.md", "docs/**/*.md", "cases/*.yaml", "models/*.yaml"):
        for path in ROOT.glob(pattern):
            yield path.name, path.read_text(encoding="utf-8")
    for path in (ROOT / "src" / "luneor").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield f"{path.name}:{node.lineno}", node.value


def test_no_internal_document_is_cited():
    """lunorbit's design documents are internal: no number of one stands where a user reads."""
    cited = [
        f"{where}: {m.group(0)}"
        for where, text in read_by_users()
        for m in re.finditer(r"\b(?:[Ss]pecs?|ADRs?)[\s-]+\d{4}\b", text)
    ]
    assert not cited
