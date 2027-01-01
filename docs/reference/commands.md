# The commands

<!-- Made by scripts/gen_reference.py; do not edit. -->

`luneor --version` prints luneor's version and lunorbit's; `--help` after any command prints what is below.

| Command | What it does |
|---|---|
| [`luneor check`](#luneor-check) | reads case files and reports what is wrong in them |
| [`luneor design`](#luneor-design) | the low-thrust transfer of a design case |
| [`luneor sweep`](#luneor-sweep) | a design case over a grid of its values |
| [`luneor budget`](#luneor-budget) | the propellant and the time, line by line |
| [`luneor init`](#luneor-init) | a workspace: the example case, the models and their public data |
| [`luneor schema`](#luneor-schema) | a kind's JSON Schema, for an editor's checks |

## `luneor check`

```
luneor check [-h] CASE [CASE ...]
```

| Argument | What it is |
|---|---|
| `CASE` | case files (YAML) |

## `luneor design`

```
luneor design [-h] [-o DIR] [-q] [--diagnose] CASE
```

| Argument | What it is |
|---|---|
| `CASE` | a case file of kind design (YAML) |
| `-o`, `--out` `DIR` | the results directory (default results/<case name>) |
| `-q`, `--quiet` | without the solver's iterations as they end |
| `--diagnose` | what holds the solve back, printed even where it converged (always where not) |

## `luneor sweep`

```
luneor sweep [-h] [-o DIR] [--processes N] CASE
```

| Argument | What it is |
|---|---|
| `CASE` | a case file of kind sweep (YAML) |
| `-o`, `--out` `DIR` | the results directory (default results/<case name>) |
| `--processes` `N` | worker processes (0: one per core; default the case file's, else one per core) |

## `luneor budget`

```
luneor budget [-h] [-o DIR] CASE
```

| Argument | What it is |
|---|---|
| `CASE` | a case file of kind budget (YAML) |
| `-o`, `--out` `DIR` | the results directory (default results/<case name>) |

## `luneor init`

```
luneor init [-h] [--no-data] [--refresh] [directory]
```

| Argument | What it is |
|---|---|
| `DIRECTORY` | the workspace (default: here) |
| `--no-data` | fetch nothing: the ephemeris in the package alone |
| `--refresh` | download the EOP file again |

## `luneor schema`

```
luneor schema [-h] [-o FILE] [--table] KIND
```

| Argument | What it is |
|---|---|
| `KIND` | the kind of file (budget, design, sweep) |
| `-o`, `--out` `FILE` | the file (default the standard output) |
| `--table` | its table document (a form's) instead |

`design`, `sweep` and `budget` exit 0 when every transfer was solved and reached its target (and a budget's propellant fits its tank), 3 when not, the results written all the same, and 2 when a file, an argument or a flight is wrong. `check` exits 1 when a file is wrong, `init` when the workspace could not be made.
