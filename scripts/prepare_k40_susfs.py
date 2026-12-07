"""Migrate the pinned alioth 4.19.325 tree to native Pro 35345 / SUSFS 2.4."""

import argparse
import hashlib
from pathlib import Path
import subprocess


KERNEL_REV = "3ebb63388f1c84d894a719411b51c131b64c729b"
REFERENCE_REV = "64fdd124a5c28c2e0d0ff31ffaf870b2074811c4"
PATCH_SHA256 = "0b0b1f5ce1b4a9ea2fb801e619a13ebc4097f1d42deed7205376b74040bc47fd"
LEGACY_PATCHES = (
    ("susfs157-update.patch", "f190515cc666c20fa303cb471c09cc0b8cd149e77271aa092a8454b77aad1390"),
    ("susfs-mount-id.patch", "cf9295f4483533b4b8b93d12ec0b645d915ed5a4cb3b1761dc23040c7c8cba13"),
    ("susfs-original.patch", "f285172a24203bb4b4178a9503c9f81c6d44498c99e0c726ff8a8a47262babed"),
)
LEGACY_BLOCKS = {"fs/exec.c": 3, "fs/open.c": 2, "fs/stat.c": 3,
                 "fs/read_write.c": 2, "drivers/input/input.c": 2,
                 "kernel/sys.c": 0, "kernel/reboot.c": 0}
HOOKS = {
    "fs/exec.c": "ksu_handle_execveat(&fd, &filename, &argv, &envp, &flags);",
    "fs/open.c": "ksu_handle_faccessat(&dfd, &fname, &mode, NULL);",
    "fs/stat.c": "ksu_handle_stat(&dfd, &fname, &flags);",
    "fs/read_write.c": "ksu_handle_sys_read(fd, &buf, &count);",
    "kernel/sys.c": "ksu_handle_setresuid(ruid, euid, suid);",
    "kernel/reboot.c": "ksu_handle_sys_reboot(magic1, magic2, cmd, &arg);",
    "drivers/input/input.c": "ksu_handle_input_handle_event(&type, &code, &value);",
}


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one source anchor: {old[:100]!r}")
    return source.replace(old, new, 1)


def guarded(code):
    return "#ifdef CONFIG_KSU_SUSFS\n" + code + "\n#endif\n"


def declare(source, anchor, declarations):
    return replace_once(source, anchor,
                        guarded("#include <linux/susfs_def.h>\n" + declarations) + "\n" + anchor)


def strip_legacy_hooks(filename, source):
    lines = source.splitlines(keepends=True)
    result, blocks, index = [], 0, 0
    while index < len(lines):
        if lines[index].strip() != "#ifdef CONFIG_KSU":
            result.append(lines[index])
            index += 1
            continue
        end = index + 1
        while end < len(lines) and lines[end].strip() != "#endif":
            if lines[end].lstrip().startswith("#"):
                raise ValueError(f"Unexpected nested legacy hook: {filename}")
            end += 1
        if end == len(lines) or "ksu_" not in "".join(lines[index:end]):
            raise ValueError(f"Unexpected legacy hook block: {filename}")
        blocks += 1
        index = end + 1
    clean = "".join(result)
    if blocks != LEGACY_BLOCKS[filename] or "ksu_handle_" in clean:
        raise ValueError(f"Legacy Root hooks drifted: {filename}, blocks={blocks}")
    return clean


