# The commands

<!-- Made by scripts/gen_reference.py. Do not edit. -->

`luneor --version` shows the versions of luneor and lunorbit. `luneor COMMAND --help` shows the arguments of a command.

| Command | Task |
|---|---|
| [`luneor check`](#luneor-check) | Reads case files, and shows their errors |
| [`luneor design`](#luneor-design) | Designs a low-thrust transfer |
| [`luneor sweep`](#luneor-sweep) | Designs a transfer for many values |
| [`luneor budget`](#luneor-budget) | Calculates the propellant and the duration of a mission |
| [`luneor init`](#luneor-init) | Makes a folder with the example case, the models and their data |
| [`luneor schema`](#luneor-schema) | Writes the JSON Schema of a case file, for an editor |

## `luneor check`

```
luneor check [-h] CASE [CASE ...]
```

| Argument | Description |
|---|---|
| `CASE` | One or more case files. |

## `luneor design`

```
luneor design [-h] [-o DIR] [-q] [--diagnose] CASE
```

| Argument | Description |
|---|---|
| `CASE` | A case file with `kind: design`. |
| `-o`, `--out` `DIR` | The folder for the results. The default is results/ and the name of the case file. |
| `-q`, `--quiet` | Do not show the iterations of the solver. |
| `--diagnose` | Always show the diagnosis of the last solve. Without this option, luneor shows it if the solver did not converge or the transfer does not reach its target. |

## `luneor sweep`

```
luneor sweep [-h] [-o DIR] [--processes N] CASE
```

| Argument | Description |
|---|---|
| `CASE` | A case file with `kind: sweep`. |
| `-o`, `--out` `DIR` | The folder for the results. The default is results/ and the name of the case file. |
| `--processes` `N` | The number of processes. It replaces the number in the case file. With 0, luneor selects the number. |

## `luneor budget`

```
luneor budget [-h] [-o DIR] CASE
```

| Argument | Description |
|---|---|
| `CASE` | A case file with `kind: budget`. |
| `-o`, `--out` `DIR` | The folder for the results. The default is results/ and the name of the case file. |

## `luneor init`

```
luneor init [-h] [--no-data] [--refresh] [directory]
```

| Argument | Description |
|---|---|
| `DIRECTORY` | The folder. The default is the current folder. |
| `--no-data` | Do not download data. Copy only the ephemeris that is in the package. |
| `--refresh` | Download the Earth orientation file again. |

## `luneor schema`

```
luneor schema [-h] [-o FILE] [--table] KIND
```

| Argument | Description |
|---|---|
| `KIND` | The kind of case file. One of: `budget`, `design`, `sweep`. |
| `-o`, `--out` `FILE` | The file. The default is the standard output. |
| `--table` | Write the table of the keys, from which a program can make a form. |

## Exit status

| Status | Meaning |
|---|---|
| 0 | The command was successful. |
| 1 | `check` found an error in a file, or `init` could not copy the data files. |
| 2 | An argument or a case file is not correct, or a design failed, or the propagation of a thrust law failed. |
| 3 | A solver did not converge, or a transfer does not reach its target, or the propellant of a budget does not fit in the tank. |

With the status 3, the command writes all its results. With the status 2, `sweep` also writes the results of all points, and `design` writes the design if only the propagation failed.
