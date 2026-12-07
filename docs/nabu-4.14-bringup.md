# Xiaomi Pad 5 nabu 4.14.180 bring-up

## Scope and fixed sources

This is a device-specific built-in Pro target, not a GKI or generic 4.14 LKM.
Kernel compilation runs on GitHub Actions only. The tested ROM is Android 13
V14.0.7.0.TKXCNXM on Xiaomi Pad 5 (nabu).

| Component | Repository | Commit |
| --- | --- | --- |
| Kernel | MiCode/Xiaomi_Kernel_OpenSource | 71b6effd2dfa8f703dd1ea17acd1323b2fd3cf6c |
| BakaSU Pro 4.3.0 / 35345 | vring99/BakaSU | 078c767ae8ac73818e982c3806a74a3f12100011 |
| Audio | MiCode/vendor_qcom_opensource_audio-kernel | d41f8e1a6827294af6a61adbe18544518e750166 |
| WLAN | MiCode/vendor_qcom_opensource_wlan_qcacld-3.0 | ec6815450ff18c9578346c0508ed19605154e47b |
| Original touch firmware | vring99/BakaSU, private firmware branch | b2dec047b49bbc7b818c3b13875f5500c012285e |

## Reproduced failures and fixes

1. Android reached bpfloader but did not finish booting. The public kernel's
   BPF_GET_COMM_HASH enum insertion shifted BPF_OBJ_GET_INFO_BY_FD to 16, while
   Android expected 15. prepare_nabu_bpf_abi.py restores all standard IDs and
   assigns the vendor command 0x10000. Its read-only check rejects mismatches;
   the regression fixture reproduces the original shift and tests idempotence.
2. Factory vendor modules rejected the candidate kernel's module_layout CRC
   (0x6550ef7e versus factory 0x92d784f3). Official nabu audio and WLAN sources
   are compiled in instead. MODVERSIONS and SELinux remain enabled; no CRC
   rewriting, module-force loading or warning suppression is used. This does
   not establish compatibility for other original external modules.
3. The public tree lacks the optional LAST_TOUCH_EVENTS implementation. Its
   config stays disabled without removing the actual touchscreen driver.
4. Touch firmware is embedded in the factory kernel, not the public source.
   Eight exact blobs were extracted from the verified original boot, stored
   separately in the private firmware branch, hash-checked and compiled in
   using CONFIG_EXTRA_FIRMWARE. All eight compiled blobs were byte-checked.
   No complete factory boot was published. A ramdisk-only approach was not
   used because the ROM switches root to the system filesystem.
5. Built-in WLAN needs firmware services to be ready. The bounded service.d
   script nabu-35345-builtin-wlan.sh waits for cnss-daemon, then triggers the
   original boot_wlan interface only if needed. It checks nabu and the tested
   kernel release and skips the original stock kernel.

## Cloud build and installed artifact

- Workflow: .github/workflows/kernel-xiaomi-pad5-nabu.yml.
- Builder commit: ea95c71e0ef647197653ea3f304c0af6c458ea40.
- Successful run: https://github.com/vring99/bakasu-gki-builder/actions/runs/47679127470.
- Artifact: 16000083189, nabu-4.14.180-pro.
- Artifact ZIP SHA-256: a90f19726ce1919fadc2c1a707e7f642d252158ffffe15b54f324386487dcfd4.
- Installed boot image SHA-256: 471482df2e33310a6e2efad0a117a954e02a598df358667bc87b347cfebd3b37.

The exact final image passed temporary boot before installation to boot_a.
Full boot_a readback matched the installed image. boot_b, vendor_boot_a and
dtbo_a retained their baseline hashes. The rollback boot and local diagnostic
receipts are retained; this target was not published to OSS.

## Acceptance and limits

