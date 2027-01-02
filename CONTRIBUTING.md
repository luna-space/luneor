# Contribute to luneor

Thank you for your interest. Write an issue if you find a bug, if a design is wrong or slow, or if you have a question
or an idea.

## Issues

To report a bug, give this information:

- the case file that shows the bug, and its model file if you wrote it yourself
- the versions of luneor and lunorbit, which `luneor --version` shows
- what happened, and what you expected.

luneor designs low-thrust transfers with many revolutions. We accept an idea if it helps such transfers. The dynamics,
the optimisation and the format of the model files belong to [lunorbit](https://github.com/luna-space/lunorbit). Write
an issue about them in that project.

Do not write a public issue about a security problem. Read [SECURITY.md](SECURITY.md).

## Pull requests

At this time, we do not accept pull requests from outside Luna Space. We close them without a merge. If you want to
contribute code, first write an issue or send an email to info@lunaspace.eu.

Before we can use your contribution, you must accept our contributor licence agreement one time:

- the [Individual Contributor Licence Agreement](cla/individual.md), if you contribute on your own behalf
- the [Entity Contributor Licence Agreement](cla/entity.md), if you contribute as part of your work for an
  organisation.

You keep the copyright in your contribution. The agreement gives Luna Space a licence to use it, also on terms other
than the Mozilla Public License 2.0. In return, each public release that contains your contribution stays available
under the MPL-2.0 or another open-source licence.

## Build and test

luneor is a Python package that uses the wheel of lunorbit. You must have Linux on x86-64, CPython 3.12 or later, and
uv.

```bash
bash scripts/check.sh                 # make .venv, then check the licence notices, the style and the tests
python3 scripts/fetch_data.py         # get the public data of the models, which some tests need
.venv/bin/pytest -q tests/test_design.py
```

## Write a change

**Tests.** Each change must have tests in `tests/`. If `data/` does not have the files of a model, the tests that use
this model do not run.

**Code style.** ruff checks the style. `pyproject.toml` has its rules. A line has a maximum of 100 columns.

**Case files.** To add a key, add it to its table in `src/luneor/tables.py`, with its unit, its default and its
limits. If a rule needs more than one key, check it in the reader. Write YAML in block style only.

**The guide.** `tests/test_docs.py` runs the Python code of the pages in `docs/guide/`. If you change something that a
page shows, also change the page.

**Text.** Use short, complete sentences and British spelling. The [writing style of
lunorbit](https://github.com/luna-space/lunorbit/blob/main/docs/writing-style.md) has all the rules. Use LF line
endings.

**Licence notice.** Each new source file must start with the MPL-2.0 notice of the other files. `scripts/check.sh`
checks this.

**Dependencies and the code of other people.** Before you add a dependency, or code from another project, write an
issue. Its licence must be compatible with the MPL-2.0. Say that it is the work of a third party when you submit it,
as section 5 of the agreement requires.

**Pull requests.** Make one change in each pull request. Describe what you changed, and why. If you change the design,
also describe the effect on the results of the example cases.

## Conduct

All contributors must follow the [code of conduct](CODE_OF_CONDUCT.md). To report a violation, send an email to
info@lunaspace.eu.
