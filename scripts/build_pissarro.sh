#!/usr/bin/env bash
set -euo pipefail
root=$PWD
out=$root/out
kernel=206a568fc4c1d48b227808744b76e0b512186123
clang=252aba16f513a857bc923172f67b0e55e23de35f
gcc=606f80986096476912e04e5c2913685a8f2c3b65
aosp=https://android.googlesource.com/platform/prebuilts
mkdir -p logs
fetch() {
    local path=$1 url=$2 rev=$3
    shift 3
    git init -q "$path"
    git -C "$path" remote add origin "$url"
    for delay in 0 5 20; do
        sleep "$delay"
        if git -C "$path" -c http.version=HTTP/1.1 fetch --no-tags --depth=1 "$@" origin "$rev"; then
            break
        fi
    done
    if [[ $path == llvm ]]; then
        git -C llvm sparse-checkout set --cone clang-r383902
    fi
    git -C "$path" -c http.version=HTTP/1.1 checkout -q --detach "$rev"
    test "$(git -C "$path" rev-parse HEAD)" = "$rev"
    echo "$path $rev" | tee -a logs/sources.txt
}

if [[ $1 == fetch ]]; then
    git rev-parse HEAD >logs/sources.txt
    fetch kernel https://github.com/MiCode/Xiaomi_Kernel_OpenSource.git "$kernel"
    fetch llvm "$aosp/clang/host/linux-x86" "$clang" --filter=blob:none
    fetch gcc "$aosp/gcc/linux-x86/aarch64/aarch64-linux-android-4.9" "$gcc"
    exit 0
fi

export PATH="$root/llvm/clang-r383902/bin:$root/gcc/bin:$PATH"
export LD_LIBRARY_PATH="$root/llvm/clang-r383902/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export ARCH=arm64
args=(-C kernel O="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-androidkernel-
      CLANG_TRIPLE=aarch64-linux-gnu- CC=clang LD=ld.lld NM=llvm-nm OBJCOPY=llvm-objcopy)
case "$1" in
configure)
    clang --version | tee logs/compiler.txt
    grep -q r383902 logs/compiler.txt
    make "${args[@]}" pissarro_user_defconfig 2>&1 | tee logs/defconfig.log
    bash kernel/scripts/kconfig/merge_config.sh -m -O "$out" "$out/.config" \
        kernel/arch/arm64/configs/k16_cn.config
    make "${args[@]}" olddefconfig 2>&1 | tee logs/olddefconfig.log
    cp "$out/.config" logs/kernel.config
    for symbol in ARM64 MACH_MT6877 LTO_CLANG CFI_CLANG PISSARRO_CHARGER; do
        grep -x "CONFIG_$symbol=y" logs/kernel.config
    done
    grep -x 'CONFIG_MTK_VOW_MAX_PDK_NUMBER=1' logs/kernel.config
    ! grep -E '^CONFIG_MTK_VOW_(AMAZON|GVA)_SUPPORT=y$' logs/kernel.config || exit 1
    ;;
build)
    make "${args[@]}" -j"$(nproc)" Image.gz-dtb 2>&1 | tee logs/build.log
    ;;
verify)
    boot=$out/arch/arm64/boot
    dtb=$boot/dts/mediatek/mt6877.dtb
    test -s "$dtb"
    test -s "$boot/Image"
    cmp <(gzip -dc "$boot/Image.gz") "$boot/Image"
    cmp <(cat "$boot/Image.gz" "$dtb") "$boot/Image.gz-dtb"
    test "$(od -An -tx1 -j56 -N4 "$boot/Image" | tr -d ' ')" = 41524d64
    test "$(od -An -tx1 -N4 "$dtb" | tr -d ' ')" = d00dfeed
    grep -E '^4\.14\.186([+-]|$)' "$out/include/config/kernel.release"
    grep -aFq "Linux version $(cat "$out/include/config/kernel.release") " "$boot/Image"
    cmp "$out/.config" logs/kernel.config
    mkdir -p release
    cp "$boot"/{Image,Image.gz,Image.gz-dtb} "$dtb" "$out/include/config/kernel.release" \
        logs/{kernel.config,sources.txt,compiler.txt} release/
    cd release
    sha256sum * >SHA256SUMS
    sha256sum -c SHA256SUMS
    ;;
*) exit 2 ;;
esac
