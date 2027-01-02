# Security

Report a vulnerability by email to info@lunaspace.eu. Do not write a public issue about it. In the email, say:

- what the vulnerability affects
- how we can reproduce it
- which versions you tested.

We reply in a maximum of five working days. We agree with you on a date for the correction and for its publication. We
name you in the release notes, unless you ask us not to.

We correct the latest release only.

luneor reads the case files and the model files that you give it. It writes its results into the folder that you
select. `luneor init` and `scripts/fetch_data.py` download public data files with HTTPS. They compare the SHA-256
checksum of each file that does not change.
