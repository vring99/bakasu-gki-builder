"""Exercise real Git fallback without network or kernel compilation."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/fetch_common_source.sh"


@unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "Git and Bash required")
class CommonSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "upstream"
        self.repo.mkdir()
        self.env = dict(os.environ, GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                        GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.git("init", "-q")
        (self.repo / "Makefile").write_text("SUBLEVEL = 23\n", encoding="ascii")
        self.git("add", "Makefile")
        self.git("commit", "-qm", "exact source")
        self.git("tag", "-a", "android16-6.12-2025-06_r58", "-m", "source tag")
        self.sha = self.git("rev-parse", "HEAD").stdout.strip()
        self.archive = self.root / "source.tar.gz"
        self.archive.write_bytes(subprocess.check_output(
            ["git", "-C", str(self.repo), "archive", "--format=tar.gz", "HEAD"], env=self.env))
        bindir = self.root / "bin"
        bindir.mkdir()
        curl = bindir / "curl"
        curl.write_text(
            "#!/usr/bin/env bash\n"
            'printf "%s\\n" "$FAKE_CURL" >> "$FAKE_CURL_LOG"\n'
            'while [[ $# -gt 0 ]]; do\n'
            '  if [[ "$1" == "-o" ]]; then output=$2; shift 2; else shift; fi\n'
            "done\n"
            'case "$FAKE_CURL" in\n'
            ' good) cp "$FAKE_ARCHIVE" "$output";;\n'
            ' html) printf "<html>temporary error</html>" > "$output";;\n'
            ' fail) exit 22;;\n'
            "esac\n", encoding="ascii")
        curl.chmod(0o755)
        self.bindir = ("/" + bindir.drive[0].lower() + bindir.as_posix()[2:]
                       if bindir.drive else bindir.as_posix())
        self.curl_log = self.root / "curl.log"
        self.env.update(FAKE_ARCHIVE=self.archive.as_posix(),
                        FAKE_CURL_LOG=self.curl_log.as_posix())
        self.work = self.root / "work"
        self.work.mkdir()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], env=self.env,
                              check=True, capture_output=True, text=True)

    def fetch(self, mode, ref="refs/tags/android16-6.12-2025-06_r58"):
        return subprocess.run(
            ["bash", "-c", 'export PATH="$1:$PATH"; shift; exec bash "$@"', "source-test",
             self.bindir, SCRIPT.as_posix(), self.repo.as_posix(), ref, "common"],
            cwd=self.work, env=dict(self.env, FAKE_CURL=mode), capture_output=True, text=True)

    def assert_source(self, result, marker):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(marker + self.sha, result.stdout)
        self.assertEqual((self.work / "common/Makefile").read_text(), "SUBLEVEL = 23\n")
        self.assertFalse((self.work / "common/.git").exists())
        self.assertFalse((self.work / "common.tar.gz").exists())
        self.assertTrue(self.curl_log.is_file(), "The curl fixture must have been exercised")

    def test_valid_archive_retains_the_resolved_source(self):
        self.assert_source(self.fetch("good"), "archive verified: ")

    def test_html_response_falls_back_to_the_exact_annotated_tag(self):
        self.assert_source(self.fetch("html"), "Git fallback verified: ")

    def test_http_failure_falls_back_to_the_same_source(self):
        self.assert_source(self.fetch("fail"), "Git fallback verified: ")

    def test_missing_tag_does_not_switch_to_another_revision(self):
        self.assertNotEqual(self.fetch("html", "refs/tags/missing").returncode, 0)
        self.assertFalse((self.work / "common").exists())

    def test_existing_source_is_not_overwritten(self):
        (self.work / "common").mkdir()
        self.assertNotEqual(self.fetch("good").returncode, 0)
        self.assertTrue((self.work / "common").is_dir())


class CommonSourceWorkflowTests(unittest.TestCase):
    def test_make_builder_uses_the_validated_source_helper(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/build-make.yml").read_text(encoding="utf8"))
        steps = next(iter(workflow["jobs"].values()))["steps"]
        step = next(s for s in steps if s["name"] == "初始化并同步内核源码")
        self.assertIn('scripts/fetch_common_source.sh', step["run"])
        self.assertIn('"$KERNEL_SOURCE_REF" common', step["run"])
        self.assertNotIn('curl -L "https://android.googlesource.com/kernel/common.git/+archive/', step["run"])


if __name__ == "__main__":
    unittest.main()
