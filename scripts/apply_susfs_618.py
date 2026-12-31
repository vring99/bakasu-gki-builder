"""Apply the pinned WildKernels SUSFS 6.18 port and reject incomplete integration."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

PATCHES = Path(__file__).resolve().parents[1] / "patches/susfs-android17-6.18"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rejected_files(root):
    targets = set()
    for patch in PATCHES.glob("*.patch"):
        targets.update(re.findall(r"(?m)^\+\+\+ b/([^\t\n]+)", patch.read_text()))
    return sorted(root / (target + ".rej") for target in targets
                  if (root / (target + ".rej")).exists())


def apply_patch(root, patch, *, allow_rejects=False):
    with patch.open("rb") as stream:
        result = subprocess.run(
            ["patch", "--batch", "--forward", "-p1"], cwd=root, stdin=stream,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(result.stdout.decode(errors="replace"), end="", flush=True)
    allowed = (0, 1) if allow_rejects else (0,)
    if result.returncode not in allowed:
        raise RuntimeError(f"Patch application failed for {patch.name}")
    return result.returncode


def validate_inputs(root, susfs):
    values = dict(re.findall(r"(?m)^(VERSION|PATCHLEVEL|SUBLEVEL)\s*=\s*(\d+)\s*$",
                             (root / "Makefile").read_text()))
    if values.get("VERSION") != "6" or values.get("PATCHLEVEL") != "18":
        raise ValueError("The SUSFS port requires an actual Linux 6.18 source")
    source = json.loads((PATCHES / "SOURCE.json").read_text())
    actual = subprocess.check_output(
        ["git", "-C", str(susfs), "rev-parse", "HEAD"], text=True).strip()
    if actual != source["susfs_commit"]:
        raise ValueError("SUSFS source does not match the pinned port baseline")
    for entry in source["patches"]:
        if digest(PATCHES / entry["path"]) != entry["sha256"]:
            raise ValueError("A vendored upstream port patch changed")
    if rejected_files(root):
        raise ValueError("The kernel source already contains unresolved patch rejects")
    return source


def apply(root, susfs):
    root, susfs = Path(root).resolve(), Path(susfs).resolve()
    source = validate_inputs(root, susfs)
    base = PATCHES / "50_add_susfs_in_gki-android16-6.12.patch"
    for directory in ("fs", "include/linux"):
        for path in (susfs / "kernel_patches" / directory).iterdir():
            if path.is_file():
                (root / directory / path.name).write_bytes(path.read_bytes())
    # The pinned base predates the RCU comment used as upstream's prototype-hunk context.
    susfs_file = root / "fs/susfs.c"
    text = susfs_file.read_text()
    signature = "void susfs_spoof_avd_allowed_rcu(u32 s_type, u32 t_type, u32 c_type, u32 *avd_allowed)\n"
    comment = "/* callers must be within RCU read-side critical section. */\n"
    if comment + signature not in text:
        if text.count(signature) != 1:
            raise ValueError("Pinned SUSFS RCU helper signature changed")
        susfs_file.write_text(text.replace(signature, comment + signature), newline="\n")
    base_status = apply_patch(root, base, allow_rejects=True)
    rejected = rejected_files(root)
    if base_status and not rejected:
        raise RuntimeError("The base patch failed without inspectable rejects")
    applied = []
    if "__VM_NO_COMPAT" in (root / "fs/proc/task_mmu.c").read_text():
        patch = PATCHES / "6.18_fix_page_compat.patch"
        apply_patch(root, patch)
        applied.append(patch.name)
    for reject in rejected:
        fix = PATCHES / ("6.18_fix_rej_" + reject.name.removesuffix(".rej") + ".patch")
        if not fix.is_file():
            raise RuntimeError(f"The upstream port has no repair for {reject.relative_to(root)}")
        paths = set(re.findall(r"(?m)^\+\+\+ b/([^\t\n]+)", fix.read_text()))
        if paths != {reject.relative_to(root).as_posix().removesuffix(".rej")}:
            raise ValueError("Repair patch and rejected kernel file differ")
        apply_patch(root, fix)
        if reject.is_symlink() or getattr(reject.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("A generated reject file is a reparse point")
        reject.unlink()
        applied.append(fix.name)
    if "INIT_LIST_HEAD(&mnt->mnt_umounting);" in (root / "fs/namespace.c").read_text():
        patch = PATCHES / "6.18_fix_api_deltas.patch"
        apply_patch(root, patch)
        applied.append(patch.name)
    patch = PATCHES / "6.18_fix_nd_flags.patch"
    apply_patch(root, patch)
    applied.append(patch.name)
    if rejected_files(root):
        raise RuntimeError("The SUSFS 6.18 port left unresolved rejects")
    definition = (root / "include/linux/susfs_def.h").read_text()
    if not re.search(r"(?m)^#define ND_FLAGS_LOOKUP_LAST 0x800$", definition):
        raise ValueError("The 6.18 private lookup flag fix is absent")
    namei = (root / "include/linux/namei.h").read_text()
    if re.search(r"(?m)^#define\s+LOOKUP_\w+\s+BIT\(11\)", namei):
        raise ValueError("The SUSFS lookup marker conflicts with a kernel path flag")
    result = {
        "port_repo": source["port_repo"], "port_commit": source["port_commit"],
        "susfs_commit": source["susfs_commit"], "base_patch": digest(base),
        "repair_patches": applied, "unresolved_rejects": 0,
        "nd_flags_lookup_last": "0x800", "source_version": "6.18",
    }
    print("BakaSU SUSFS 6.18 port: " + json.dumps(result, sort_keys=True), flush=True)
    return result


if __name__ == "__main__":
    apply(sys.argv[1], sys.argv[2])
