# The Python interface

The package's modules, from their docstrings: the same text `help( luneor.design.solve )` prints.

| Module | What it holds |
|---|---|
| [`luneor.design`](design.md) | The case and the designed transfer |
| [`luneor.flown`](flown.md) | The law flown in a model's full dynamics |
| [`luneor.resolved`](resolved.md) | The transfer solved again there |
| [`luneor.attitude`](attitude.md) | The attitude along the transfer |
| [`luneor.sweeps`](sweeps.md) | A case over a grid of its values |
| [`luneor.budgets`](budgets.md) | The propellant and the time, line by line |
| [`luneor.run`](run.md) | The sequence the command `luneor design` runs |
| [`luneor.cases`](cases.md) | Case files read and written |
| [`luneor.data`](data.md) | The models' public data files |

lunorbit's own interface, on which these are made, is in
[its documentation](https://github.com/luna-space/lunorbit/tree/main/docs/guide).
