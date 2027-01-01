# Third-party software and data

luneor's packages contain no third-party software: they are luneor's own Python files, its example case and its
example models, and one data file of another publisher (below). What it needs is installed beside it, each under its
own licence:

| Software | Used for | Licence |
|---|---|---|
| lunorbit | The dynamics, the optimisation, the files of the models | MPL-2.0 |
| NumPy | Arrays | BSD-3-Clause |
| PyYAML | Reading case files | MIT |
| plotly | The reports' charts; `plotly.js` is written into each report so that it reads offline | MIT |

## Data in the packages and in this repository

| File | What it is | Publisher | Terms |
|---|---|---|---|
| `data/de432s.bsp` (in a wheel `luneor/workspace/data/de432s.bsp`; `luneor init` copies it into a workspace's `data/`) | JPL's planetary ephemeris DE432s, the SPICE kernel of the planets', the Sun's and the Moon's places from 1950 to 2050; here the Sun behind the Earth's shadow | NASA's Jet Propulsion Laboratory, distributed by its Navigation and Ancillary Information Facility (NAIF) among the generic kernels: https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de432s.bsp | NAIF's rules (https://naif.jpl.nasa.gov/naif/rules.html): "Redistribution of SPICE kernels distributed by NAIF is permitted as long as they have not been modified." |

The file is NAIF's, unmodified: 10 895 360 bytes, SHA-256
`363f32e14f5255359ac32c4d38080cf28ab55564a5e16696a75f63394b666e9b`, which `luneor init` and the tests check. It is
not under luneor's licence. The ephemeris is JPL's (NAIF's note beside the file, `aareadme_de432s.txt`, says what
it was made for and covers), and the kernel and its format are of NAIF's SPICE system (C. H. Acton, "Ancillary data
services of NASA's Navigation and Ancillary Information Facility", Planetary and Space Science 44 (1), 65-70, 1996),
which we acknowledge with thanks.

## Data that is downloaded

The example models name other public data files, which `luneor init` and `scripts/fetch_data.py` download from their
publishers into a workspace's `data/`, each checked by its SHA-256. None of them is in luneor's packages or in this
repository: the example case needs none, and each stays under its publisher's own terms.

| File | Publisher |
|---|---|
| `de440s.bsp`, `gm_de440.tpc`, `pck00011.tpc`, `moon_pa_de440_200625.bpc`, `moon_de440_250416.tf` | NASA's Navigation and Ancillary Information Facility (NAIF) |
| `tab5.2a.txt`, `tab5.2b.txt`, `tab5.2d.txt`, `finals2000A.all` | The International Earth Rotation and Reference Systems Service (IERS) |
| `EIGEN-5C.gfc` | The International Centre for Global Earth Models (ICGEM) |
| `gl1800f_200_sha.tab` (the first degrees of GL1800F) | NASA's Planetary Data System, Geosciences Node |

A dependency or a data file added to a package is added here in the same change.
