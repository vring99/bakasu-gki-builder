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
