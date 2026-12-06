"""Package the accepted nabu 35345 kernel without rebuilding or flashing it."""

import argparse
import hashlib
import json
from pathlib import Path
import stat
import struct
import subprocess
import zipfile


ROOT = Path(__file__).resolve().parents[1]
AK3_REV = "41f04bdb4ee30a44e429c2c1131d5e8bb32b15f1"
ARTIFACT_SHA256 = "a90f19726ce1919fadc2c1a707e7f642d252158ffffe15b54f324386487dcfd4"
IMAGE_SHA256 = "47e49a0a74d7eb21008d765063e0693390db9417176eba3da0161de666c04f40"
WLAN_SHA256 = "58aef86bf5bab99c994df003f495d72ffd8dc804e8f4d699267e438d676e41fa"
ZIP_TIME = (2026, 12, 7, 0, 0, 0)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def extract_image(archive):
    data = archive.read_bytes()
    if sha256(data) != ARTIFACT_SHA256:
        raise ValueError("Not the accepted nabu CI artifact")
    with zipfile.ZipFile(archive) as source:
        if source.testzip() is not None:
            raise ValueError("Kernel artifact CRC failure")
        blob = source.read("Image-dtb")
        build_info = source.read("build-info.txt")
    if not blob.startswith(b"UNCOMPRESSED_IMG") or len(blob) < 20:
        raise ValueError("Unexpected Xiaomi Image-dtb container")
    size, = struct.unpack_from("<I", blob, 16)
    image = blob[20:20 + size]
    if (len(image) != size or image[0x38:0x3c] != b"ARM\x64"
            or sha256(image) != IMAGE_SHA256):
        raise ValueError("Raw Image does not match the installed, accepted kernel")
    return image, build_info


def upstream_files(directory):
    def git(*arguments):
        return subprocess.check_output(["git", "-C", str(directory), *arguments])

    if git("rev-parse", "HEAD").decode().strip() != AK3_REV:
        raise ValueError("Unexpected AnyKernel3 source revision")
    names = git("ls-tree", "-r", "--name-only", "HEAD", "LICENSE", "META-INF", "tools").decode().splitlines()
    files = {name: git("show", f"HEAD:{name}") for name in names}
    required = {"LICENSE", "tools/ak3-core.sh", "tools/magiskboot", "tools/busybox",
                "META-INF/com/google/android/update-binary", "META-INF/com/google/android/updater-script"}
    if not required <= files.keys():
        raise ValueError("Incomplete AnyKernel3 template")
    return files


def make_package(archive, template, output):
    if output.exists():
        raise ValueError("Refusing to overwrite an existing package")
    image, build_info = extract_image(archive)
    files = upstream_files(template)
    for name, path in {
        "anykernel.sh": ROOT / "packaging/nabu/anykernel.sh",
        "patch/nabu-functions.sh": ROOT / "packaging/nabu/nabu-functions.sh",
        "patch/nabu-35345-builtin-wlan.sh": ROOT / "scripts/nabu-35345-builtin-wlan.sh",
    }.items():
        files[name] = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(files["patch/nabu-35345-builtin-wlan.sh"]) != WLAN_SHA256:
        raise ValueError("WLAN helper differs from the accepted service script")
    files["Image"] = image
    files["build-info.txt"] = build_info
    files["package-info.json"] = (json.dumps({
        "device": "nabu", "version": 35345, "android": 13,
        "boot_header": 3, "ci_run": 47679127470, "anykernel_commit": AK3_REV,
        "kernel_sha256": IMAGE_SHA256, "source_artifact_sha256": ARTIFACT_SHA256,
        "kernel_format": "raw ARM64 Image; Xiaomi wrapper and appended DTBs excluded",
        "partitions": "active boot only; preserve vendor_boot/dtbo/vbmeta",
        "ramdisk": "preserve clean ramdisk; restore recognized Magisk backup",
        "wlan_helper": "/data/adb/service.d/nabu-35345-builtin-wlan.sh",
        "process_isolation": "unsupported", "susfs": False,
        "ak3_flash_tested": False,
    }, indent=2) + "\n").encode()
    files["payload.sha256"] = "".join(
        f"{sha256(data)}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as result:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name, ZIP_TIME)
            executable = name.endswith(".sh") or name.startswith("tools/") or name.endswith("update-binary")
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
            result.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(output) as result:
        if result.testzip() is not None or result.read("Image") != image:
            raise ValueError("AK3 ZIP verification failed")
    return {"path": str(output), "bytes": output.stat().st_size,
            "sha256": sha256(output.read_bytes()), "entries": len(files), "crc": "all entries passed",
            "kernel_sha256": IMAGE_SHA256, "anykernel_commit": AK3_REV, "flashed": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", required=True, type=Path)
    parser.add_argument("--anykernel", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(make_package(args.artifact, args.anykernel, args.output), indent=2))
