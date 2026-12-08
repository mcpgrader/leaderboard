#!/bin/sh
# Install the mcpgrader release pinned in mcpgrader.version into DIR.
#
#   sh scripts/install-mcpgrader.sh "$RUNNER_TEMP/bin"
#
# install.sh is fetched from the pinned tag (not from main) and verifies the release's own
# checksum. On linux x86_64 the installed binary is also compared with the pinned sha256, so a
# replaced release asset is caught.
set -eu

dir="${1:?usage: install-mcpgrader.sh DIR}"
root="$(cd "$(dirname "$0")/.." && pwd)"
tag="$(sed -n 's/^tag=//p' "$root/mcpgrader.version")"
pinned="$(sed -n 's/^binary_sha256_linux_x86_64=//p' "$root/mcpgrader.version")"
[ -n "$tag" ] || { echo "mcpgrader.version has no tag" >&2; exit 1; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
curl -fsSL "https://raw.githubusercontent.com/mcpgrader/mcpgrader/$tag/install.sh" -o "$tmp/install.sh"
sh "$tmp/install.sh" --version "$tag" --dir "$dir"

if [ "$(uname -s)-$(uname -m)" = "Linux-x86_64" ]; then
  actual="$(sha256sum "$dir/mcpgrader" | cut -d' ' -f1)"
  [ "$actual" = "$pinned" ] || { echo "mcpgrader binary sha256 $actual does not match the pin $pinned" >&2; exit 1; }
fi
