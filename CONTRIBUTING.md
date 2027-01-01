# Contributing to luneor

Thank you for your interest. Bug reports, cases that luneor designs wrongly or slowly, questions and ideas are all
welcome, as issues.

## Issues

- Report a bug: the case file that shows it (and the model file it flies in, where it is your own), luneor's and
  lunorbit's versions (`luneor --version`), what happened and what you expected.
- luneor designs low-thrust transfers of many revolutions on lunorbit's averaged dynamics and flies them in its full
  dynamics; ideas are weighed by what they would do for such transfers. The dynamics, the optimisation and the file
  formats of the models are lunorbit's: an issue about them belongs there.
- Security issues never go into a public issue: see [SECURITY.md](SECURITY.md).

## Pull requests

For now luneor takes no pull requests from outside Luna Space, and they are closed unmerged. If you would like to
contribute code, say so in an issue or write to info@lunaspace.eu first. A contribution then needs Luna Space's
contributor licence agreement, accepted once: the [Individual Contributor Licence Agreement](cla/individual.md) on your
own behalf, or the [Entity Contributor Licence Agreement](cla/entity.md) from your organisation if you contribute as
part of your work for it. You keep the copyright in your contributions; the agreement gives Luna Space a licence to use
them, including on terms other than the Mozilla Public License 2.0, and in return every public release that contains
them stays available under the MPL-2.0 or another open-source licence.

## Building and testing

luneor is a Python package on lunorbit's wheel (CPython 3.12 or later, Linux x86_64). The gate makes a venv with uv, then runs
ruff and the tests:

```bash
bash scripts/check.sh                 # .venv, the licence notices, ruff, pytest
python3 scripts/fetch_data.py         # the models' public data into data/ (the tests that fly need them)
.venv/bin/pytest -q tests/test_design.py
```

## Writing a change

- **Tests.** Every change comes with its tests, in `tests/`. A test that flies in a model with data files is skipped
  where `data/` has not got them.
- **Style.** ruff decides (`pyproject.toml`): lines of 100 columns, the rule sets listed there.
- **Case files.** A new key goes into its table (`src/luneor/tables.py`), with its unit, default and limits; the
  reader checks what spans several keys. YAML in block style only.
- **The guide.** The Python blocks of `docs/guide/` are run by `tests/test_docs.py`: keep them runnable, and update
  the page when what it shows changes.
- **Licence notice.** Each new source file starts with the MPL-2.0 notice of the existing files; the gate checks it.
- **Dependencies and other people's code.** A new dependency, or code taken from another project, is discussed in an
  issue first: it must be under a licence compatible with the MPL-2.0, and it is identified as third-party work when
  you submit it (section 5 of the agreement).
- **Text.** British spelling in anything a user reads ("licence", "behaviour"); LF line endings.
- **Pull requests.** One change each, with a description of what changed and why, and for a change to the design
  its effect on the example cases' figures.

## Conduct

Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md). Report a breach to info@lunaspace.eu.
