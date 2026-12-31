"""Contracts for the private BakaSU Pro build integration."""
import os
import re
from pathlib import Path
import subprocess
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
GKI = (WF / "build.yml").exists()
BUILDERS = ("build.yml", "build-make.yml") if GKI else ("Build Kernel OnePlus.yml", "build-kernel-original-make.yml")
INPUT = "bakasu_version" if GKI else "BAKASU_VERSION"
PIN = "b89b9d960ec788460a7a6e4289f869762f306957"
KERNEL_PIN = "60dd965f5f4923d34e9df4afb8f95a923447f7b4"
KERNEL_PINS = {
    "35275": KERNEL_PIN,
    "35285": "7f9baf5baf904edcbc9f339c792215b32fae0be0",
    "35295": "36c14ab8cd7b69a707f6dd3aabd5805a837036fd",
    "35305": "5d3c0d1ac8deaa5117526b07c5dca1b451a03c7c",
    "35315": "2788f3f20daed12160106294f0bb3c98aa7672f2",
    "35325": "ddc06daf026867e537a3c8d532f1223d5b3cc920",
    "35335": "f44cbae5c1ce6633cc4657fc5b971703c4ffef5e",
    "35345": "ffd374c019aefacf103452c2148ba6c51dc496c6",
    "35355": "047e00cc2eee679066e2151a135270cdf42c1096",
    "35365": "3d2a9ac4a49c48cdeba78d50083d23cbf3e74759",
    "35375": "f2de41068ba2eb1a319fcb64118fc7eeeba81822",
}
FULL_ENTRIES = {
    "kernel-a12-5-10.yml", "kernel-a13-5-15.yml", "kernel-a14-6-1.yml",
    "kernel-a15-6-6.yml", "kernel-a16-6-12.yml", "kernel-a17-6-18.yml",
}
BASH = os.environ.get("BAKASU_TEST_BASH", "bash")

def read(name):
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))