After persistent boot, boot_completed was 1 and the boot animation stopped.
Manager and built-in driver both reported 35345/6. An explicitly authorized
temporary ADB test obtained UID 0 in u:r:muxin_system:s0 with SELinux Enforcing.
BPF programs loaded. WLAN initialized automatically, exposed wlan0 and returned
scan results. Touch firmware reported version 25, a 32 by 50 matrix and PID
5953, including a software wake/resume check. The audio card and 125 /dev/snd
nodes were present.

Temporary com.android.shell Root authorization was then switched off in the
manager. The switch read false, the home page reported zero superusers and
the same debug-su request was denied. No permanent ADB Root grant is retained.

These results do not establish physical finger input, stylus, camera, audible
playback, Internet access or long-duration stability. Physical touch feedback
from the user is still pending. Process isolation remains unsupported, as
explicitly allowed for this device-specific target. Do not apply this image
to another device or infer that every stock vendor module is compatible.

## Device-specific AnyKernel3 package

scripts/package_nabu_ak3.py packages the accepted artifact without a new kernel
build. Supply --artifact, --anykernel and --output. The AnyKernel3 checkout must
be osm0sis/AnyKernel3 at 41f04bdb4ee30a44e429c2c1131d5e8bb32b15f1.
The package includes upstream LICENSE, unmodified installer/core/tools and the
nabu overlay from packaging/nabu. The raw ARM64 Image is hash-checked against
the already installed kernel; the Xiaomi Image-dtb container and appended DTBs
are deliberately excluded.

The package targets nabu, Android 13, boot header v3 and the active boot slot.
It preserves the original clean ramdisk, boot parameters and separate vendor
DTB. A recognized Magisk ramdisk must have a restorable backup; otherwise the
installation aborts instead of combining two Root implementations. The WLAN
service script is installed only when absent, or reused if byte-identical;
different existing content and symlinks are rejected. Decrypted /data access
is required. The installer verifies its payload checksums and boot readback.
No vendor_boot, dtbo, vbmeta, other slot or vendor modules are flashed.

AnyKernel3 packaging is not broader hardware/vendor compatibility. This manual
flavor remains a nabu 4.14 target without SUSFS or process isolation. Host regression tests
exercise the overlay's branches with mocked magiskboot; these are not actual
magiskboot repacking or AK3 installation tests. The tablet went offline before
the planned device-side file-only repack check. The existing boot installation
acceptance applies to the kernel payload, not to an AK3 flash that did not occur.

## Seccomp diagnosis and SUSFS candidate

A later authorized R-debug session rechecked the same persistent boot. The
running kernel exposed CONFIG_SECCOMP=y and CONFIG_SECCOMP_FILTER=y. SystemUI,
Settings and system_server reported Seccomp 2; the Pro manager and the Root-
allowed R-debug app reported 0. The pinned Pro setuid_hook.c intentionally calls
disable_seccomp() for allowed apps below kernel 5.10. HomeRuntimeRepository.kt
queries PR_GET_SECCOMP for the manager process, not global kernel capability.
No Seccomp capability repair or forced filter was needed. The remote round was
ended after five diagnostic commands without flashing or rebooting.

The user then requested SUSFS support. The pro-susfs flavor uses the 4.14
SUSFS v2.4.0 patch from JackA1ltman/NonGKI_Kernel_Build_2nd, fixed at
64fdd124a5c28c2e0d0ff31ffaf870b2074811c4. The normalized reference patch SHA-256
is e7cfab42e063ab5409345389206091d85e07fb1d0fc720c4d495026e4c5aa659.
prepare_nabu_susfs.py checks source identity, adapts the nabu inotify backport,
and integrates the existing native Pro ABI rather than applying the reference
project's generic Root-hook script. In particular, Pro read takes three args,
and SUSFS faccessat/stat take struct filename pointers, not user-string pointers.
All seven hook call sites and retained core stat/uname changes are checked.
The Pro source pin, hardware sources, original firmware and BPF ABI fix stay
unchanged. Native type-key checks run; native context-converter repair reports
not_applicable when this old SELinux tree has no SUSFS converter. That is not
reported as a converter repair being applied.

