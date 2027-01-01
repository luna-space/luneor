# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The command line: the versions, and case files checked."""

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
    assert data.sha256(space / "data" / "de432s.bsp") == data.sha256(data.CHECKOUT / "de432s.bsp")
    assert "luneor design" in capsys.readouterr().out
    # The cases of the workspace read as the repository's do.
    assert main(["check", str(space / "cases" / "gto-geo-sweep.yaml")]) == 0
    # Again: nothing to copy.
    assert data.copy_shipped(space / "data") == []


def test_init_goes_on_where_a_publisher_does_not_answer(tmp_path, capsys, monkeypatch):
    """The workspace is made and the other files fetched; what could not be is named."""
    from luneor import data

    def download(url, target, first=None):
        if "iers" in url:
            raise OSError("no answer")
        target.write_bytes(b"")

    monkeypatch.setattr(data, "download", download)
    monkeypatch.setattr(data, "fetch_fixed", fetched := _fetched(data, download))
    space = tmp_path / "space"
    assert main(["init", str(space)]) == 0
    printed = capsys.readouterr()
    assert "tab5.2a.txt: not fetched (no answer)" in printed.out
    assert "EIGEN-5C.gfc: downloaded" in printed.out
    assert f"{data.EOP[0]}: not fetched (no answer)" in printed.out
    assert "not fetched: tab5.2a.txt, tab5.2b.txt, tab5.2d.txt, finals2000A.all." in printed.err
    assert fetched.names[0] == "de432s.bsp"  # present already: the package's copy
    assert (space / "cases" / "gto-geo.yaml").is_file()
    # Without a list for the failures the first one is raised.
    with pytest.raises(OSError, match="no answer"):
        list(data.fetch(space / "data"))


def _fetched(data, download):
    """`data.fetch_fixed` without the checksums of what a test's download writes."""

    def fetch_fixed(into, name, url, expected, local=None):
        fetch_fixed.names.append(name)
        if (into / name).is_file():
            return "present"
        download(url, into / name)
        return f"downloaded from {url}"

    fetch_fixed.names = []
    return fetch_fixed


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


def test_the_data_fetched(tmp_path, monkeypatch):
    import hashlib

    from luneor import data

    # A fixed file from a local directory by its hash, the EOP file by a download; then both
    # present.
    local = tmp_path / "local"
    local.mkdir()
    (local / "table.txt").write_text("a table\n")
    digest = hashlib.sha256(b"a table\n").hexdigest()
    monkeypatch.setattr(data, "FIXED", [("table.txt", "https://example.invalid/table.txt", digest)])
    downloads = []

    def download(url, target, first=None):
        downloads.append(url)
        target.write_text("eop\n")

    monkeypatch.setattr(data, "download", download)
    into = tmp_path / "space" / "data"
    lines = list(data.fetch(into, local=local))
    assert lines[0] == f"table.txt: copied from {local}"
    assert (into / "table.txt").read_text() == "a table\n"
    assert downloads == [data.EOP[1]]
    again = list(data.fetch(into))
    assert again == ["table.txt: present", f"{data.EOP[0]}: present (0.0 days old)"]
    # A file that is the first bytes of its URL's is asked for and checked as those.
    asked = []
    monkeypatch.setattr(
        data, "download", lambda url, target, first: (asked.append(first), target.write_text("a t"))
    )
    digest_of_three = hashlib.sha256(b"a t").hexdigest()
    monkeypatch.setattr(data, "FIXED", [("head.txt", "https://example.invalid/h", digest_of_three)])
    monkeypatch.setattr(data, "FIRST_BYTES", {"head.txt": 3})
    assert next(iter(data.fetch(into))).startswith("head.txt: downloaded")
    assert asked == [3]
    monkeypatch.setattr(data, "download", download)
    # A file whose hash is not the expected one is not kept.
    monkeypatch.setattr(data, "FIXED", [("other.txt", "https://example.invalid/other.txt", digest)])
    with pytest.raises(RuntimeError, match="SHA-256"):
        list(data.fetch(into))
    assert not (into / "other.txt").exists()
