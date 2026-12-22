#!/bin/bash
# Build dist/linux/LeopardIDE-<version>-<arch>.AppImage: the Leopard IDE as one
# file that runs on a Linux without installing anything -- no Python, no PyQt6.
#
# It wraps the standalone build made by build_ide.py (PyInstaller), so it needs
# what that needs: pip install -e ".[gui,build]". Like the Windows build, it is
# the IDE only; the `leopard` command comes with the .deb, the .rpm or pip.
#
# An AppImage runs on distributions as old as the one it was built on, and
# newer ones -- not older. Build it on the oldest Linux you mean to support.
# The script prints the glibc version the result needs.
#
# appimagetool is downloaded once into build/linux/tools/, and it in turn
# downloads the small program that goes at the front of every AppImage, so the
# build needs the network. To use a copy of appimagetool of your own, set
# APPIMAGETOOL to its path.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
APPIMAGETOOL_VERSION="1.9.1"

ARCH="$(uname -m)"   # x86_64 or aarch64
VERSION="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$REPO_ROOT/pyproject.toml")"
[ -n "$VERSION" ] || { echo "No version found in pyproject.toml" >&2; exit 1; }

BUNDLE="$REPO_ROOT/dist/linux/LeopardIDE"
APPDIR="$REPO_ROOT/build/linux/LeopardIDE.AppDir"
TOOLS="$REPO_ROOT/build/linux/tools"
OUTPUT="$REPO_ROOT/dist/linux/LeopardIDE-$VERSION-$ARCH.AppImage"

# 1. The standalone IDE. build_ide.py empties build/linux first, so a copy of
# appimagetool downloaded earlier is kept aside while it runs.
KEEP=""
if [ -d "$TOOLS" ]; then
    KEEP="$(mktemp -d)"
    mv "$TOOLS" "$KEEP/tools"
fi
python3 "$REPO_ROOT/build_ide.py"
if [ -n "$KEEP" ]; then
    mkdir -p "$(dirname "$TOOLS")"
    mv "$KEEP/tools" "$TOOLS"
    rmdir "$KEEP"
fi
[ -x "$BUNDLE/LeopardIDE" ] || { echo "build_ide.py did not produce $BUNDLE/LeopardIDE" >&2; exit 1; }

# 2. The AppDir: the bundle, with a launcher, a desktop entry and an icon.
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps"
cp -a "$BUNDLE" "$APPDIR/usr/lib/leopard-ide"

cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/leopard-ide/LeopardIDE" "$@"
APPRUN
chmod 755 "$APPDIR/AppRun"

# The installed package's desktop entry, started through AppRun instead of /usr/bin.
sed 's|^Exec=.*|Exec=LeopardIDE|' \
    "$SCRIPT_DIR/deb/usr/share/applications/leopard-ide.desktop" > "$APPDIR/leopard-ide.desktop"
cp "$APPDIR/leopard-ide.desktop" "$APPDIR/usr/share/applications/"
ICON="$SCRIPT_DIR/deb/usr/share/icons/hicolor/scalable/apps/leopard.svg"
cp "$ICON" "$APPDIR/leopard.svg"
cp "$ICON" "$APPDIR/usr/share/icons/hicolor/scalable/apps/"
ln -s leopard.svg "$APPDIR/.DirIcon"

# The oldest glibc the result runs on: the newest one any bundled file asks for.
GLIBC=""
if command -v objdump >/dev/null; then
    GLIBC="$(find "$APPDIR/usr/lib/leopard-ide" -type f \( -name '*.so*' -o -name LeopardIDE \) \
        -exec objdump -T {} + 2>/dev/null \
        | grep -o 'GLIBC_[0-9][0-9.]*' | sed 's/GLIBC_//' | sort -uV | tail -1)"
fi

# 3. appimagetool
TOOL="${APPIMAGETOOL:-$TOOLS/appimagetool-$APPIMAGETOOL_VERSION-$ARCH.AppImage}"
if [ ! -x "$TOOL" ]; then
    echo "Downloading appimagetool $APPIMAGETOOL_VERSION ..."
    mkdir -p "$TOOLS"
    curl -fL --retry 3 -o "$TOOL.part" \
        "https://github.com/AppImage/appimagetool/releases/download/$APPIMAGETOOL_VERSION/appimagetool-$ARCH.AppImage"
    chmod 755 "$TOOL.part"
    mv "$TOOL.part" "$TOOL"
fi

# 4. Pack. --appimage-extract-and-run: appimagetool is an AppImage itself, and
# this way it runs on a build computer without FUSE.
rm -f "$OUTPUT"
ARCH="$ARCH" VERSION="$VERSION" "$TOOL" --appimage-extract-and-run "$APPDIR" "$OUTPUT"
[ -f "$OUTPUT" ] || { echo "appimagetool did not produce $OUTPUT" >&2; exit 1; }
chmod 755 "$OUTPUT"

echo
if [ -n "$GLIBC" ]; then
    echo "Needs glibc $GLIBC or newer (this computer has $(getconf GNU_LIBC_VERSION | cut -d' ' -f2))."
fi
echo "Built $OUTPUT"