def native_hooks(filename, source):
    if "ksu_handle_" in source:
        raise ValueError(f"Preexisting Root hooks: {filename}")
    if filename == "fs/exec.c":
        source = declare(source, "static int do_execveat_common(",
                         "extern int ksu_handle_execveat(int *, struct filename **, void *, void *, int *);")
        anchor = "\treturn __do_execve_file(fd, filename, argv, envp, flags, NULL);"
        return replace_once(source, anchor, guarded("\t" + HOOKS[filename]) + anchor)
    if filename == "fs/open.c":
        source = declare(source, "long do_faccessat(",
                         "extern int ksu_handle_faccessat(int *, struct filename **, int *, int *);\n"
                         "extern bool __ksu_is_allow_uid_for_current(uid_t);\n"
                         "extern int filename_lookup(int, struct filename *, unsigned, struct path *, struct path *);")
        anchor = "\tstruct vfsmount *mnt;\n\tint res;\n\tunsigned int lookup_flags = LOOKUP_FOLLOW;\n"
        source = replace_once(source, anchor, anchor + guarded("\tstruct filename *fname;"))
        call = "\tres = user_path_at(dfd, filename, lookup_flags, &path);"
        code = ("\tfname = getname_flags(filename, lookup_flags, NULL);\n"
                "\tif (!susfs_is_current_proc_no_su() && __ksu_is_allow_uid_for_current(current_uid().val))\n"
                "\t\t" + HOOKS[filename] + "\n"
                "\tres = filename_lookup(dfd, fname, lookup_flags, &path, NULL);")
        return replace_once(source, call, "#ifdef CONFIG_KSU_SUSFS\n" + code + "\n#else\n" + call + "\n#endif")
    if filename == "fs/stat.c":
        source = declare(source, "int vfs_statx_fd(",
                         "extern struct static_key_true ksu_is_init_rc_hook_enabled;\n"
                         "extern void ksu_handle_vfs_fstat(int, loff_t *);\n"
                         "extern int ksu_handle_stat(int *, struct filename **, int *);\n"
                         "extern bool __ksu_is_allow_uid_for_current(uid_t);\n"
                         "extern int filename_lookup(int, struct filename *, unsigned, struct path *, struct path *);")
        anchor = "\t\tfdput(f);\n\t}\n\treturn error;\n}\nEXPORT_SYMBOL(vfs_statx_fd);"
        source = replace_once(source, anchor,
                              guarded("\t\tif (!error && static_branch_likely(&ksu_is_init_rc_hook_enabled))\n"
                                      "\t\t\tksu_handle_vfs_fstat(fd, &stat->size);") + anchor)
        anchor = "\tunsigned int lookup_flags = LOOKUP_FOLLOW | LOOKUP_AUTOMOUNT;\n"
        source = replace_once(source, anchor, anchor + guarded("\tstruct filename *fname;"))
        call = "\terror = user_path_at(dfd, filename, lookup_flags, &path);"
        code = ("\tfname = getname_flags(filename, lookup_flags, NULL);\n"
                "\tif (!susfs_is_current_proc_no_su() && __ksu_is_allow_uid_for_current(current_uid().val))\n"
                "\t\t" + HOOKS[filename] + "\n"
                "\terror = filename_lookup(dfd, fname, lookup_flags, &path, NULL);")
        return replace_once(source, call, "#ifdef CONFIG_KSU_SUSFS\n" + code + "\n#else\n" + call + "\n#endif")
    if filename == "fs/read_write.c":
        source = declare(source, "SYSCALL_DEFINE3(read,",
                         "extern struct static_key_true ksu_is_init_rc_hook_enabled;\n"
                         "extern int ksu_handle_sys_read(unsigned int, char __user **, size_t *);")
        anchor = ("SYSCALL_DEFINE3(read, unsigned int, fd, char __user *, buf, size_t, count)\n{\n")
        return replace_once(source, anchor, anchor + guarded(
            "\tif (static_branch_likely(&ksu_is_init_rc_hook_enabled))\n\t\t" + HOOKS[filename]))
    if filename == "kernel/sys.c":
        source = declare(source, "long __sys_setresuid(",
                         "extern int ksu_handle_setresuid(uid_t, uid_t, uid_t);")
        anchor = "\tksuid = make_kuid(ns, suid);\n"
        return replace_once(source, anchor, anchor + "\n" + guarded("\t" + HOOKS[filename]))
    if filename == "kernel/reboot.c":
        source = declare(source, "SYSCALL_DEFINE4(reboot,",
                         "extern int ksu_handle_sys_reboot(int, int, unsigned int, void __user **);")
        anchor = "\t/* We only trust the superuser with rebooting the system. */"
        return replace_once(source, anchor, guarded("\t" + HOOKS[filename]) + "\n" + anchor)
    if filename == "drivers/input/input.c":
        source = declare(source, "static void input_handle_event(",
                         "extern struct static_key_true ksu_is_input_hook_enabled;\n"
                         "extern int ksu_handle_input_handle_event(unsigned int *, unsigned int *, int *);")
        anchor = "\tint disposition = input_get_disposition(dev, type, code, &value);\n"
        return replace_once(source, anchor, anchor + "\n" + guarded(
            "\tif (static_branch_likely(&ksu_is_input_hook_enabled))\n\t\t" + HOOKS[filename]))
    raise ValueError(f"Unknown hook file: {filename}")


