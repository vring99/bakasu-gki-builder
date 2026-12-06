"""Integrate Xiaomi's separately published nabu audio and WLAN as built-ins."""

from pathlib import Path
import re
import shutil
import subprocess
import sys


KERNEL_REV = "71b6effd2dfa8f703dd1ea17acd1323b2fd3cf6c"
AUDIO_REV = "d41f8e1a6827294af6a61adbe18544518e750166"
WLAN_REV = "ec6815450ff18c9578346c0508ed19605154e47b"


def revision(root, expected):
    actual = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if actual != expected:
        raise ValueError(f"Unexpected source revision at {root}: {actual}")


def main(kernel, wlan):
    audio = kernel / "techpack/audio"
    revision(kernel, KERNEL_REV)
    revision(audio, AUDIO_REV)
    revision(wlan, WLAN_REV)
    for name in ("qcacld-3.0", "qca-wifi-host-cmn", "fw-api"):
        shutil.copytree(wlan / name, kernel / "drivers/staging" / name)
    path = kernel / "drivers/staging/Makefile"
    path.write_text(path.read_text() + "\nobj-$(CONFIG_QCA_CLD_WLAN) += qcacld-3.0/\n")
    path = kernel / "drivers/staging/Kconfig"
    source = path.read_text()
    anchor = "endif # STAGING"
    if source.count(anchor) != 1 or "qcacld-3.0" in source:
        raise ValueError("Unexpected nabu staging Kconfig")
    path.write_text(source.replace(anchor, 'source "drivers/staging/qcacld-3.0/Kconfig"\n\n' + anchor))

    # The vendor build expects an Android tree path. Use the actual kernel tree.
    for path in audio.rglob("Kbuild"):
        if "4.0" in path.relative_to(audio).parts:
            continue
        source = path.read_text()
        source = re.sub(r"(?m)^(\s*AUDIO_ROOT\s*:=).*?$", r"\1 $(srctree)/techpack/audio", source)
        path.write_text(source)
    path = audio / "config/sm8150auto.conf"
    config = re.sub(r"(?m)^(CONFIG_\w+)=m$", r"\1=y", path.read_text())
    if "CONFIG_MSM_QDSP6_PDR=y" not in config or "CONFIG_SND_SOC_SM8150=y" not in config:
        raise ValueError("Incomplete nabu audio configuration")
    path.write_text(config)
    # Kbuild subdirectories need the same vendor feature header as Android's DLKM build.
    path = audio / "Makefile"
    path.write_text(path.read_text() + "\nsubdir-ccflags-y += -I$(srctree)/techpack/audio/include "
                    "-I$(srctree)/techpack/audio/include/uapi "
                    "-include $(srctree)/techpack/audio/config/sm8150autoconf.h\n")
    print(f"nabu built-in drivers: audio={AUDIO_REV} WLAN={WLAN_REV}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve(strict=True))
