# The sweep: `kind: sweep`

<!-- Made by scripts/gen_reference.py; do not edit. -->

A quantity is written with its unit (`500 km`, `300 mN`), in any unit of its dimension; the units column lists the usual ones.

## Sweep

A design case solved at every combination of its variables' values.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `name` | text |  |  |  | Its name; none: the file's. |
| `design` | path of its file, or [Design](design.md#design) in place |  | required |  | The design case swept: a case file (relative to this one), or the case in place. |
| `fly` | true or false |  | `false` |  | Each point's law flown (the design case's flight section). |
| `processes` | integer |  | `0` | ≥ 0 | The processes (0: as the cores allow). |
| `details` | true or false |  | `false` |  | Each point's results written in full. |
| `variables` | list of [Variable](#variable) |  | required |  | The keys varied. |

## Variable

A key of the design case varied: its values listed, or spaced evenly from one to another.

One of: `values`, or `from` and `to` and `count`.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `key` | text |  | required |  | A dotted key of the design case ('spacecraft.thrust'). |
| `values` | list of text |  |  |  | Its values. |
| `from` | text |  |  |  | The first value. |
| `to` | text |  |  |  | The last value. |
| `count` | integer |  |  | ≥ 2 | How many, the ends included. |