This source/preparation validation does not establish a successful kernel
compile, SUSFS runtime behavior or boot acceptance. Keep the working manual
kernel and rollback image until the new candidate passes those separate gates.

The first SUSFS cloud run 47720723145 failed at two real compile boundaries:
the upstream fdinfo orig_flow label preceded nabu's mask declaration, and the
native Pro policy recorder assumed array-backed AVTAB buckets. The fdinfo
adapter now inserts a null statement after that label. Pro receives a native
compatibility-only child commit, ccca6f1e2a58cd1a92f520b1ffcad8de4b21ff21, on
codex/nabu-susfs-35345-20261207. It detects flex_array storage from avtab.h and
uses flex_array_get_ptr for that layout. It changes no policy rules, record
selection or enforcement. Version 35345 and UAPI 6 remain fixed.

The source checkout helper retains codex/build-35233 as its default but accepts
an explicitly supplied codex branch for this isolated native fix. The next
nabu run first demonstrates the old recorder failure with the new legacy
fixture, then requires the fixed recorder fixture to pass with both layouts.
It also compiles fdinfo.o and susfs.o before the full kernel. No native Pro
SELinux code is overlaid by the builder.

## SUSFS cloud build and device acceptance, 2026-12-07

The later pro-susfs candidate passed the separate build and device gates above:

- Builder: 497a6fc5ee067659de2c6d1fb34aa21f0e646dd4.
- Native Pro: ccca6f1e2a58cd1a92f520b1ffcad8de4b21ff21, the compatibility-only
  child of 078c767ae8ac73818e982c3806a74a3f12100011 described above.
- Cloud run: https://github.com/vring99/bakasu-gki-builder/actions/runs/47722829932.
- Job 146314199637 succeeded; artifact 16018444552 is nabu-4.14.180-pro-susfs.
- CI archive SHA-256: d3a742b2aa05864489f7cbb0ecc756f2c52c77392a018f9e34e3da41ee0911a8.
- Raw ARM64 Image SHA-256: 559723f9b6a0f3d972af21fb15a030cce44a3034593d50d3b4ab8b9f0e10e7a5.
- AK3: 35345-nabu-4.14.180-SUSFS-AnyKernel3.zip, 22467733 bytes.
- AK3 SHA-256: 50d7de83d64b6023519465c21200390cb509c0b5f1c2f6f3c2ca263d157d3d65.

All archive entries passed CRC checks, payload hashes matched, and the eight
original touch firmware blobs matched byte-for-byte. The native legacy AVTAB
fixture demonstrated the old recorder failure and passed with the repaired
recorder on both storage layouts. Kernel and C fixture compilation took place
on GitHub, not locally. The context converter remained honestly not_applicable.

The user authorized one current-slot flash and one reboot after verification.
The upstream AK3 core with the reviewed nabu overlay actually installed the
candidate to boot_a. The clean ramdisk and boot-header parameters were retained.
Full boot_a readback matched both before and after reboot:
6efedbdfaeb2e30204e3ddf99532c919ce62def598854398578bfc2d3255617a.
boot_b, vendor_boot_a, dtbo_a, vbmeta_a and vbmeta_system_a retained their hashes.
The previous working manual boot and factory rollback backup remain available.

At 08:50-08:53 Asia/Shanghai, boot ID changed from
94f0d003-e2f1-4393-95fa-20ae40e01654 to
3e5f4f58-fbcf-45fe-8eb4-824b23cdd1c2. R-debug reconnected automatically,
boot_completed was 1 and boot animation was stopped. Root returned UID 0 in
u:r:muxin_system:s0 while SELinux remained Enforcing. The manager reported
Built-in / working, manager 4.3.0 (35345/6), and driver
v4.3.0-ccca6f1e (35345/6). Both ksud and the manager SUSFS page recognized
v2.4.0 / NON-GKI and all nine configured feature interfaces. The kernel log
reported successful SUSFS initialization. No SUSFS switches were changed.

