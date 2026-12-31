#!/usr/bin/env bash
set -euo pipefail

phase=$1
root=$2
common="$root/common"
input=$3

report_config() {
    grep -E '^(CONFIG_(BPF_LSM|SECURITY_SELINUX|LSM|KSU|KSU_SUSFS|KSU_TRACEPOINT_HOOK|KSU_MANUAL_HOOK|KALLSYMS_ALL)=|# CONFIG_(BPF_LSM|KSU_SUSFS) is not set)' "$1" || :
}

case "$phase" in
source)
    echo "BakaSU builtin patched GKI source: $(git -C "$common" rev-parse HEAD)"
    git -C "$root/KernelSU" diff --exit-code HEAD -- kernel/Kbuild \
        kernel/feature/proc_app_access.c kernel/feature/proc_app_query.c \
        kernel/hook/lsm_hook_magic.c kernel/hook/arm64/patch_memory.c
    echo "BakaSU builtin requested config (not effective):"
    report_config "$input"
    echo "BakaSU builtin SELinux registrations after SUSFS patching:"
    grep -nEA1 'LSM_HOOK_INIT[[:space:]]*\([[:space:]]*(sb_statfs|inode_getattr)[[:space:]]*,' \
        "$common/security/selinux/hooks.c" || :
    echo "BakaSU builtin SUSFS references in SELinux hooks:"
    grep -niE 'susfs' "$common/security/selinux/hooks.c" || :
    ;;
image)
    version=$4
    pro_version=${5:-35335}
    test -s "$input"
    conf=
    tmp=$(mktemp)
    trap 'rm -f -- "$tmp"' EXIT
    if [[ ! -e "$common/arch/arm64/configs/stock_defconfig" ]] &&
        bash "$common/scripts/extract-ikconfig" "$input" >"$tmp" 2>/dev/null; then
        conf=$tmp
        evidence=embedded-ikconfig
    else
        image_dir=$(dirname "$input")
        for candidate in "$common/out/.config" "$image_dir/.config" "$(dirname "$image_dir")/common/.config"; do
            if [[ -s "$candidate" ]]; then
                conf=$candidate
                evidence=build-output
                break
            fi
        done
    fi
    if [[ -n "$conf" ]]; then
        echo "BakaSU builtin effective config source: $evidence"
        report_config "$conf"
        grep -qx 'CONFIG_KSU=y' "$conf"
        if [[ "$pro_version" == 35335 && ( "$version" == 6.12 || "$version" == 6.18 ) ]]; then
            if ! grep -qx 'CONFIG_BPF_LSM=y' "$conf"; then
                echo "::error::BakaSU 35335 requires the BPF LSM backend on $version"
                exit 1
            fi
        fi
    else
        echo "::warning::No unmodified effective .config available; builtin config not attested"
    fi
    echo "BakaSU builtin runtime LSM order and active slots are not established by CI"
    if [[ "$pro_version" == 35375 && "$version" == 6.18 ]]; then
        python3 "$(dirname "$0")/attest_gki_generation.py" "$root"
    fi
    ;;
*)
    exit 2
    ;;
esac
