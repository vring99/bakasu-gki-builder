# Required native SUSFS repairs for newer Pro releases

On 2026-11-29, an OPD2413 running Pro 35305 / GKI 6.6.89 reproduced an
application startup failure before its code ran. Zygote reported
`selinux_android_setcontext` with `EINVAL` for a target-SDK-28 application.
The valid domain was `untrusted_app_27` with application and user MCS categories.

Temporarily disabling feature 4 allowed the application to display in 422 ms.
Restoring the feature reproduced the same error. SELinux remained Enforcing,
and the persistent feature-config SHA-256 was unchanged. Native tracing found
the rejection in `susfs_security_context_to_sid_core`, called from
`handle_sel_write_context`, before MLS parsing or context-validity checks.

The published 35305 GKI 6.6.89 job [140026633843](https://github.com/vring99/bakasu-gki-builder/actions/runs/45853758700/job/140026633843)
explicitly marked `Repair native BakaSU Pro SUSFS type keys` as **skipped**.
Its condition allowed only versions 35285 and 35295. Both the exact type-key
repair and the native context-buffer/retry repair were therefore omitted.
The device image has not yet been matched to that artifact by hash.

Both Bazel and Make workflows now require these repairs for SUSFS-enabled
BakaSU Pro versions 35285 and later. Each script must apply successfully and
pass `--check`; failure stops the job. Historical 35275 builds retain their
original integration, and builds without SUSFS have no external SUSFS source
to repair. Packaging defaults and the full kernel matrices are unchanged.

The regression evaluates the actual workflow predicates against 35275, 35285,
35295, 35305, 35315 and future versions. It fails on the previous allowlist
and also checks variant/SUSFS gating. Existing execution tests verify that
either repair or validation failure stops the shell before compilation.

Workflow and host-test success do not establish device acceptance. A rebuilt
kernel still needs the same application's startup test with feature 4 enabled.