class ProWorkflowTests(unittest.TestCase):
    def test_all_defaults_and_choices(self):
        for path in WF.glob("*.yml"):
            if path.name == "kernel-redmi-k40.yml":
                continue  # The independent legacy build keeps its own Pro pin.
            workflow = read(path.name)
            events = workflow.get("on", workflow.get(True, {}))
            for event in ("workflow_call", "workflow_dispatch"):
                schema = (events.get(event) or {}).get("inputs", {}).get(INPUT)
                if schema:
                    selected_default = "35295" if path.name in FULL_ENTRIES or path.name in BUILDERS else "35275"
                    self.assertEqual(schema["default"], selected_default, path.name)
                    if schema["type"] == "choice":
                        if path.name in FULL_ENTRIES:
                            expected = list(KERNEL_PINS)
                        else:
                            expected = ["35275"]
                            if path.name == "kernel-custom.yml":
                                expected.extend(("35315", "35325", "35335", "35345", "35355", "35365", "35375"))
                        self.assertEqual(schema["options"], expected)
            for job in workflow.get("jobs", {}).values():
                selected = job.get("with", {}).get(INPUT)
                if selected:
                    if path.name == "kernel-test-a12-5-10-236.yml":
                        self.assertEqual(selected, "35285")
                    else:
                        fallback = "35295" if path.name in FULL_ENTRIES else "35275"
                        self.assertIn(selected, ("35275", "${{ inputs." + INPUT + " }}",
                                                 "${{ inputs." + INPUT + " || '" + fallback + "' }}"))

    def test_35315_single_kernel_entry_has_no_matrix_or_legacy_manager(self):
        jobs = read("kernel-custom.yml")["jobs"]
        kernel = jobs["build-custom-kernel"]
        self.assertNotIn("strategy", kernel)
        self.assertEqual(kernel["uses"], "./.github/workflows/build.yml")
        self.assertEqual(kernel["with"]["onlyAk3"], "${{ inputs.onlyAk3 || false }}")
        self.assertEqual(jobs["get-ksu-manager"]["if"],
                         "inputs.bakasu_version != '35315' && inputs.bakasu_version != '35325' && inputs.bakasu_version != '35335' && inputs.bakasu_version != '35345' && inputs.bakasu_version != '35355' && inputs.bakasu_version != '35365' && inputs.bakasu_version != '35375'")

    def test_source_preflight_checks_latest_release(self):
        job = read("bakasu-source-check.yml")["jobs"]["verify-source"]
        run = next(s["run"] for s in job["steps"] if "scripts/checkout_bakasu.sh" in s.get("run", ""))
        self.assertIn('scripts/checkout_bakasu.sh" ' + KERNEL_PINS["35375"], run)
        self.assertIn("grep -Fx 'KSU_VERSION := 35375'", run)
        self.assertIn("scripts/check_bakasu_proc_native.py", run)
        self.assertIn("grep -Fx '4.3.0'", run)
        self.assertIn('extra["managerVersionCode"] = 35375', run)
        self.assertIn('const MAINTENANCE_VERSION_CODE: u32 = 35375;', run)
        self.assertIn("kernelsu-objs += feature/proc_app_access.o", run)
        self.assertIn("kernelsu-objs += feature/proc_app_query.o", run)

    def test_35355_keeps_builtin_source_and_image_checks(self):
        for name in BUILDERS:
            steps = next(iter(read(name)["jobs"].values()))["steps"]
            source = next(s for s in steps if s.get("name", "").startswith("Record BakaSU Pro"))
            self.assertIn("inputs.bakasu_version == '35355'", source["if"])
            self.assertIn('35355', source["run"])
            self.assertIn("scripts/check_bakasu_proc_native.py", source["run"])
            image = next(s for s in steps if "builtin.sh\" image" in s.get("run", ""))
            self.assertIn('"${{ inputs.bakasu_version }}" == 35355', image["run"])

    def test_builders_use_native_source_without_overwriting_it(self):
        for name in BUILDERS:
            job = next(iter(read(name)["jobs"].values()))
            runs = "\n".join(s.get("run", "") for s in job["steps"])
            self.assertIn('scripts/checkout_bakasu.sh" "$BAKASU_COMMIT"', runs)
            step = next(s for s in job["steps"] if "scripts/checkout_bakasu.sh" in s.get("run", ""))
            self.assertIn("secrets.BAKASU_DEPLOY_KEY", step["env"]["BAKASU_DEPLOY_KEY"])
            for pin in KERNEL_PINS.values():
                self.assertIn(pin, runs)
            self.assertNotIn("SUSFS_KSU_COMMIT", job.get("env", {}))
            step = next(s for s in job["steps"] if s.get("id") == "bakasu_susfs_setup")
            for forbidden in ("curl ", "cp ", "git apply", "path.write", "Please wait susfs update"):
                self.assertNotIn(forbidden, step["run"])
            self.assertIn("kernel/Kbuild", step["run"])
            self.assertIn("selinux_hide.c", step["run"])
            self.assertIn("selinux_hide.h", step["run"])
            self.assertIn("preinit/preinit.c", step["run"])
            self.assertIn("preinit/preinit.h", step["run"])
            self.assertIn("--disable KSU_MULTI_MANAGER_SUPPORT", step["run"])
            if GKI:
                self.assertEqual(step["if"], "inputs.ksu_variant == 'BakaSU Pro'")

    def test_selector_executes_and_rejects_old_versions(self):
        for name in BUILDERS:
            job = next(iter(read(name)["jobs"].values()))
            selector = next(s for s in job["steps"] if s.get("id") == "bakasu_version")
            for version in (*KERNEL_PINS, "35274", "35273", "35270", "35268", "35240", "35239", "35238", "35237", "35236", "35235", "35226", "35227", "35266", ""):
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "env"
                    path.touch()
                    result = subprocess.run([BASH, "-e", "-c", selector["run"]], capture_output=True,
                        env=dict(os.environ, BAKASU_VERSION=version, GITHUB_ENV=path.as_posix()))
                    self.assertEqual(result.returncode == 0, version in KERNEL_PINS, result.stderr)
                    if version in KERNEL_PINS:
                        self.assertEqual(path.read_text().strip(), "BAKASU_COMMIT=" + KERNEL_PINS[version])

    def test_android16_matrix_keeps_6_12_23_and_make_builder(self):
        job = read("kernel-a16-6-12.yml")["jobs"]["build-kernel-a16-6-12"]
        self.assertEqual(job["strategy"]["matrix"]["include"], [
            {"sub_level": "23", "os_patch_level": "2025-06", "source_revision": "r58"},
            {"sub_level": "30", "os_patch_level": "2025-07", "source_revision": "r29"},
            {"sub_level": "38", "os_patch_level": "2025-08", "source_revision": "r26"},
            {"sub_level": "58", "os_patch_level": "2025-12"},
            {"sub_level": "69", "os_patch_level": "2026-03"},
            {"sub_level": "81", "os_patch_level": "2026-06", "source_revision": "r47"},
            {"sub_level": "92", "os_patch_level": "2026-09", "source_revision": "r18"}])
        self.assertEqual(job["uses"], "./.github/workflows/build-make.yml")

    def test_full_matrix_preserves_targets_and_selects_latest_revisions(self):
        expected = {
            "kernel-a12-5-10.yml": (18, (("257", "2026-07", "r3"), ("269", "2026-10", "r2"))),
            "kernel-a13-5-15.yml": (22, (("211", "2026-09", "r6"),)),
            "kernel-a14-6-1.yml": (24, (("172", "2026-06", "r21"), ("176", "2026-09", "r10"))),
            "kernel-a15-6-6.yml": (15, (("139", "2026-07", "r20"), ("143", "2026-10", "r4"))),
            "kernel-a16-6-12.yml": (7, (("81", "2026-06", "r47"), ("92", "2026-09", "r18"))),
            "kernel-a17-6-18.yml": (3, (("32", "2026-09", "r17"),)),
        }
        for name, (count, releases) in expected.items():
            job = next(iter(read(name)["jobs"].values()))
            matrix = job["strategy"]["matrix"]["include"]
            self.assertEqual(len(matrix), count, name)
            self.assertEqual(len({row["sub_level"] for row in matrix}), count, name)
            latest = [{"sub_level": sublevel, "os_patch_level": month, "source_revision": revision}
                      for sublevel, month, revision in releases]
            if name == "kernel-a12-5-10.yml":
                for row in latest:
                    row["revision"] = row["source_revision"]
                self.assertEqual(job["with"]["revision"], "${{ matrix.revision }}")
            self.assertEqual(matrix[-len(latest):], latest, name)
            self.assertEqual(job["with"]["source_revision"], "${{ matrix.source_revision }}", name)
            if name == "kernel-a15-6-6.yml":
                self.assertEqual([item for item in matrix if item["sub_level"] == "89"],
                                 [{"sub_level": "89", "os_patch_level": "2025-06"}])

    @unittest.skipUnless(GKI, "GKI manager workflow only")
    def test_manager_uses_private_signed_artifact(self):
        job = read("get-manager.yml")["jobs"]["get_ksu_manager"]
        self.assertEqual(job["env"]["BAKASU_MANAGER_COMMIT"], PIN)
        self.assertEqual(job["env"]["BAKASU_MANAGER_VERSION"], "35275")
        runs = "\n".join(s.get("run", "") for s in job["steps"])
        self.assertIn('REPO="vring99/BakaSU"', runs)
        self.assertIn('KSUM="BakaSU-Pro-release"', runs)
        self.assertIn("build-private-manager.yml", runs)
        self.assertIn("head_sha=$BAKASU_MANAGER_COMMIT", runs)
        self.assertNotIn("Baka-SU/BakaSU", runs)

    def test_fixed_native_kernel_version_ignores_commit_count(self):
        for name in BUILDERS:
            job = next(iter(read(name)["jobs"].values()))
            runs = "\n".join(s.get("run", "") for s in job["steps"])
            block = re.search(
                r'(?m)^[ \t]*KSU_VERSION=\$\(sed [^\n]*\)\n'
                r'[ \t]*if \[ "\$KSU_VERSION" != "\$BAKASU_VERSION" \]; then\n'
                r'(?:[^\n]*\n)*?[ \t]*fi', runs)
            self.assertIsNotNone(block, name)
            fixtures = ("KSU_VERSION := 35275\n", "KSU_VERSION := 35278\n",
                        "", "KSU_VERSION := $(shell expr 30000 + 4578 + 700)\n",
                        "KSU_VERSION := 35275\nKSU_VERSION := 35278\n")
            for source in fixtures:
                with self.subTest(builder=name, source=source), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    (root / "kernel").mkdir()
                    (root / "kernel/Kbuild").write_text(source)
                    script = 'git() { echo "unexpected commit-count query" >&2; return 91; }\n'
                    result = subprocess.run(
                        [BASH, "-e", "-c", script + block[0]], cwd=root,
                        env=dict(os.environ, BAKASU_VERSION="35275"),
                        capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0 if source == fixtures[0] else 1,
                                     result.stdout + result.stderr)

    def test_all_family_matrix_preserved(self):
        name = "kernel-bakasu-35226.yml" if GKI else "Build Kernel OnePlus-35226.yml"
        jobs = read(name)["jobs"]
        self.assertEqual(len(jobs), 6 if GKI else 2)
        for job in jobs.values():
            self.assertEqual(job["with"][INPUT], "35275")
            if GKI and job["uses"].endswith(("kernel-a15-6-6.yml", "kernel-a16-6-12.yml")):
                self.assertIs(job["with"]["use_zram"], False)
            if GKI and job["uses"].endswith("kernel-a12-5-10.yml"):
                self.assertIs(job["with"]["onlyAk3"], False)

    def test_version_validation_and_artifact_identity(self):
        for name in BUILDERS:
            job = next(iter(read(name)["jobs"].values()))
            runs = "\n".join(s.get("run", "") for s in job["steps"])
            self.assertIn('if [ "$KSU_VERSION" != "$BAKASU_VERSION" ]; then', runs)
            self.assertIn('echo "KSUVER=$KSU_VERSION"', runs)
            uploads = [s["with"]["name"] for s in job["steps"]
                       if s.get("uses", "").startswith("actions/upload-artifact@")]
            self.assertTrue(any("${{ env.KSUVER }}" in name for name in uploads))
        manager = read("get-manager.yml")["jobs"]["get_ksu_manager"]
        version = next(s["run"] for s in manager["steps"] if s.get("id") == "get_version")
        self.assertIn(PIN, version)
        self.assertIn('"$KSU_VERSION" != "$BAKASU_MANAGER_VERSION"', version)
        main_runs = "\n".join(s.get("run", "") for job in read("main.yml")["jobs"].values()
                              for s in job.get("steps", []))
        self.assertIn("35275) KSU_REF=" + PIN, main_runs)

    def test_manager_rejects_kernel_version_mismatch(self):
        job = read("get-manager.yml")["jobs"]["get_ksu_manager"]
        run = next(s["run"] for s in job["steps"] if s.get("id") == "get_version")
        run = run.replace("${{ inputs.kernelsu_variant }}", "BakaSU Pro")
        stubs = '''
git() {
    case "$1" in
        clone) mkdir KernelSU ;;
        -C) return 0 ;;
        rev-list) printf '%s\\n' "$TEST_COUNT" ;;
        *) return 92 ;;
    esac
}
curl() { printf 'version=v2.4\\n'; }
'''
        for count, manager_version, expected in (("4575", "35275", 0),
                                                  ("4574", "35275", 1),
                                                  ("4575", "35274", 1)):
            with self.subTest(count=count, manager=manager_version), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                env = dict(os.environ, BAKASU_VERSION="35275", TEST_COUNT=count,
                           BAKASU_MANAGER_VERSION=manager_version,
                           GITHUB_ENV=(root / "env").as_posix(),
                           GITHUB_OUTPUT=(root / "output").as_posix())
                result = subprocess.run([BASH, "-e", "-c", stubs + run], cwd=root,
                                        env=env, capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                if expected == 0:
                    self.assertIn("kversion=35275", (root / "output").read_text())
                else:
                    self.assertIn("kernel/manager version does not match", result.stdout)

if __name__ == "__main__":
    unittest.main()
