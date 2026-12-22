#!/bin/bash
# Build packaging/leopard-lang-<version>-1.noarch.rpm, for Fedora, openSUSE
# and other RPM distributions. It holds the same files as the .deb.
#
# Needs rpmbuild (Debian/Ubuntu/Mint: sudo apt install rpm; Fedora: sudo dnf
# install rpm-build). The version comes from pyproject.toml.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"

command -v rpmbuild >/dev/null || {
    echo "build-rpm.sh needs rpmbuild (Debian/Ubuntu/Mint: sudo apt install rpm)" >&2
    exit 1
}

VERSION="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$REPO_ROOT/pyproject.toml")"
[ -n "$VERSION" ] || { echo "No version found in pyproject.toml" >&2; exit 1; }

"$SCRIPT_DIR/stage.sh"

# rpmbuild's scratch folders, outside the source tree (and away from any spaces
# in its path, which rpmbuild does not accept in its own folders).
TOP="$(mktemp -d)"
trap 'rm -rf "$TOP"' EXIT

rpmbuild -bb \
    --define "_topdir $TOP" \
    --define "leopard_version $VERSION" \
    --define "leopard_repo $REPO_ROOT" \
    "$SCRIPT_DIR/rpm/leopard-lang.spec"

RPM="$SCRIPT_DIR/leopard-lang-$VERSION-1.noarch.rpm"
cp "$TOP/RPMS/noarch/leopard-lang-$VERSION-1.noarch.rpm" "$RPM"
echo
echo "Built $RPM"
