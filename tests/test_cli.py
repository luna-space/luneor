# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The command line: the versions, and case files checked."""

import re
import subprocess
import sys
from pathlib import Path

import lunorbit
import pytest

import luneor
from luneor.cli import main


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert f"luneor {luneor.__version__} (lunorbit {lunorbit.__version__})" in out


def test_check_reports_bad_files(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("kind: design\nstart: {altitude: 500 km}\n")
    assert main(["check", str(bad)]) == 1
    assert "flow style" in capsys.readouterr().err


def test_no_command_prints_help(capsys):
    assert main([]) == 2
    assert "check" in capsys.readouterr().out


@pytest.mark.parametrize(
    "command",
    ["check", "design", "sweep", "budget", "init", "schema"],
)
def test_every_command_prints_its_help(command, capsys):
    with pytest.raises(SystemExit) as e:
        main([command, "--help"])
    assert e.value.code == 0
    assert "usage" in capsys.readouterr().out


def test_init_makes_a_workspace(tmp_path, capsys):
    # The example case and the models (a checkout's here), results/, and the ephemeris that comes
    # with the package, nothing fetched; a file already there is kept.
    from luneor import data

    space = tmp_path / "space"
    (space / "cases").mkdir(parents=True)
    (space / "cases" / "gto-geo-budget.yaml").write_text("mine\n")
    assert main(["init", str(space), "--no-data"]) == 0
    assert (space / "cases" / "gto-geo-budget.yaml").read_text() == "mine\n"
    assert (space / "cases" / "gto-geo.yaml").is_file()
    assert (space / "models" / "full.yaml").is_file()
    assert (space / "results").is_dir()
    assert [f.name for f in (space / "data").iterdir()] == list(data.SHIPPED)
    copied, own = (folder / "de432s.bsp" for folder in (space / "data", data.CHECKOUT))
    assert copied.read_bytes() == own.read_bytes()
    assert "luneor design" in capsys.readouterr().out
    # The cases of the workspace read as the repository's do.
    assert main(["check", str(space / "cases" / "gto-geo-sweep.yaml")]) == 0
    # Again: nothing to copy.
    assert data.copy_shipped(space / "data") == []


def _catalogue(monkeypatch, answers):
    """lunorbit.data's `fetch` with a download that `answers( name )` gives, a file's bytes or an
    OSError, without the checksums; the calls' names and ages."""
    import lunorbit

    from luneor import data

    calls = []

    def fetch(directory, sets, *, names, max_age, progress):
        (name,) = names
        calls.append((name, max_age))
        target = directory / name
        if target.is_file() and max_age > 0:
            progress(None, "present")
            return
        given = answers(name)
        if isinstance(given, OSError):
            raise lunorbit.Error(f"{name}: not fetched from https://example.invalid: {given}")
        target.write_bytes(given)
        progress(None, "fetched")

    monkeypatch.setattr(data.public, "fetch", fetch)
    return calls


def test_init_goes_on_where_a_publisher_does_not_answer(tmp_path, capsys, monkeypatch):
    """The workspace is made and the other files fetched; what could not be is named."""
    from luneor import data

    def answers(name):
        return OSError("no answer") if name.startswith(("tab5", "finals")) else b""

    calls = _catalogue(monkeypatch, answers)
    space = tmp_path / "space"
    assert main(["init", str(space)]) == 0
    printed = capsys.readouterr()
    assert "tab5.2a.txt: not fetched from https://example.invalid: no answer" in printed.out
    assert "EIGEN-5C.gfc: fetched" in printed.out
    assert "de432s.bsp: present" in printed.out  # the package's copy
    assert "these files: tab5.2a.txt, tab5.2b.txt, tab5.2d.txt, finals2000A.all." in printed.err
    assert [name for name, _ in calls] == [f.name for f in data.FILES]
    assert (space / "cases" / "gto-geo.yaml").is_file()
    # Without a list for the failures the first one is raised.
    with pytest.raises(RuntimeError, match="no answer"):
        list(data.fetch(space / "data"))


def test_the_data_directory(tmp_path, monkeypatch):
    from luneor import data, flown

    # The environment's, else data/ under the current directory, else the checkout's.
    monkeypatch.delenv(data.ENVIRONMENT, raising=False)
    monkeypatch.chdir(tmp_path)
    assert data.directory() == data.CHECKOUT
    (tmp_path / "data").mkdir()
    assert data.directory() == tmp_path / "data"
    monkeypatch.setenv(data.ENVIRONMENT, str(tmp_path / "elsewhere"))
    assert data.directory() == tmp_path / "elsewhere"
    assert flown.de432s() == tmp_path / "elsewhere" / "de432s.bsp"
    # A workspace's data/ are named where the environment names none.
    monkeypatch.delenv(data.ENVIRONMENT)
    data.use_workspace(tmp_path)
    assert data.directory() == (tmp_path / "data").resolve()
    monkeypatch.delenv(data.ENVIRONMENT)


def test_the_script_without_the_engine():
    """A Python without lunorbit (the one .venv is made of) goes on as the checkout's own."""
    from luneor import data

    root = data.examples()
    base = Path(sys.base_prefix) / "bin" / f"python3.{sys.version_info.minor}"
    if not (root / ".venv" / "bin" / "python").is_file() or not base.is_file():
        pytest.skip("no .venv in the checkout, or no Python beside it")
    done = subprocess.run(  # noqa: S603
        [str(base), str(root / "scripts" / "fetch_data.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "--refresh" in done.stdout


def test_the_models_files():
    """What the models name is in the list (models/*.yaml)."""
    from luneor import data

    names = {f.name for f in data.FILES}
    assert set(data.SHIPPED) < names
    for model in sorted((data.examples() / "models").glob("*.yaml")):
        named = set(re.findall(r"data/([\w.-]+)", model.read_text()))
        assert named <= names, model.name


def test_the_data_fetched(tmp_path, monkeypatch):
    """A fixed file from a local directory that has it by its checksum, the others fetched; the EOP
    file again on `refresh`."""
    from luneor import data

    files = [f for f in data.FILES if f.name in ("de432s.bsp", "EIGEN-5C.gfc", "finals2000A.all")]
    monkeypatch.setattr(data, "FILES", tuple(files))
    calls = _catalogue(monkeypatch, lambda name: b"given")
    into = tmp_path / "space" / "data"
    local = data.CHECKOUT  # the repository's DE432s
    (other := tmp_path / "other").mkdir()
    (other / "EIGEN-5C.gfc").write_text("not the field")
    lines = list(data.fetch(into, local=other))
    assert lines == ["finals2000A.all: fetched", "EIGEN-5C.gfc: fetched", "de432s.bsp: fetched"]
    (into / "de432s.bsp").unlink()
    assert f"de432s.bsp: copied from {local}" in list(data.fetch(into, local=local))
    assert (into / "de432s.bsp").read_bytes() == (local / "de432s.bsp").read_bytes()
    calls.clear()
    assert list(data.fetch(into)) == [f"{f.name}: present" for f in files]
    assert {age for _, age in calls} == {7 * 86400.0}
    assert "finals2000A.all: fetched" in list(data.fetch(into, refresh=True))
