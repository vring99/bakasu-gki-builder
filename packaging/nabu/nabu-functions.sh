# Device-specific checks layered on the unmodified AnyKernel3 core.

nabu_prepare_ramdisk() {
  local state;
  [ "$(od -An -tu4 -j40 -N4 "$BOOTIMG" | tr -d '[:space:]')" = 3 ] ||
    abort "Only the tested Android 13 boot header v3 layout is supported";
  [ -s "$SPLITIMG/ramdisk.cpio" ] || abort "Boot ramdisk missing";
  [ ! -e "$SPLITIMG/kernel_dtb" ] || abort "Unexpected appended DTB in boot";
  state=0;
  magiskboot cpio "$SPLITIMG/ramdisk.cpio" test || state=$?;
  case "$state" in
    0) ;;
    1)
      ui_print "Restoring the original Magisk ramdisk before using built-in Pro.";
      magiskboot cpio "$SPLITIMG/ramdisk.cpio" 'exists .backup/.magisk' ||
        abort "Magisk ramdisk has no usable backup";
      magiskboot cpio "$SPLITIMG/ramdisk.cpio" restore || abort "Ramdisk restore failed";
      ;;
    *) abort "Unsupported patched ramdisk";;
  esac;
  magiskboot cpio "$SPLITIMG/ramdisk.cpio" test || abort "Ramdisk is not clean";
}

nabu_install_wlan() {
  local directory target expected actual staged;
  directory=$1;
  target=$directory/nabu-35345-builtin-wlan.sh;
  [ ! -L "$directory" ] && [ ! -L "$target" ] || abort "Unexpected WLAN helper symlink";
  mkdir -p "$directory" || abort "Cannot create service.d";
  expected=$(sha256sum "$AKHOME/patch/nabu-35345-builtin-wlan.sh" | cut -d ' ' -f1);
  if [ -e "$target" ]; then
    actual=$(sha256sum "$target" | cut -d ' ' -f1);
    [ "$actual" = "$expected" ] || abort "Existing WLAN helper differs; refusing to overwrite it";
    [ -x "$target" ] || abort "Existing WLAN helper is not executable";
    return 0;
  fi;
  staged=$(mktemp "$directory/.nabu-wlan.XXXXXX") || abort "service.d is not writable";
  if ! cp "$AKHOME/patch/nabu-35345-builtin-wlan.sh" "$staged" ||
      ! chown 0:0 "$staged" || ! chmod 0755 "$staged"; then
    rm -f "$staged";
    abort "Cannot stage WLAN startup helper";
  fi;
  chcon u:object_r:adb_data_file:s0 "$staged" 2>/dev/null || true;
  mv "$staged" "$target" || abort "Cannot install WLAN startup helper";
  [ "$(sha256sum "$target" | cut -d ' ' -f1)" = "$expected" ] || abort "WLAN helper readback failed";
}

nabu_verify_boot() {
  local bytes expected actual;
  bytes=$(wc -c < "$AKHOME/boot-new.img");
  [ "$bytes" -gt 0 ] || abort "Repacked boot image is empty";
  expected=$(sha256sum "$AKHOME/boot-new.img" | cut -d ' ' -f1);
  actual=$(head -c "$bytes" "$BLOCK" | sha256sum | cut -d ' ' -f1);
  [ "$actual" = "$expected" ] || abort "Boot partition readback failed; do not reboot";
}
