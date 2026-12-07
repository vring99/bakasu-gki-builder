import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("nabu_susfs", ROOT / "scripts/prepare_nabu_susfs.py")
SUSFS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SUSFS)


class NabuSusfsTests(unittest.TestCase):
    def test_read_uses_pro_three_argument_abi_only_in_read(self):
        read = ("SYSCALL_DEFINE3(read, unsigned int, fd, char __user *, buf, size_t, count)\n{\n"
                "\tstruct fd f = fdget_pos(fd);\n\tssize_t ret = -EBADF;\n\treturn ret;\n}\n")
        write = read.replace("SYSCALL_DEFINE3(read,", "SYSCALL_DEFINE3(write,")
        patched = SUSFS.native_hooks("fs/read_write.c", read + write)
        self.assertIn("extern int ksu_handle_sys_read(unsigned int, char __user **, size_t *);", patched)
        self.assertEqual(patched.count("ksu_handle_sys_read(fd, &buf, &count);"), 1)
        self.assertTrue(patched.endswith(write))
        self.assertNotIn("CONFIG_KSU_MANUAL_HOOK", patched)

    def test_preexisting_hooks_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "preexisting"):
            SUSFS.native_hooks("fs/read_write.c", "ksu_handle_sys_read(fd);\n")

    def test_missing_native_shape_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "source anchor"):
            SUSFS.native_hooks("fs/read_write.c", "int different_read(void) {}\n")

    def test_unknown_hook_file_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown"):
            SUSFS.native_hooks("unknown.c", "")

    def test_expected_hook_calls_are_not_one_argument_generic_abi(self):
        self.assertEqual(SUSFS.HOOKS["fs/read_write.c"], "ksu_handle_sys_read(fd, &buf, &count);")
        self.assertIn("&fname", SUSFS.HOOKS["fs/open.c"])
        self.assertIn("&fname", SUSFS.HOOKS["fs/stat.c"])


if __name__ == "__main__":
    unittest.main()
