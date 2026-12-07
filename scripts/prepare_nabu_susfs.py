"""Integrate pinned SUSFS 2.4 into nabu with the native Pro 35345 hook ABI."""

import argparse
import hashlib
from pathlib import Path
import subprocess


KERNEL_REV = "71b6effd2dfa8f703dd1ea17acd1323b2fd3cf6c"
REFERENCE_REV = "64fdd124a5c28c2e0d0ff31ffaf870b2074811c4"
PATCH_SHA256 = "e7cfab42e063ab5409345389206091d85e07fb1d0fc720c4d495026e4c5aa659"
GUARD = "CONFIG_KSU_SUSFS"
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
    return f"#ifdef {GUARD}\n{code}\n#endif\n"


def declare(source, anchor, declarations, header=True):
    include = "#include <linux/susfs_def.h>\n" if header else ""
    text = guarded(include + declarations) + "\n" + anchor
    return replace_once(source, anchor, text)


def native_hooks(filename, source):
    if "ksu_handle_" in source:
        raise ValueError(f"{filename}: unexpected preexisting Root hooks")
    if filename == "fs/exec.c":
        anchor = "static int do_execveat_common("
        source = declare(source, anchor,
                         "extern int ksu_handle_execveat(int *, struct filename **, void *, void *, int *);")
        anchor = "\tif (IS_ERR(filename))\n\t\treturn PTR_ERR(filename);\n\n\t/*\n\t * We move the actual failure"
        return replace_once(source, anchor, anchor.replace("\n\t/*", "\n" + guarded("\t" + HOOKS[filename]) + "\n\t/*", 1))
    if filename == "fs/open.c":
        source = declare(source, "SYSCALL_DEFINE3(faccessat,",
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
        return replace_once(source, call, f"#ifdef {GUARD}\n{code}\n#else\n{call}\n#endif")
    if filename == "fs/stat.c":
        source = declare(source, "int vfs_statx_fd(",
                         "extern struct static_key_true ksu_is_init_rc_hook_enabled;\n"
                         "extern void ksu_handle_vfs_fstat(int, loff_t *);\n"
                         "extern int ksu_handle_stat(int *, struct filename **, int *);\n"
                         "extern bool __ksu_is_allow_uid_for_current(uid_t);\n"
                         "extern int filename_lookup(int, struct filename *, unsigned, struct path *, struct path *);")
        anchor = "\t\tfdput(f);\n\t}\n\treturn error;\n}\nEXPORT_SYMBOL(vfs_statx_fd);"
        code = guarded("\t\tif (!error && static_branch_likely(&ksu_is_init_rc_hook_enabled))\n"
                       "\t\t\tksu_handle_vfs_fstat(fd, &stat->size);")
        source = replace_once(source, anchor, code + anchor)
        anchor = "\tunsigned int lookup_flags = LOOKUP_FOLLOW | LOOKUP_AUTOMOUNT;\n"
        source = replace_once(source, anchor, anchor + guarded("\tstruct filename *fname;"))
        call = "\terror = user_path_at(dfd, filename, lookup_flags, &path);"
        code = ("\tfname = getname_flags(filename, lookup_flags, NULL);\n"
                "\tif (!susfs_is_current_proc_no_su() && __ksu_is_allow_uid_for_current(current_uid().val))\n"
                "\t\t" + HOOKS[filename] + "\n"
                "\terror = filename_lookup(dfd, fname, lookup_flags, &path, NULL);")
        return replace_once(source, call, f"#ifdef {GUARD}\n{code}\n#else\n{call}\n#endif")
    if filename == "fs/read_write.c":
        source = declare(source, "SYSCALL_DEFINE3(read,",
                         "extern struct static_key_true ksu_is_init_rc_hook_enabled;\n"
                         "extern int ksu_handle_sys_read(unsigned int, char __user **, size_t *);")
        anchor = ("SYSCALL_DEFINE3(read, unsigned int, fd, char __user *, buf, size_t, count)\n{\n"
                  "\tstruct fd f = fdget_pos(fd);\n\tssize_t ret = -EBADF;\n")
        code = guarded("\tif (static_branch_likely(&ksu_is_init_rc_hook_enabled))\n\t\t" + HOOKS[filename])
        return replace_once(source, anchor, anchor + "\n" + code)
    if filename == "kernel/sys.c":
        source = declare(source, "SYSCALL_DEFINE3(setresuid,",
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
        code = guarded("\tif (static_branch_likely(&ksu_is_input_hook_enabled))\n\t\t" + HOOKS[filename])
        return replace_once(source, anchor, anchor + "\n" + code)
    raise ValueError(f"Unknown hook file: {filename}")


def fdinfo_patch(patch):
    sections = patch.split("diff --git ")
    matches = ["diff --git " + part for part in sections if part.startswith("a/fs/notify/fdinfo.c ")]
    if len(matches) != 1:
        raise ValueError("Missing upstream fdinfo patch")
    result = matches[0]
    old = (' \t\tseq_printf(m, "inotify wd:%x ino:%lx sdev:%x mask:%x ignored_mask:0 ",\n'
           ' \t\t\t   inode_mark->wd, inode->i_ino, inode->i_sb->s_dev,\n'
           ' \t\t\t   inotify_mark_user_mask(mark));\n')
    new = (' \t\t/*\n \t\t * IN_ALL_EVENTS represents all of the mask bits\n'
           ' \t\t * that we expose to userspace.  There is at\n'
           ' \t\t * least one bit (FS_EVENT_ON_CHILD) which is\n'
           ' \t\t * used only internally to the kernel.\n \t\t */\n'
           ' \t\tu32 mask = mark->mask & IN_ALL_EVENTS;\n'
           ' \t\tseq_printf(m, "inotify wd:%x ino:%lx sdev:%x mask:%x ignored_mask:%x ",\n'
           ' \t\t\t   inode_mark->wd, inode->i_ino, inode->i_sb->s_dev,\n'
           ' \t\t\t   mask, mark->ignored_mask);\n')
    result = replace_once(result, old, new)
    # A small helper preserves this pinned kernel's user-visible mask semantics.
    result = result.replace("+\t\t\t\t\t\tinotify_mark_user_mask(mark));",
                            "+\t\t\t\t\t\t(mark->mask & IN_ALL_EVENTS));")
    if "inotify_mark_user_mask" in result:
        raise ValueError("Unadapted newer inotify ABI")
    # nabu declares its original mask here; C labels require a statement first.
    result = replace_once(result, "+orig_flow:\n", "+orig_flow:\n+\t\t;\n")
    return result


def verify(kernel):
    for filename, call in HOOKS.items():
        source = (kernel / filename).read_text(encoding="utf8")
        if source.count(call) != 1 or "CONFIG_KSU_MANUAL_HOOK" in source:
            raise ValueError(f"Missing or conflicting native SUSFS hook: {filename}")
    source = (kernel / "fs/susfs.c").read_text(encoding="utf8")
    for api in ("susfs_add_sus_path", "susfs_add_sus_type", "susfs_add_sus_avd_allowed_by_type", "susfs_init"):
        if api + "(" not in source:
            raise ValueError(f"Missing SUSFS API: {api}")
    if '#define SUSFS_VERSION "v2.4.0"' not in (kernel / "include/linux/susfs.h").read_text():
        raise ValueError("Unexpected SUSFS version")
    for filename, marker in (("kernel/sys.c", "CONFIG_KSU_SUSFS_SPOOF_UNAME"),
                             ("fs/stat.c", "susfs_sus_kstat_spoof_generic_fillattr")):
        if marker not in (kernel / filename).read_text():
            raise ValueError(f"Core SUSFS patch was lost: {filename}")
    print("NABU_SUSFS_NATIVE_ABI=PASS version=v2.4.0 Pro=35345")


def prepare(kernel, reference):
    for path, expected in ((kernel, KERNEL_REV), (reference, REFERENCE_REV)):
        actual = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
        if actual != expected:
            raise ValueError(f"Unexpected source identity: {path}")
    raw = (reference / "Patches/Patch/susfs_patch_to_4.14.patch").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != PATCH_SHA256:
        raise ValueError("Unexpected SUSFS reference patch")
    # Check all native hook shapes before applying any reference patch.
    for name in HOOKS:
        native_hooks(name, (kernel / name).read_text(encoding="utf8"))
    patch_text = raw.decode("utf8")
    command = ["git", "-C", str(kernel), "apply", "--ignore-space-change", "--ignore-whitespace"]
    subprocess.run([*command, "--check", "--exclude=fs/notify/fdinfo.c", "-"], input=raw, check=True)
    adapted_fdinfo = fdinfo_patch(patch_text).encode()
    subprocess.run([*command, "--check", "--recount", "-"], input=adapted_fdinfo, check=True)
    subprocess.run([*command, "--exclude=fs/notify/fdinfo.c", "-"], input=raw, check=True)
    subprocess.run([*command, "--recount", "-"], input=adapted_fdinfo, check=True)
    for filename in HOOKS:
        # Rebase hooks on the patched file, preserving core stat/uname changes.
        source = native_hooks(filename, (kernel / filename).read_text(encoding="utf8"))
        (kernel / filename).write_bytes(source.encode("utf8"))
    path = kernel / "fs/namei.c"
    source = path.read_text(encoding="utf8")
    source = replace_once(source, "static int filename_lookup(int dfd, struct filename *name, unsigned flags,",
                          "int filename_lookup(int dfd, struct filename *name, unsigned flags,")
    path.write_bytes(source.encode())
    verify(kernel)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("reference", nargs="?", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        verify(args.kernel)
    elif args.reference:
        prepare(args.kernel.resolve(strict=True), args.reference.resolve(strict=True))
    else:
        parser.error("Reference source is required when applying")
