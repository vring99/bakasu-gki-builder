import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "prepare_nabu_bpf_abi.py"
SPEC = importlib.util.spec_from_file_location("nabu_bpf_abi", SCRIPT)
ABI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ABI)
COMMANDS = [
    "BPF_MAP_CREATE", "BPF_MAP_LOOKUP_ELEM", "BPF_MAP_UPDATE_ELEM", "BPF_MAP_DELETE_ELEM",
    "BPF_MAP_GET_NEXT_KEY", "BPF_PROG_LOAD", "BPF_OBJ_PIN", "BPF_OBJ_GET", "BPF_PROG_ATTACH",
    "BPF_PROG_DETACH", "BPF_PROG_TEST_RUN", "BPF_PROG_GET_NEXT_ID", "BPF_MAP_GET_NEXT_ID",
    "BPF_PROG_GET_FD_BY_ID", "BPF_MAP_GET_FD_BY_ID", "BPF_OBJ_GET_INFO_BY_FD",
]
STANDARD = "enum bpf_cmd {\n" + "".join(f"\t{name},\n" for name in COMMANDS) + "};\n"
ORIGINAL = STANDARD.replace("\tBPF_PROG_TEST_RUN,", "\tBPF_GET_COMM_HASH,\n\tBPF_PROG_TEST_RUN,")


class NabuBpfAbiTests(unittest.TestCase):
    def test_original_header_reproduces_shifted_query_number(self):
        self.assertEqual(ABI.command_ids(ORIGINAL)["BPF_OBJ_GET_INFO_BY_FD"], 16)
        with self.assertRaisesRegex(ValueError, "expected 15"):
            ABI.verify(ORIGINAL, STANDARD)

    def test_fixed_header_preserves_all_standard_commands(self):
        fixed = STANDARD.replace("\n};", "\n\tBPF_GET_COMM_HASH = 0x10000,\n};")
        ABI.verify(fixed, STANDARD)
        for number, command in enumerate(COMMANDS):
            self.assertEqual(ABI.command_ids(fixed)[command], number)

    def test_patch_and_read_only_check_and_idempotence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            header = root / "include/uapi/linux/bpf.h"
            tools = root / "tools/include/uapi/linux/bpf.h"
            for path, source in ((header, ORIGINAL), (tools, STANDARD)):
                path.parent.mkdir(parents=True)
                path.write_bytes(source.encode())
            check = subprocess.run([sys.executable, str(SCRIPT), "--check", str(root)], capture_output=True)
            self.assertNotEqual(check.returncode, 0)
            self.assertEqual(header.read_bytes(), ORIGINAL.encode())
            subprocess.run([sys.executable, str(SCRIPT), str(root)], check=True, capture_output=True)
            patched = header.read_bytes()
            subprocess.run([sys.executable, str(SCRIPT), "--check", str(root)], check=True, capture_output=True)
            subprocess.run([sys.executable, str(SCRIPT), str(root)], check=True, capture_output=True)
            self.assertEqual(header.read_bytes(), patched)
            self.assertEqual(tools.read_bytes(), STANDARD.encode())

    def test_unexpected_tools_abi_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unexpected BPF ABI"):
            ABI.verify(ORIGINAL, ORIGINAL)


if __name__ == "__main__":
    unittest.main()
