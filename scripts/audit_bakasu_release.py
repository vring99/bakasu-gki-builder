"""Attest the exact immutable Pro source selected for this release."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

PIN = "f2de41068ba2eb1a319fcb64118fc7eeeba81822"
CURRENT = "cb2298a6fa55b2026548e0fcf409548df95ee676680fa9ac463ed6a23ca3205b"
LEGACY = "4467a1d3c7ca99f505643f8a60ef5d98ebb08cc6bf043c82be4f668ffc737e0b"


def audit(root):
    root = Path(root)
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"],
                                   text=True).strip()
    if head != PIN:
        raise ValueError("Pro checkout does not match the fixed release source")
    subprocess.run(["git", "-C", str(root), "diff", "--exit-code", "HEAD", "--",
                    "kernel", "uapi", "userspace"], check=True)
    read = lambda path: (root / path).read_text(encoding="utf-8")
    for path, expression in (
            ("kernel/Kbuild", r"(?m)^KSU_VERSION := 35375$"),
            ("manager/build.gradle.kts", r'(?m)^extra\["managerVersionCode"\] = 35375$'),
            ("userspace/ksud/build.rs", r"const MAINTENANCE_VERSION_CODE: u32 = 35375;"),
            ("uapi/supercall.h", r"static const __u32 KERNEL_SU_UAPI_VERSION = 7;")):
        if not re.search(expression, read(path)):
            raise ValueError("Release version/UAPI mismatch in " + path)
    if read("kernel/VERSION").strip() != "4.3.0":
        raise ValueError("Main release version mismatch")
    header = read("kernel/manager/manager_sign.h")
    if not re.search(r'#define EXPECTED_HASH_BAKASU\s+"' + CURRENT + '"', header):
        raise ValueError("Current manager identity mismatch")
    for file, size, expected in (
            ("docs/private-manager-cert.der", 980, CURRENT),
            ("docs/legacy-manager-cert.der", 826, LEGACY)):
        raw = (root / file).read_bytes()
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Manager certificate mismatch")
    dispatch = read("kernel/supercall/dispatch.c")
    if dispatch.count("cmd.flags |= KSU_GET_INFO_FLAG_CURRENT_MANAGER_CERT;") != 2:
        raise ValueError("Current manager capability missing from GET_INFO paths")
    if "cmd.uapi_version = KERNEL_SU_UAPI_VERSION;" not in dispatch:
        raise ValueError("GET_INFO UAPI assignment is missing")
    return {"source_sha": head, "version": 35375, "main_version": "4.3.0",
            "uapi": 7, "current_manager_sha256": CURRENT,
            "legacy_manager_sha256": LEGACY, "native_source_pristine": True}


if __name__ == "__main__":
    print("BakaSU release identity: " + json.dumps(audit(sys.argv[1]), sort_keys=True))
