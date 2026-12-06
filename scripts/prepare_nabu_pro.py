"""Integrate the existing Pro manual hooks into the pinned nabu source."""

from pathlib import Path
import subprocess
import sys


KERNEL_REV = "71b6effd2dfa8f703dd1ea17acd1323b2fd3cf6c"
GUARD = "CONFIG_KSU_MANUAL_HOOK"


def insert(source, anchor, addition):
    if source.count(anchor) != 1:
        raise ValueError(f"Expected one nabu source anchor: {anchor!r}")
    return source.replace(anchor, addition + anchor, 1)


def hook(source, declaration_anchor, declaration, call_anchor, call):
    source = insert(source, declaration_anchor, f"#ifdef {GUARD}\nextern {declaration};\n#endif\n\n")
    return insert(source, call_anchor, f"#ifdef {GUARD}\n{call}\n#endif\n")


def edits(root):
    specs = {
        "fs/exec.c": [
            (
                "static int do_execveat_common(",
                "int ksu_handle_execveat(int *, struct filename **, void *, void *, int *)",
                "\tif (IS_ERR(filename))\n\t\treturn PTR_ERR(filename);\n\n\t/*\n"
                "\t * We move the actual failure",
                "\tksu_handle_execveat(&fd, &filename, &argv, &envp, &flags);",
            ),
        ],
        "fs/open.c": [
            (
                "/*\n * access() needs to use the real uid/gid,",
                "int ksu_handle_faccessat(int *, const char __user **, int *, int *)",
                "\tif (mode & ~S_IRWXO)\t/* where's F_OK, X_OK, W_OK, R_OK? */",
                "\tksu_handle_faccessat(&dfd, &filename, &mode, NULL);",
            ),
        ],
        "fs/stat.c": [
            (
                "int vfs_statx(",
                "int ksu_handle_stat(int *, const char __user **, int *)",
                "\tif ((flags & ~(AT_SYMLINK_NOFOLLOW | AT_NO_AUTOMOUNT |",
                "\tksu_handle_stat(&dfd, &filename, &flags);",
            ),
            (
                "SYSCALL_DEFINE2(newfstat, unsigned int, fd, struct stat __user *, statbuf)\n",
                "void ksu_handle_newfstat_ret(unsigned int *, struct stat __user **)",
                "\t\terror = cp_new_stat(&stat, statbuf);\n\n\treturn error;\n}\n\n"
                "SYSCALL_DEFINE4(readlinkat,",
                "",
            ),
            (
                "SYSCALL_DEFINE2(fstat64, unsigned long, fd, struct stat64 __user *, statbuf)\n",
                "void ksu_handle_fstat64_ret(unsigned long *, struct stat64 __user **)",
                "\t\terror = cp_new_stat64(&stat, statbuf);\n\n\treturn error;\n}\n\n"
                "SYSCALL_DEFINE4(fstatat64,",
                "",
            ),
        ],
        "kernel/reboot.c": [
            (
                "SYSCALL_DEFINE4(reboot,",
                "int ksu_handle_sys_reboot(int, int, unsigned int, void __user **)",
                "\t/* We only trust the superuser with rebooting the system. */",
                "\tksu_handle_sys_reboot(magic1, magic2, cmd, &arg);",
            ),
        ],
    }
    result = {}
    for filename, patches in specs.items():
        path = root / filename
        source = path.read_bytes().decode("utf-8")
        if "ksu_handle_" in source:
            raise ValueError(f"{filename}: unexpected preexisting hook")
        for decl_anchor, declaration, anchor, call in patches:
            if call:
                source = hook(source, decl_anchor, declaration, anchor, call)
            else:
                stat_hook = declaration.split("(", 1)[0].split()[1]
                source = insert(source, decl_anchor, f"#ifdef {GUARD}\nextern {declaration};\n#endif\n\n")
                modified = anchor.replace("\treturn error;", f"#ifdef {GUARD}\n\tif (!error)\n"
                                          f"\t\t{stat_hook}(&fd, &statbuf);\n#endif\n\treturn error;", 1)
                if source.count(anchor) != 1:
                    raise ValueError(f"{filename}: unexpected fstat return site")
                source = source.replace(anchor, modified, 1)
        result[path] = source.encode("utf-8")
    return result


if __name__ == "__main__":
    kernel = Path(sys.argv[1]).resolve(strict=True)
    revision = subprocess.check_output(["git", "-C", str(kernel), "rev-parse", "HEAD"], text=True).strip()
    if revision != KERNEL_REV:
        sys.exit("Refusing to modify an unrecognized nabu source revision")
    for path, content in edits(kernel).items():
        path.write_bytes(content)
