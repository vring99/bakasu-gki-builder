"""Regression checks for source identity and actual 6.18 generated headers."""
import importlib.util
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import attest_gki_generation as generation
import audit_bakasu_release as release


class GenerationTests(unittest.TestCase):
    def fixture(self, root, number=6, release_string="6.18.32-android17-g123-ab123"):
        common = root / "common"
        common.mkdir()
        (common / "build.config.constants").write_text(f"KMI_GENERATION={number}\n")
        header = common / "out/include/generated/utsrelease.h"
        header.parent.mkdir(parents=True)
        header.write_text(f'#define UTS_RELEASE "{release_string}"\n')
        return header

    def test_actual_generation_five_and_six_are_preserved(self):
        for number in (5, 6):
            with self.subTest(generation=number), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.fixture(root, number)
                result = generation.attest(root)
                self.assertEqual(result["generation"], number)
                self.assertTrue(result["generation_verified"])
                self.assertEqual(len(result["generated_headers"]), 1)

    def test_missing_generated_header_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fixture(root).unlink()
            with self.assertRaisesRegex(ValueError, "Missing"):
                generation.attest(root)

    def test_kleaf_generated_header_archive_is_read_without_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            header = self.fixture(root)
            data = header.read_bytes()
            header.unlink()
            archive = root / "bazel-bin/common/kernel_aarch64/out-dir-kernel-headers.tar.gz"
            archive.parent.mkdir(parents=True)
            with tarfile.open(archive, "w:gz") as output:
                member = tarfile.TarInfo("include/generated/utsrelease.h")
                member.size = len(data)
                output.addfile(member, io.BytesIO(data))
            result = generation.attest(root)
            self.assertEqual(result["generated_headers"][0]["utsrelease"],
                             "6.18.32-android17-g123-ab123")
            self.assertIn("out-dir-kernel-headers.tar.gz!",
                          result["generated_headers"][0]["path"])
            self.assertFalse(header.exists())

    def test_kleaf_archive_duplicate_or_link_header_is_rejected(self):
        for duplicate in (False, True):
            with self.subTest(duplicate=duplicate), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                header = self.fixture(root)
                data = header.read_bytes()
                header.unlink()
                archive = root / "bazel-bin/common/kernel_aarch64/out-dir-kernel-headers.tar.gz"
                archive.parent.mkdir(parents=True)
                with tarfile.open(archive, "w:gz") as output:
                    member = tarfile.TarInfo("include/generated/utsrelease.h")
                    member.size = len(data)
                    if not duplicate:
                        member.type = tarfile.SYMTYPE
                        member.linkname = "/untrusted/header"
                        output.addfile(member)
                    else:
                        output.addfile(member, io.BytesIO(data))
                        output.addfile(member, io.BytesIO(data))
                with self.assertRaises(ValueError):
                    generation.attest(root)

    def test_conflicting_generated_headers_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fixture(root)
            other = root / "common/include/generated/utsrelease.h"
            other.parent.mkdir(parents=True)
            other.write_text('#define UTS_RELEASE "6.18.21-android17-g456"\n')
            with self.assertRaisesRegex(ValueError, "conflicting"):
                generation.attest(root)

    def test_wrong_generated_family_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fixture(root, release_string="6.12.58-android16-5-g123")
            with self.assertRaisesRegex(ValueError, "outside"):
                generation.attest(root)

    def test_missing_source_generation_is_not_assumed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fixture(root)
            (root / "common/build.config.constants").write_text("# no generation\n")
            with self.assertRaises(ValueError):
                generation.attest(root)


class SourceTests(unittest.TestCase):
    def test_different_checkout_is_rejected_before_reading_release_files(self):
        with mock.patch.object(release.subprocess, "check_output", return_value="a" * 40):
            with self.assertRaisesRegex(ValueError, "fixed release"):
                release.audit(Path("unused"))


if __name__ == "__main__":
    unittest.main()
