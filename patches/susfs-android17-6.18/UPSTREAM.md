# SUSFS Android 17 / Linux 6.18 port

The compatibility patches are from WildKernels/GKI_KernelSU_SUSFS commit
`d281ca6aedeaa07674350962aa0fa4ad826ec74f`, authored by TheWildJames.
The upstream repository licenses its original patches and scripts under
GPL-3.0-or-later.

The base SUSFS patch comes from simonpunk/susfs4ksu commit
`9b0b13f069673b9b07b713a5c66977de4d62b175` on `gki-android16-6.12`.
SUSFS source and its associated notices retain their upstream licensing.

`SOURCE.json` records the original paths, commits and SHA-256 digests.
`scripts/apply_susfs_618.py` applies the base patch, repairs the rejected kernel
files with the corresponding upstream patches, and checks the private lookup bit.
The existing BakaSU native type-key and context-buffer checks run afterward.
The application helper adds the upstream RCU caller comment to the pinned SUSFS
baseline so the upstream prototype hunk sees its expected context.
