"""Record actual source KMI generation and generated release header after build."""
import hashlib
import json
from pathlib import Path
import re
import sys

from read_kmi_generation import read_generation


def attest(root):
    root = Path(root)
    common = root / "common"
    generation = read_generation(common)
    candidates = (common / "out/include/generated/utsrelease.h",
                  common / "include/generated/utsrelease.h")
    headers = []
    for path in candidates:
        if not path.is_file():
            continue
        data = path.read_bytes()
        match = re.search(rb'(?m)^#define UTS_RELEASE "([^"]+)"[ \t]*\r?$', data)
        if not match:
            raise ValueError("Malformed generated UTS_RELEASE header")
        release = match[1].decode("ascii")
        if not release.startswith("6.18.") or "-android17-" not in release:
            raise ValueError("Generated release header is outside Android 17 / 6.18")
        headers.append({"path": str(path.relative_to(root)), "utsrelease": release,
                        "sha256": hashlib.sha256(data).hexdigest()})
    if not headers or len({h["utsrelease"] for h in headers}) != 1:
        raise ValueError("Missing or conflicting actual generated release headers")
    evidence = []
    for name in ("build.config.constants", "build.config.constants.bzl"):
        path = common / name
        if path.is_file():
            data = path.read_bytes()
            evidence.append({"path": "common/" + name,
                             "sha256": hashlib.sha256(data).hexdigest(),
                             "kmi_lines": [line for line in data.decode().splitlines()
                                           if "KMI_GENERATION" in line]})
    return {"family": "6.18", "android": "android17", "generation": generation,
            "source_evidence": evidence, "generated_headers": headers,
            "generation_verified": True, "device_tested": False}


if __name__ == "__main__":
    print("BakaSU GKI generation: " + json.dumps(attest(sys.argv[1]), sort_keys=True))
