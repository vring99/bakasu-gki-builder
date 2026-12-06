"""Restore the standard BPF command numbers for nabu's Android 13 userspace."""

import argparse
from pathlib import Path
import re


VENDOR_COMMAND = "BPF_GET_COMM_HASH"
VENDOR_ID = 0x10000


def command_ids(header):
    body = re.search(r"^enum bpf_cmd \{\n(.*?)^\};", header, re.M | re.S).group(1)
    number = -1
    result = {}
    for entry in body.strip().rstrip(",").split(","):
        name, explicit, value = entry.strip().partition(" = ")
        number = int(value, 0) if explicit else number + 1
        if not re.fullmatch(r"BPF_[A-Z0-9_]+", name) or name in result:
            raise ValueError(f"Unexpected BPF command entry: {entry!r}")
        result[name] = number
    return result


def verify(header, tools_header):
    commands = command_ids(header)
    tools_commands = command_ids(tools_header)
    if tools_commands.get("BPF_OBJ_GET_INFO_BY_FD") != 15:
        raise ValueError("Unexpected BPF ABI in nabu's userspace tools header")
    standard_commands = {name: number for name, number in commands.items() if name != VENDOR_COMMAND}
    if (standard_commands != tools_commands or commands.get(VENDOR_COMMAND) != VENDOR_ID
            or VENDOR_ID in tools_commands.values()):
        raise ValueError(f"nabu BPF ABI mismatch: BPF_OBJ_GET_INFO_BY_FD is "
                         f"{commands.get('BPF_OBJ_GET_INFO_BY_FD')}, expected 15")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = args.kernel / "include/uapi/linux/bpf.h"
    original = header = path.read_bytes().decode("utf-8")
    tools_header = (args.kernel / "tools/include/uapi/linux/bpf.h").read_text(encoding="utf-8")
    old = f"\t{VENDOR_COMMAND},\n"
    end = "\tBPF_OBJ_GET_INFO_BY_FD,\n};"
    if not args.check and header.count(old) == 1 and header.count(end) == 1:
        header = header.replace(old, "", 1).replace(
            end, f"\tBPF_OBJ_GET_INFO_BY_FD,\n\t{VENDOR_COMMAND} = {VENDOR_ID:#x},\n}};", 1
        )
    verify(header, tools_header)
    if header != original:
        path.write_bytes(header.encode("utf-8"))
    print("nabu BPF ABI: standard commands match the tools header; OBJ_GET_INFO_BY_FD=15")


if __name__ == "__main__":
    main()
