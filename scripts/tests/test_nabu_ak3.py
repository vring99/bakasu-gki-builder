import hashlib
import importlib.util
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("package_nabu_ak3", ROOT / "scripts/package_nabu_ak3.py")
PACKAGE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACKAGE)
BASH = shutil.which("bash")
if Path("C:/Program Files/Git/bin/bash.exe").is_file():
    BASH = "C:/Program Files/Git/bin/bash.exe"


def digest(data):
    return hashlib.sha256(data).hexdigest()


class NabuAk3PackageTests(unittest.TestCase):
    def test_candidate_rejects_unfinished_or_wrong_source_build(self):
        for receipt in ({}, {"version": 35345, "conclusion": "in_progress"},
                        {"version": 35345, "conclusion": "success", "pro_commit": "new-source"}):
            with self.assertRaisesRegex(ValueError, "successful fixed-source"):
                PACKAGE.validate_candidate(receipt)

    def test_candidate_requires_exact_identity_hashes(self):
        receipt = {"version": 35345, "pro_commit": PACKAGE.SUSFS_PRO_REV, "flavor": "pro-susfs",
                   "conclusion": "success", "susfs_reference": PACKAGE.SUSFS_REV,
                   "run": 1, "zip_sha256": "0" * 64, "raw_arm64_sha256": "1" * 64,
                   "builder_sha": "2" * 40}
        PACKAGE.validate_candidate(receipt)
        receipt["zip_sha256"] = "bad"
        with self.assertRaisesRegex(ValueError, "identity"):
            PACKAGE.validate_candidate(receipt)

    def test_unknown_artifact_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "kernel.zip"
            source.write_bytes(b"not the accepted artifact")
            with self.assertRaisesRegex(ValueError, "accepted nabu"):
                PACKAGE.extract_image(source)

    def test_container_removed_without_shipping_stock_boot_or_dtb(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, target = root / "kernel.zip", root / "ak3.zip"
            image = bytearray(128)
            image[0x38:0x3c] = b"ARM\x64"
            image = bytes(image)
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("Image-dtb", b"UNCOMPRESSED_IMG" + struct.pack("<I", len(image)) + image + b"DTBS")
                archive.writestr("build-info.txt", b"nabu 35345\n")
            with patch.object(PACKAGE, "ARTIFACT_SHA256", digest(source.read_bytes())), \
                    patch.object(PACKAGE, "IMAGE_SHA256", digest(image)), \
                    patch.object(PACKAGE, "upstream_files", return_value={"LICENSE": b"upstream license"}):
                receipt = PACKAGE.make_package(source, root, target)
                with zipfile.ZipFile(target) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertEqual(archive.read("Image"), image)
                    self.assertIn(b'"installer_property_gates"', archive.read("package-info.json"))
                    self.assertFalse({"Image-dtb", "dtb", "dtbo", "boot.img", "ramdisk.cpio"} & set(archive.namelist()))
                    for line in archive.read("payload.sha256").decode().splitlines():
                        expected, name = line.split("  ", 1)
                        self.assertEqual(digest(archive.read(name)), expected)
                    self.assertEqual((archive.getinfo("anykernel.sh").external_attr >> 16) & 0o777, 0o755)
                self.assertFalse(receipt["flashed"])
                with self.assertRaisesRegex(ValueError, "overwrite"):
                    PACKAGE.make_package(source, root, target)

    def test_installer_scope(self):
        source = (ROOT / "packaging/nabu/anykernel.sh").read_text()
        for setting in ("do.devicecheck=0", "supported.versions=\n", "SLOT_SELECT=active;",
                        "NO_MAGISK_CHECK=1;", "NO_VBMETA_PARTITION_PATCH=1;", "PATCH_VBMETA_FLAG=0;"):
            self.assertIn(setting, source)
        for property_name in ("ro.boot.vbmeta.device_state", "ro.boot.flash.locked"):
            self.assertNotIn(property_name, source)
        self.assertNotIn("flash_generic", source)
        self.assertLess(source.index("nabu_prepare_ramdisk;"), source.index("flash_boot;"))
        self.assertLess(source.index("nabu_install_wlan /data/adb/service.d;"), source.index("flash_boot;"))
        self.assertGreater(source.index("nabu_verify_boot;"), source.index("flash_boot;"))


@unittest.skipUnless(BASH, "Bash is required for installer branch tests")
class NabuAk3InstallerTests(unittest.TestCase):
    def invoke_entry(self, *, devicecheck=True, checksum_ok=True):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tools").mkdir()
            (root / "patch").mkdir()
            shutil.copyfile(ROOT / "packaging/nabu/anykernel.sh", root / "anykernel.sh")
            shutil.copyfile(ROOT / "packaging/nabu/nabu-functions.sh", root / "patch/nabu-functions.sh")
            core = '''
SLOT=_a
BLOCK=/dev/block/by-name/boot_a
abort() { echo "ABORT: $*" >&2; exit 19; }
ui_print() { :; }
getprop() {
  case "$1" in
    ro.boot.vbmeta.device_state) echo locked;;
    ro.boot.flash.locked) echo 1;;
    *) echo unknown;;
  esac
}
'''
            if devicecheck:
                core += '''
if grep -qx 'do.devicecheck=1' anykernel.sh; then
  abort "Mocked property has no matching device name"
fi
'''
            core += '''
sha256sum() {
  echo PACKAGE_CHECKSUM_STAGE
'''
            core += "  exit 0\n}\n" if checksum_ok else "  return 1\n}\n"
            (root / "tools/ak3-core.sh").write_text(core, encoding="utf8", newline="\n")
            return subprocess.run([BASH, "anykernel.sh"], cwd=root, capture_output=True, text=True)

    def test_entry_does_not_gate_on_device_name(self):
        result = self.invoke_entry()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PACKAGE_CHECKSUM_STAGE", result.stdout)

    def test_entry_does_not_gate_on_bootloader_properties(self):
        result = self.invoke_entry(devicecheck=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PACKAGE_CHECKSUM_STAGE", result.stdout)

    def test_entry_still_rejects_checksum_failure(self):
        result = self.invoke_entry(checksum_ok=False)
        self.assertEqual(result.returncode, 19)
        self.assertIn("Package checksum failed", result.stderr)

    def invoke(self, scenario, *, header=3, ramdisk=b"clean", appended_dtb=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "split_img").mkdir()
            (root / "patch").mkdir()
            boot = bytearray(64)
            struct.pack_into("<I", boot, 40, header)
            (root / "boot.img").write_bytes(boot)
            (root / "split_img/ramdisk.cpio").write_bytes(ramdisk)
            if appended_dtb:
                (root / "split_img/kernel_dtb").write_bytes(b"unexpected")
            shutil.copyfile(ROOT / "packaging/nabu/nabu-functions.sh", root / "functions.sh")
            shutil.copyfile(ROOT / "scripts/nabu-35345-builtin-wlan.sh", root / "patch/nabu-35345-builtin-wlan.sh")
            script = """
set -eu
AKHOME=$PWD
BOOTIMG=$PWD/boot.img
SPLITIMG=$PWD/split_img
. ./functions.sh
abort() { echo "ABORT: $*" >&2; exit 19; }
ui_print() { :; }
chown() { :; }
chcon() { :; }
magiskboot() {
  case "$3" in
    test)
      case "$(cat "$2")" in clean) return 0;; magisk) return 1;; *) return 2;; esac;;
    'exists .backup/.magisk') return 0;;
    restore) printf clean > "$2";;
    *) return 2;;
  esac
}
""" + scenario
            return subprocess.run([BASH, "-c", script], cwd=root, capture_output=True, text=True)

    def test_clean_ramdisk_is_unchanged(self):
        result = self.invoke('before=$(sha256sum "$SPLITIMG/ramdisk.cpio"); nabu_prepare_ramdisk; '
                             '[ "$before" = "$(sha256sum "$SPLITIMG/ramdisk.cpio")" ]')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_magisk_backup_is_restored(self):
        result = self.invoke('nabu_prepare_ramdisk; [ "$(cat "$SPLITIMG/ramdisk.cpio")" = clean ]', ramdisk=b"magisk")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_other_header_is_rejected(self):
        result = self.invoke("nabu_prepare_ramdisk", header=4)
        self.assertEqual(result.returncode, 19)

    def test_unknown_ramdisk_is_rejected(self):
        result = self.invoke("nabu_prepare_ramdisk", ramdisk=b"other-root")
        self.assertEqual(result.returncode, 19)

    def test_unexpected_dtb_is_rejected(self):
        result = self.invoke("nabu_prepare_ramdisk", appended_dtb=True)
        self.assertEqual(result.returncode, 19)

    def test_missing_magisk_backup_is_rejected(self):
        result = self.invoke('magiskboot() { return 1; }; nabu_prepare_ramdisk', ramdisk=b"magisk")
        self.assertEqual(result.returncode, 19)

    def test_wlan_helper_installs_and_reuses_identical_file(self):
        result = self.invoke('nabu_install_wlan "$PWD/service.d"; nabu_install_wlan "$PWD/service.d"; '
                             'cmp patch/nabu-35345-builtin-wlan.sh service.d/nabu-35345-builtin-wlan.sh')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wlan_helper_does_not_overwrite_other_content(self):
        result = self.invoke('mkdir service.d; printf custom > service.d/nabu-35345-builtin-wlan.sh; '
                             'nabu_install_wlan "$PWD/service.d"')
        self.assertEqual(result.returncode, 19)

    def test_readback_accepts_identical_image_with_partition_padding(self):
        result = self.invoke('printf kernel > boot-new.img; printf kernel-padding > boot_a; '
                             'BLOCK=$PWD/boot_a; nabu_verify_boot')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_readback_rejects_corruption(self):
        result = self.invoke('printf kernel > boot-new.img; printf broken > boot_a; '
                             'BLOCK=$PWD/boot_a; nabu_verify_boot')
        self.assertEqual(result.returncode, 19)

    def test_readback_rejects_short_reads(self):
        result = self.invoke('printf kernel > boot-new.img; printf kern > boot_a; '
                             'BLOCK=$PWD/boot_a; nabu_verify_boot')
        self.assertEqual(result.returncode, 19)


if __name__ == "__main__":
    unittest.main()
