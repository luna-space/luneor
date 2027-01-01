# Security

Report a vulnerability in luneor privately, by email to info@lunaspace.eu, not in a public issue: what is affected,
how to reproduce it, and the versions you tried. We acknowledge a report within five working days, agree a date for a
fix and its disclosure with you, and credit you unless you ask us not to.

Fixes go into the latest release; earlier releases are not patched.

luneor reads the case and model files it is given and writes results into the directory it is told; `luneor init`
and `scripts/fetch_data.py` download public data files over https from their publishers and check the fixed ones by
their SHA-256.
