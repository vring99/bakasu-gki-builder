#!/usr/bin/env bash
set -euo pipefail

pin=${1:?Original nabu firmware commit required}
destination=${2:?Destination directory required}
[[ $pin =~ ^[0-9a-f]{40}$ ]] || exit 2
[[ ! -e $destination && -n ${BAKASU_DEPLOY_KEY:-} ]] || exit 2
umask 077
auth_dir=$(mktemp -d "${RUNNER_TEMP:-/tmp}/nabu-firmware-ssh.XXXXXXXX")
trap 'rm -f -- "$auth_dir/key" "$auth_dir/known_hosts"; rmdir -- "$auth_dir"' EXIT
printf '%s\n' "$BAKASU_DEPLOY_KEY" > "$auth_dir/key"
unset BAKASU_DEPLOY_KEY
printf '%s\n' 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' > "$auth_dir/known_hosts"
printf -v GIT_SSH_COMMAND 'ssh -F /dev/null -o BatchMode=yes -o IdentityAgent=none -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile=%q -i %q' \
    "$auth_dir/known_hosts" "$auth_dir/key"
export GIT_SSH_COMMAND GIT_TERMINAL_PROMPT=0
git init -q "$destination"
git -C "$destination" remote add origin git@github.com:vring99/BakaSU.git
git -C "$destination" sparse-checkout set --no-cone '/device-firmware/nabu/*'
git -C "$destination" -c protocol.version=2 fetch --depth=1 --filter=blob:none origin "$pin"
git -C "$destination" checkout --detach FETCH_HEAD
test "$(git -C "$destination" rev-parse HEAD)" = "$pin"
python3 - "$destination/device-firmware/nabu" <<'PY'
import hashlib
import json
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
manifest = json.loads((root / "extraction-receipt.json").read_text())
assert len(manifest) == 8
for entry in manifest:
    assert re.fullmatch(r"novatek_[A-Za-z0-9_]+\.bin", entry["name"])
    data = (root / entry["name"]).read_bytes()
    assert len(data) == entry["bytes"] == 196608
    assert hashlib.sha256(data).hexdigest() == entry["sha256"]
print("Original nabu touch firmware: all 8 files verified")
PY
