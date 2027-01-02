# The sweep: `kind: sweep`

<!-- Made by scripts/gen_reference.py. Do not edit. -->

Write each quantity with its unit, for example `500 km` or `300 mN`. The column Units shows the usual units. You can use all other units of the same dimension too.

In the column Default, `required` means that you must give the key. If you omit a section, luneor uses the defaults of its keys, or does what its description says.

## Sweep

The designs of one case for all combinations of the values of some keys.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `name` | text |  |  |  | The name of the sweep in the results. The default is the name of the file. |
| `design` | path of a file, or a [Design](design.md#design) in this file |  | required |  | The design case: the path of its file, relative to this file, or the case itself. |
| `fly` | true or false |  | `false` |  | Propagate the thrust law of each point. The design case must have a section `flight`. |
| `processes` | integer |  | `0` | ≥ 0 | The number of processes, with a maximum of one for each point. With 0, luneor uses 80 % of the processor cores. |
| `details` | true or false |  | `false` |  | Write the full results of each point too, to the folder `points/`. |
| `variables` | list of [Variable](#variable) |  | required |  | The keys that change, with their values. |

## Variable

A key of the design case with its values: a list, or equal steps between two values.

Give the keys of only one of these groups:

- `values`
- `from`, `to` and `count`

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `key` | text |  | required |  | The key of the design case, with dots between its parts: `spacecraft.thrust`. |
| `values` | list of text |  |  |  | The values, as you write them in the design case. |
| `from` | text |  |  |  | The first value. |
| `to` | text |  |  |  | The last value. |
| `count` | integer |  |  | ≥ 2 | The number of values, with the first and the last. |
