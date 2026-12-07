"""Configuration checks and AK3 packaging for the alioth 4.19.325 target."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import zipfile


ROOT = Path(__file__).resolve().parents[1]
PANEL = "arch/arm64/boot/dts/vendor/qcom/dsi-panel-k11a-38-08-0a-dsc-cmd.dtsi"
AK3_REV = "41f04bdb4ee30a44e429c2c1131d5e8bb32b15f1"
PRO_REV = "ccca6f1e2a58cd1a92f520b1ffcad8de4b21ff21"
KERNEL_RELEASE = "4.19.325-perf-g3ebb63388f1c"


def check_release(release):
    if release.strip() != KERNEL_RELEASE:
        raise ValueError(f"Unexpected K40 kernel release: {release.strip()!r}")


def config_values(source):
    result = {}
    for line in source.splitlines():
        match = re.fullmatch(r"(CONFIG_\w+)=(.*)|# (CONFIG_\w+) is not set", line)
        if match:
            result[match[1] or match[3]] = match[2] if match[1] else "n"
    return result


def check_config(source):
    actual = config_values(source)
    expected = config_values((ROOT / "config/redmi-k40-miui.config").read_text())
    errors = [f"{key}: expected {value}, got {actual.get(key, 'n')}"
              for key, value in expected.items() if actual.get(key, "n") != value]
    if errors:
        raise ValueError("K40 resolved config rejected:\n" + "\n".join(errors))


def miui_panel(source):
    for dimension, old, new in (("width", "70", "695"), ("height", "155", "1546")):
        pattern = rf"(physical-{dimension}-dimension = <)({old}|{new})(>;)"
        source, count = re.subn(pattern, rf"\g<1>{new}\g<3>", source)
        if count != 1:
            raise ValueError(f"Unexpected K40 panel {dimension}")
    for prop in ("mi,mdss-dsi-pan-enable-smart-fps", "mi,mdss-dsi-smart-fps-max_framerate"):
        if source.count(prop) != 1:
            raise ValueError(f"Unexpected K40 panel property: {prop}")
        source = source.replace("// " + prop, prop)
    return source


def package(kernel, template, dist):
    kernel, template, dist = Path(kernel), Path(template), Path(dist)
    image = (kernel / "out/arch/arm64/boot/Image").read_bytes()
    if len(image) < 64 or image[0x38:0x3c] != b"ARM\x64":
        raise ValueError("Missing raw ARM64 kernel Image")
    check_release((kernel / "out/include/config/kernel.release").read_text())
    if b"Linux version " + KERNEL_RELEASE.encode() + b" " not in image:
        raise ValueError("K40 binary kernel release does not match the build metadata")
    check_config((kernel / "out/.config").read_text())
    revision = subprocess.check_output(["git", "-C", str(template), "rev-parse", "HEAD"], text=True).strip()
    if revision != AK3_REV:
        raise ValueError("Unexpected AnyKernel3 revision")
    names = subprocess.check_output(["git", "-C", str(template), "ls-tree", "-r", "--name-only", "HEAD",
                                     "LICENSE", "META-INF", "tools"], text=True).splitlines()
    files = {name: subprocess.check_output(["git", "-C", str(template), "show", f"HEAD:{name}"])
             for name in names}
    if not {"tools/ak3-core.sh", "tools/magiskboot", "tools/busybox", "LICENSE",
            "META-INF/com/google/android/update-binary"} <= files.keys():
        raise ValueError("Incomplete AnyKernel3 template")
    files["anykernel.sh"] = (ROOT / "packaging/k40/anykernel.sh").read_bytes().replace(b"\r\n", b"\n")
    files["Image"] = image
    files["package-info.json"] = (json.dumps({
        "device_source_target": "alioth", "version": 35345, "version_name": "4.3.0",
        "kernel": "4.19.325", "kernel_release": KERNEL_RELEASE,
        "pro_commit": PRO_REV, "susfs": "v2.4.0",
        "kernel_sha256": hashlib.sha256(image).hexdigest(), "anykernel_commit": AK3_REV,
        "rom_target": "official MIUI / HyperOS vendor-driver configuration",
        "partition_scope": "active boot only; no DTB/DTBO/vendor_boot/vbmeta replacement payload",
        "device_boot_tested": False, "installer_flash_tested": False,
    }, indent=2) + "\n").encode()
    files["payload.sha256"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    dist.mkdir(parents=True, exist_ok=True)
    output = dist / "35345-RedmiK40-4.19.325-bakasupro-SUSFS-AnyKernel3.zip"
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name, (2026, 12, 7, 0, 0, 0))
            executable = name.endswith(".sh") or name.startswith("tools/") or name.endswith("update-binary")
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None or archive.read("Image") != image:
            raise ValueError("AK3 CRC or payload verification failed")
    (dist / "SHA256SUMS").write_text(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name}\n", encoding="ascii")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    config_parser = commands.add_parser("check-config")
    config_parser.add_argument("config", type=Path)
    panel_parser = commands.add_parser("panel")
    panel_parser.add_argument("kernel", type=Path)
    package_parser = commands.add_parser("package")
    package_parser.add_argument("--kernel", required=True, type=Path)
    package_parser.add_argument("--ak3", required=True, type=Path)
    package_parser.add_argument("--dist", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "check-config":
        check_config(args.config.read_text())
    elif args.command == "panel":
        path = args.kernel / PANEL
        path.write_bytes(miui_panel(path.read_text()).encode())
    else:
        print(package(args.kernel, args.ak3, args.dist))
