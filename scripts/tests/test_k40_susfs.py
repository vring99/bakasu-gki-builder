"""Source-shape and packaging checks; kernel/C compilation is cloud-only."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import yaml


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import k40
import prepare_k40_susfs as adapter

SOURCE = os.environ.get("K40_TEST_SOURCE")


class K40ContractTests(unittest.TestCase):
    def test_release_string_uses_the_official_style_and_real_source_identity(self):
        self.assertEqual(k40.KERNEL_RELEASE, "4.19.325-perf-g" + adapter.KERNEL_REV[:12])
        for release in ("4.19.325-perf+", "4.19.325-bakasupro",
                        "4.19.325-perf-g123456789abc", k40.KERNEL_RELEASE + "-dirty"):
            with self.subTest(release=release), self.assertRaises(ValueError):
                k40.check_release(release)
        k40.check_release(k40.KERNEL_RELEASE + "\n")

    def test_workflow_is_one_device_and_pins_current_pro(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/kernel-redmi-k40.yml").read_text())
        self.assertEqual(list(workflow["jobs"]), ["build-k40"])
        job = workflow["jobs"]["build-k40"]
        self.assertEqual(job["env"]["KERNEL_COMMIT"], adapter.KERNEL_REV)
        self.assertEqual(job["env"]["BAKASU_COMMIT"], k40.PRO_REV)
        self.assertEqual(job["env"]["BAKASU_VERSION"], "35345")
        self.assertFalse(workflow["concurrency"]["cancel-in-progress"])
        runs = "\n".join(step.get("run", "") for step in job["steps"])
        self.assertIn("prepare_k40_susfs.py --check", runs)
        self.assertIn("--file fs/susfs.c --check", runs)
        self.assertNotIn("rev-list --count", runs)

    def test_config_requires_native_susfs_and_vendor_drivers(self):
        valid = (ROOT / "config/redmi-k40-miui.config").read_text()
        k40.check_config(valid)
        for original, replacement in (("CONFIG_KSU=y", "CONFIG_KSU=m"),
                                      ("CONFIG_XIAOMI_MIUI=y", "# CONFIG_XIAOMI_MIUI is not set"),
                                      ("CONFIG_KSU_SUSFS=y", "# CONFIG_KSU_SUSFS is not set"),
                                      ("# CONFIG_KSU_MANUAL_HOOK is not set", "CONFIG_KSU_MANUAL_HOOK=y")):
            with self.subTest(original=original), self.assertRaises(ValueError):
                k40.check_config(valid.replace(original, replacement))

    def test_unknown_or_nested_legacy_blocks_are_rejected(self):
        for source in ("#ifdef CONFIG_KSU\nnot_a_root_hook();\n#endif\n",
                       "#ifdef CONFIG_KSU\n#if X\nksu_handle_x();\n#endif\n#endif\n"):
            with self.assertRaises(ValueError):
                adapter.strip_legacy_hooks("fs/exec.c", source)

    def test_preexisting_or_unknown_native_hooks_are_rejected(self):
        with self.assertRaises(ValueError):
            adapter.native_hooks("fs/stat.c", "ksu_handle_stat();")
        with self.assertRaises(ValueError):
            adapter.native_hooks("other.c", "clean")

    def test_installer_keeps_checksum_and_complete_write_readback(self):
        source = (ROOT / "packaging/k40/anykernel.sh").read_text()
        for required in ("do.devicecheck=0", "SLOT_SELECT=active;", "PATCH_VBMETA_FLAG=0;",
                         "NO_VBMETA_PARTITION_PATCH=1;", 'head -c "$bytes" "$BLOCK"'):
            self.assertIn(required, source)
        self.assertLess(source.index("sha256sum -c payload.sha256"), source.index("flash_boot;"))
        self.assertGreater(source.index("Boot partition readback failed"), source.index("flash_boot;"))

    def test_miui_panel_adjustment_is_bounded_and_repeatable(self):
        source = ("qcom,mdss-pan-physical-width-dimension = <70>;\n"
                  "qcom,mdss-pan-physical-height-dimension = <155>;\n"
                  "// mi,mdss-dsi-pan-enable-smart-fps;\n"
                  "// mi,mdss-dsi-smart-fps-max_framerate = <120>;\n")
        result = k40.miui_panel(source)
        self.assertIn("<695>", result)
        self.assertIn("<1546>", result)
        self.assertEqual(k40.miui_panel(result), result)
        with self.assertRaises(ValueError):
            k40.miui_panel(source.replace("<70>", "<71>"))


@unittest.skipUnless(SOURCE, "Pinned source snapshot not supplied")
class K40RealSourceTests(unittest.TestCase):
    def source(self, filename):
        revision = subprocess.check_output(["git", "-C", SOURCE, "rev-parse", "HEAD"], text=True).strip()
        self.assertEqual(revision, adapter.KERNEL_REV)
        return subprocess.check_output(["git", "-C", SOURCE, "show", "HEAD:" + filename]).decode()

    def test_all_seven_native_hook_shapes_match_the_real_pinned_source(self):
        for name, call in adapter.HOOKS.items():
            with self.subTest(file=name):
                clean = adapter.strip_legacy_hooks(name, self.source(name))
                result = adapter.native_hooks(name, clean)
                self.assertEqual(result.count(call), 1)
                self.assertNotIn("CONFIG_KSU_MANUAL_HOOK", result)
                self.assertNotIn("(int *)AT_FDCWD", result)

    def test_read_uses_the_three_argument_syscall_abi(self):
        clean = adapter.strip_legacy_hooks("fs/read_write.c", self.source("fs/read_write.c"))
        result = adapter.native_hooks("fs/read_write.c", clean)
        self.assertIn("ksu_handle_sys_read(fd, &buf, &count);", result)
        self.assertNotIn("ksu_vfs_read_hook", result)
        self.assertLess(result.index("SYSCALL_DEFINE3(read,"), result.index("ksu_handle_sys_read(fd,"))

    def test_filename_abi_declarations_precede_the_native_callers(self):
        for name, anchor, function in (("fs/open.c", "long do_faccessat(", "ksu_handle_faccessat"),
                                       ("fs/stat.c", "int vfs_statx_fd(", "ksu_handle_stat")):
            clean = adapter.strip_legacy_hooks(name, self.source(name))
            result = adapter.native_hooks(name, clean)
            self.assertLess(result.index("extern int " + function), result.index(anchor))
            self.assertIn("struct filename **", result)
            self.assertIn("filename_lookup(dfd, fname", result)

    def test_setresuid_declaration_precedes_the_shared_compat_helper(self):
        clean = adapter.strip_legacy_hooks("kernel/sys.c", self.source("kernel/sys.c"))
        result = adapter.native_hooks("kernel/sys.c", clean)
        self.assertLess(result.index("extern int ksu_handle_setresuid"), result.index("long __sys_setresuid("))
        self.assertLess(result.index("long __sys_setresuid("), result.index("ksu_handle_setresuid(ruid, euid, suid);"))

    def test_real_setlocalversion_uses_the_build_arguments_without_a_plus(self):
        bash = os.environ.get("K40_TEST_BASH") or shutil.which("bash")
        if not bash:
            self.skipTest("bash is required for the pinned setlocalversion regression")
        build = (ROOT / "scripts/build_k40.sh").read_text()
        arguments = re.search(r"args=\((.*?)\)\n", build, re.S).group(1).split()
        assignment = 'LOCALVERSION="-g${KERNEL_COMMIT:0:12}"'
        self.assertIn(assignment, arguments)
        config = k40.config_values((ROOT / "config/redmi-k40-miui.config").read_text())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "include/config").mkdir(parents=True)
            (root / "include/config/auto.conf").write_text(
                "CONFIG_LOCALVERSION=" + config["CONFIG_LOCALVERSION"] + "\n"
                "CONFIG_LOCALVERSION_AUTO=n\n")
            script = root / "setlocalversion"
            script.write_text(self.source("scripts/setlocalversion"))
            environment = dict(os.environ)
            environment.pop("LOCALVERSION", None)
            environment["LOCALVERSION"] = "-g" + adapter.KERNEL_REV[:12]
            suffix = subprocess.check_output(
                [bash, script.as_posix(), Path(SOURCE).as_posix()],
                cwd=root, env=environment, text=True).strip()
            self.assertEqual("4.19.325" + suffix, k40.KERNEL_RELEASE)

    def test_package_has_verified_raw_image_and_no_replacement_device_trees(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            boot = root / "kernel/out/arch/arm64/boot"
            boot.mkdir(parents=True)
            image = bytearray(128)
            image[0x38:0x3c] = b"ARM\x64"
            image.extend(b"\0Linux version " + k40.KERNEL_RELEASE.encode() + b" (test@host)\0")
            (boot / "Image").write_bytes(image)
            (root / "kernel/out/.config").write_text((ROOT / "config/redmi-k40-miui.config").read_text())
            (root / "kernel/out/include/config").mkdir(parents=True)
            release = root / "kernel/out/include/config/kernel.release"
            release.write_text(k40.KERNEL_RELEASE + "\n")
            template = {"LICENSE": b"license", "tools/ak3-core.sh": b"core", "tools/magiskboot": b"mb",
                        "tools/busybox": b"bb", "META-INF/com/google/android/update-binary": b"entry"}

            def git(arguments, **options):
                if "rev-parse" in arguments:
                    return k40.AK3_REV
                if "ls-tree" in arguments:
                    return "\n".join(template)
                return template[arguments[-1].removeprefix("HEAD:")]

            with patch.object(k40.subprocess, "check_output", side_effect=git):
                release.write_text("4.19.325-perf+\n")
                with self.assertRaisesRegex(ValueError, "kernel release"):
                    k40.package(root / "kernel", root / "template", root / "dist")
                release.write_text(k40.KERNEL_RELEASE + "\n")
                (boot / "Image").write_bytes(image.replace(k40.KERNEL_RELEASE.encode(), b"4.19.325-perf+"))
                with self.assertRaisesRegex(ValueError, "binary kernel release"):
                    k40.package(root / "kernel", root / "template", root / "dist")
                (boot / "Image").write_bytes(image)
                output = k40.package(root / "kernel", root / "template", root / "dist")
            with zipfile.ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(archive.read("Image"), image)
                self.assertFalse({"dtb", "dtbo", "boot.img", "vendor_boot.img"} & set(archive.namelist()))
                for line in archive.read("payload.sha256").decode().splitlines():
                    expected, name = line.split("  ", 1)
                    self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), expected)
                self.assertFalse(json.loads(archive.read("package-info.json"))["device_boot_tested"])
                self.assertEqual(json.loads(archive.read("package-info.json"))["kernel_release"], k40.KERNEL_RELEASE)


if __name__ == "__main__":
    unittest.main()