def verify(kernel):
    for filename, call in HOOKS.items():
        source = (kernel / filename).read_text(encoding="utf8")
        if source.count(call) != 1 or "CONFIG_KSU_MANUAL_HOOK" in source:
            raise ValueError(f"Missing or conflicting native SUSFS hook: {filename}")
        function = call.split("(", 1)[0]
        if source.index("extern int " + function) > source.index(call):
            raise ValueError(f"Native hook declaration follows its caller: {filename}")
        for stale in ("ksu_execveat_hook", "ksu_vfs_read_hook", "ksu_input_hook", "(int *)AT_FDCWD"):
            if stale in source:
                raise ValueError(f"Stale legacy hook: {filename}: {stale}")
    source = (kernel / "fs/susfs.c").read_text(encoding="utf8")
    for api in ("susfs_add_sus_path", "susfs_add_sus_type", "susfs_add_sus_avd_allowed_by_type", "susfs_init"):
        if api + "(" not in source:
            raise ValueError(f"Missing SUSFS API: {api}")
    if '#define SUSFS_VERSION "v2.4.0"' not in (kernel / "include/linux/susfs.h").read_text():
        raise ValueError("Unexpected SUSFS version")
    if "static int filename_lookup(" in (kernel / "fs/namei.c").read_text():
        raise ValueError("Native filename API is still private")
    print("K40_SUSFS_NATIVE_ABI=PASS version=v2.4.0 Pro=35345")


def prepare(kernel, reference, legacy):
    for path, expected in ((kernel, KERNEL_REV), (reference, REFERENCE_REV)):
        actual = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
        if actual != expected:
            raise ValueError(f"Unexpected source identity: {path}")
    if (kernel / "include/linux/susfs.h").is_file() and '"v2.4.0"' in (kernel / "include/linux/susfs.h").read_text():
        verify(kernel)
        return
    patches = []
    for filename, expected in LEGACY_PATCHES:
        raw = (legacy / filename).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Unexpected legacy patch: {filename}")
        patches.append(raw)
    raw = (reference / "Patches/Patch/susfs_patch_to_4.19.patch").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != PATCH_SHA256:
        raise ValueError("Unexpected SUSFS reference patch")
    # Establish all seven native hook shapes before modifying the build tree.
    for name in HOOKS:
        clean = strip_legacy_hooks(name, (kernel / name).read_text(encoding="utf8"))
        native_hooks(name, clean)
    command = ["git", "-C", str(kernel), "apply", "--ignore-space-change", "--ignore-whitespace"]
    for index, patch in enumerate(patches):
        options = ["--reverse"]
        if index == 2:
            options += ["--exclude=" + name for name in
                        ("*.orig", ".gitmodules", "KernelSU-Next", "drivers/kernelsu", "drivers/Kconfig", "drivers/Makefile")]
        subprocess.run([*command, *options, "--check", "-"], input=patch, check=True)
        subprocess.run([*command, *options, "-"], input=patch, check=True)
    subprocess.run([*command, "--check", "-"], input=raw, check=True)
    subprocess.run([*command, "-"], input=raw, check=True)
    for filename in HOOKS:
        source = strip_legacy_hooks(filename, (kernel / filename).read_text(encoding="utf8"))
        (kernel / filename).write_bytes(native_hooks(filename, source).encode())
    path = kernel / "fs/namei.c"
    source = replace_once(path.read_text(encoding="utf8"),
                          "static int filename_lookup(int dfd, struct filename *name, unsigned flags,",
                          "int filename_lookup(int dfd, struct filename *name, unsigned flags,")
    path.write_bytes(source.encode())
    verify(kernel)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("reference", nargs="?", type=Path)
    parser.add_argument("--legacy-patches", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        verify(args.kernel)
    elif args.reference and args.legacy_patches:
        prepare(args.kernel.resolve(strict=True), args.reference.resolve(strict=True), args.legacy_patches.resolve(strict=True))
    else:
        parser.error("Reference and --legacy-patches are required when applying")
