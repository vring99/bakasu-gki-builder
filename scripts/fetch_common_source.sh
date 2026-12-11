#!/usr/bin/env bash
set -euo pipefail

repo=${1:?kernel repository required}
ref=${2:?exact source ref required}
dest=${3:?new destination required}
archive="${dest}.tar.gz"

if [[ -e "$dest" || -e "$archive" || -L "$dest" || -L "$archive" ]]; then
  echo "::error::Source destination must not already exist: $dest" >&2
  exit 1
fi
if [[ ! "$ref" =~ ^refs/(heads|tags)/[^[:space:]]+$ ]]; then
  echo "::error::Expected an explicit source branch or tag" >&2
  exit 1
fi

remote=$(git ls-remote --exit-code "$repo" "$ref" "${ref}^{}")
resolved=""
peeled=""
while read -r sha name; do
  [[ "$name" != "$ref" ]] || resolved=$sha
  [[ "$name" != "${ref}^{}" ]] || peeled=$sha
done <<< "$remote"
resolved=${peeled:-$resolved}
if [[ ! "$resolved" =~ ^[0-9a-f]{40}$ ]]; then
  echo "::error::Cannot resolve exact kernel source ref: $ref" >&2
  exit 1
fi
echo "Kernel common source resolved: $ref $resolved"
trap 'rm -f -- "$archive"' EXIT

# Fetch by the resolved commit, not a moving branch or a cached ref error page.
if curl --fail --location --retry 3 --retry-delay 3 --connect-timeout 30 \
    --write-out 'Kernel source HTTP %{http_code}, bytes %{size_download}\n' \
    "${repo}/+archive/${resolved}.tar.gz" -o "$archive" &&
    gzip -t "$archive"; then
  mkdir -p "$dest"
  tar -xzf "$archive" -C "$dest"
  echo "Kernel common source archive verified: $resolved"
else
  echo "::warning::Invalid/unavailable Gitiles archive; fetch the same source ref with Git"
  git init -q "$dest"
  git -C "$dest" remote add origin "$repo"
  git -C "$dest" fetch --no-tags --depth=1 origin "$ref"
  actual=$(git -C "$dest" rev-parse 'FETCH_HEAD^{commit}')
  if [[ "$actual" != "$resolved" ]]; then
    echo "::error::Kernel source ref changed: expected $resolved, got $actual" >&2
    exit 1
  fi
  git -C "$dest" checkout -q --detach FETCH_HEAD
  echo "Kernel common source Git fallback verified: $actual"
  # Match the original archive checkout layout, without local Git version suffixes.
  rm -rf -- "$dest/.git"
fi
