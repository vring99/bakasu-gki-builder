"""Exercise the pinned port against the three released Android 17 source shapes."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import apply_susfs_618 as port
import susfs_kallsyms


class PortGuardTests(unittest.TestCase):
    def test_upstream_patch_inventory_is_pinned(self):
        source = json.loads((port.PATCHES / "SOURCE.json").read_text())
        self.assertEqual(source["port_commit"], "d281ca6aedeaa07674350962aa0fa4ad826ec74f")
        self.assertEqual(source["susfs_commit"], "9b0b13f069673b9b07b713a5c66977de4d62b175")
        for patch in source["patches"]:
            self.assertEqual(port.digest(port.PATCHES / patch["path"]), patch["sha256"])

    def test_wrong_kernel_family_is_rejected_before_patching(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Makefile").write_text("VERSION = 6\nPATCHLEVEL = 12\nSUBLEVEL = 58\n")
            with self.assertRaisesRegex(ValueError, "actual Linux 6.18"):
                port.validate_inputs(root, root)

    def test_wrong_susfs_source_is_rejected_before_patching(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Makefile").write_text("VERSION = 6\nPATCHLEVEL = 18\nSUBLEVEL = 32\n")
            with mock.patch.object(port.subprocess, "check_output", return_value="a" * 40):
                with self.assertRaisesRegex(ValueError, "pinned port baseline"):
                    port.validate_inputs(root, root)

    def test_unexpected_patch_error_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            patch = root / "input.patch"
            patch.touch()
            with mock.patch.object(port.subprocess, "run",
                                   return_value=subprocess.CompletedProcess([], 2, b"broken patch")):
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaisesRegex(RuntimeError, "Patch application failed"):
                        port.apply_patch(root, patch, allow_rejects=True)


@unittest.skipUnless(os.environ.get("SUSFS_618_REHEARSAL_ROOT"), "source snapshots not supplied")
class ActualSourceTests(unittest.TestCase):
    def test_port_applies_to_each_published_kernel_source(self):
        fixtures = Path(os.environ["SUSFS_618_REHEARSAL_ROOT"])
        for version in ("6.18.20", "6.18.21", "6.18.32"):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                common = Path(tmp) / "common"
                shutil.copytree(fixtures / "source-fixtures" / version, common)
                with contextlib.redirect_stdout(io.StringIO()):
                    result = port.apply(common, fixtures / "susfs-base")
                self.assertEqual(result["unresolved_rejects"], 0)
                self.assertFalse(list(common.rglob("*.rej")))
                self.assertIn("susfs_init", (common / "fs/susfs.c").read_text())
                self.assertIn("susfs_selinux_lsm_setattr",
                              (common / "security/selinux/hooks.c").read_text())
                for helper, target in (
                    ("susfs_type_keys.py", "fs/susfs.c"),
                    ("susfs_context_buffer.py", "security/selinux/ss/services.c"),
                ):
                    for flags in ([], ["--check"]):
                        subprocess.run(
                            [sys.executable, str(fixtures / "tools" / helper),
                             "--file", str(common / target), *flags],
                            check=True, capture_output=True)
                susfs_kallsyms.repair(common)


if __name__ == "__main__":
    unittest.main()
