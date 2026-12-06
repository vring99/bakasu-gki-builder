### Xiaomi Pad 5 nabu - BakaSU Pro 35345

properties() { '
kernel.string=BakaSU Pro 35345 - Xiaomi Pad 5 nabu 4.14.180
do.devicecheck=1
do.modules=0
do.systemless=0
do.cleanup=1
do.cleanuponabort=0
device.name1=nabu
supported.versions=13
supported.patchlevels=
supported.vendorpatchlevels=
'; }

BLOCK=boot;
IS_SLOT_DEVICE=1;
SLOT_SELECT=active;
RAMDISK_COMPRESSION=auto;
PATCH_VBMETA_FLAG=0;
NO_VBMETA_PARTITION_PATCH=1;
NO_MAGISK_CHECK=1;
CUSTOMDD='bs=1048576';

. tools/ak3-core.sh;
. patch/nabu-functions.sh;

case "$SLOT" in _a|_b) ;; *) abort "Invalid active slot";; esac;
case "$BLOCK" in */boot_a|*/boot_b) ;; *) abort "Not a boot partition";; esac;
[ "$(getprop ro.boot.vbmeta.device_state)" = unlocked ] ||
  [ "$(getprop ro.boot.flash.locked)" = 0 ] || abort "Unlocked bootloader required";
sha256sum -c payload.sha256 || abort "Package checksum failed";
[ -d /data/system ] && [ -d /data/adb ] && [ ! -L /data/adb ] ||
  abort "Decrypted writable /data is required for the WLAN startup helper";

ui_print "Using the active boot slot; vendor_boot, dtbo and vbmeta stay untouched.";
split_boot;
nabu_prepare_ramdisk;
nabu_install_wlan /data/adb/service.d;
flash_boot;
nabu_verify_boot;
ui_print "BakaSU Pro 35345 installed; boot readback verified.";
