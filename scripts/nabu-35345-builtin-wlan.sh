#!/system/bin/sh

[ "$(getprop ro.product.device)" = nabu ] || exit 0
[ "$(uname -r)" = 4.14.180-perf-g71b6effd2-dirty ] || exit 0
[ -w /sys/kernel/boot_wlan/boot_wlan ] || exit 0

# The static driver waits for Android's firmware services, unlike a vendor DLKM.
attempt=0
while [ "$(getprop init.svc.cnss-daemon)" != running ]; do
    [ "$attempt" -lt 40 ] || exit 1
    sleep 1
    attempt=$((attempt + 1))
done
[ -e /dev/wlan ] || printf 1 > /sys/kernel/boot_wlan/boot_wlan
