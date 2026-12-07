#!/usr/bin/env bash
set -euo pipefail

: "${KERNEL_ROOT:?}"
: "${TOOLCHAIN_ROOT:?}"
: "${ANYKERNEL_ROOT:?}"
: "${DIST_ROOT:?}"
: "${KERNEL_COMMIT:?}"
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$TOOLCHAIN_ROOT/bin:$PATH"
clang --version
cd "$KERNEL_ROOT"
test -L drivers/kernelsu
grep -Fx 'KSU_VERSION := 35345' KernelSU/kernel/Kbuild
grep -Fx '4.3.0' KernelSU/kernel/VERSION
python3 "$repo_root/scripts/k40.py" panel "$KERNEL_ROOT"
args=(ARCH=arm64 SUBARCH=arm64 O=out CC=clang CLANG_TRIPLE=aarch64-linux-gnu-
      LOCALVERSION="-g${KERNEL_COMMIT:0:12}"
      CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi-
      CROSS_COMPILE_COMPAT=arm-linux-gnueabi-)
make "${args[@]}" alioth_defconfig
KCONFIG_CONFIG=out/.config bash scripts/kconfig/merge_config.sh -m out/.config "$repo_root/config/redmi-k40-miui.config"
make "${args[@]}" olddefconfig
python3 "$repo_root/scripts/k40.py" check-config out/.config
release="$(make "${args[@]}" -s kernelrelease)"
test "$release" = "4.19.325-perf-g${KERNEL_COMMIT:0:12}"
printf 'K40_KERNEL_RELEASE=%s\n' "$release"
make "${args[@]}" -j"$(nproc)" fs/notify/fdinfo.o fs/susfs.o fs/exec.o fs/open.o fs/stat.o fs/read_write.o \
    kernel/sys.o kernel/reboot.o drivers/input/input.o
make "${args[@]}" -j"$(nproc)" Image
test -s out/vmlinux
grep -Eq ' [tT] ksu_handle_sys_reboot$' out/System.map
grep -Eq ' [tT] susfs_init$' out/System.map
python3 -c 'from pathlib import Path; p=Path("out/arch/arm64/boot/Image").read_bytes(); assert b"ccca6f1e" in p and b"4.3.0" in p, "Wrong Pro binary identity"'
python3 "$repo_root/scripts/k40.py" package --kernel "$KERNEL_ROOT" --ak3 "$ANYKERNEL_ROOT" --dist "$DIST_ROOT"
cp out/.config "$DIST_ROOT/resolved.config"
{
  printf 'Device source target: Redmi K40 alioth; official MIUI/HyperOS configuration\nKernel: '
  git rev-parse HEAD
  printf 'Kernel release: %s\n' "$release"
  printf 'BakaSU Pro 4.3.0 / 35345: '
  git -C KernelSU rev-parse HEAD
  printf 'SUSFS: v2.4.0\nAnyKernel3: '
  git -C "$ANYKERNEL_ROOT" rev-parse HEAD
  printf 'Toolchain: '
  git -C "$TOOLCHAIN_ROOT" rev-parse HEAD
  printf 'Device boot/flash acceptance: not performed\n'
  clang --version
} > "$DIST_ROOT/build-info.txt"
git -C KernelSU diff --exit-code HEAD -- kernel