Running CONFIG_KSU_SUSFS=y and the manual-hook option was unset. Seccomp and
Seccomp filter stayed enabled: SystemUI, Settings and system_server were mode
2; manager and Root-allowed R-debug were mode 0 under the existing native Pro
legacy behavior. No forced Seccomp filter was introduced.

BPF programs loaded, wlan0 existed, WLAN driver status was ok, Wi-Fi was enabled
and scan output contained 13 rows. Touch firmware reported version 25 and a
32 by 50 matrix. The audio card registered and 125 /dev/snd nodes existed.
These are limited probes, not physical touch, stylus, camera, audible playback,
Internet access, detector-app outcomes, individual hiding-rule validation or
long-duration stability acceptance. Process isolation remains unsupported.

The postboot R-debug round ended after six commands with none outstanding or
queued. The single flash/reboot authorization is consumed; do not replay the
initially disconnected reboot RPC or perform another flash/reboot without new
authorization. At that acceptance checkpoint it had not been uploaded to OSS. External receipts
and screenshots are retained beside the tested AK3 under
C:/Users/vring/Documents/Codex/bakasu-test-builds/nabu-4.14.180/35345/susfs-47722829932/.
The ZIP's packaging-time kernel_device_tested=false is historical metadata;
the tested ZIP is not rebuilt to update it. runtime-acceptance.json records
the later device evidence separately.

On the user's subsequent publication request, the unchanged tested AK3 was
uploaded to Beijing OSS bucket root-r, endpoint https://oss-cn-beijing.aliyuncs.com,
under pan/\u641e\u673a\u8d44\u6e90/\u5c0f\u7c73/PAD/PAD5/ (Unicode path components
are written here as escapes). The full 22467733-byte object was read back and
its SHA-256 matched the AK3 hash above. The existing .openlist marker was
unchanged; no remote objects or local packages were deleted. The external
oss-pad5-publication.json receipt records the exact Unicode object key and
before/after inventory. OSS publication does not broaden device acceptance.

The user then requested the BakaSU Pro name in the filename. The current local
and OSS distribution name is
35345-nabu-4.14.180-bakasupro-SUSFS-AnyKernel3.zip in the same PAD5 directory.
Only the name changed: the archive was not repacked and the full-object SHA-256
remains 50d7de83d64b6023519465c21200390cb509c0b5f1c2f6f3c2ca263d157d3d65.
Both remote names were fully read back before removing the old name, and the
existing .openlist marker was unchanged. oss-pad5-branded-publication.json
records this rename; earlier installation/publication filenames remain
historical evidence, not alternate current downloads.

## Installer property-check revision, 2026-12-07

The user reported an installation abort at Unlocked bootloader required and
explicitly requested no device-name, Android-version or Bootloader-property
gating. The overlay now sets do.devicecheck=0, leaves supported.versions empty,
and does not query ro.boot.vbmeta.device_state or ro.boot.flash.locked. The
upstream AK3 installer/core remain unchanged. Active-slot/boot-partition checks,
payload SHA-256 checks, header/ramdisk handling and complete write readback stay
in place. Entry tests reproduced the old property abort before the change;
all 19 focused packaging/installer tests passed after it.

The same cloud-built kernel was repackaged, not recompiled. Only anykernel.sh,
package-info.json and payload.sha256 changed; all 15 other archive members,
including the ARM64 Image, are byte-identical to the accepted earlier AK3.
The current 22467718-byte package SHA-256 is
bb13a9d32acd02548787b1757d0a7a567d97e429fbe17b71323d02bcc9954206.
It replaced the exact same branded filename in the PAD5 OSS directory after
verification of the old object. Full-object readback matched the new hash and
the sibling .openlist marker was unchanged. New receipts are in the release's
installer-update-20261207/ directory. The earlier runtime receipt belongs to
the previous installer revision and the identical kernel payload; this revised
installer has not been flashed on a device or followed by another reboot.
