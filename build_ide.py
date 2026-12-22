"""
build_ide.py — Leopard IDE packaging helper
=============================================
Calls PyInstaller to produce a self-contained Leopard IDE for the OS it is run
on, bundling leopard-icon.svg and user-docs/ alongside the leopard_ide and
leopard_lang packages under src/.

PyInstaller cannot cross-compile: run this on each OS you want a build for.
Every OS builds into folders of its own, so one source tree (shared between
computers, say) can hold all three builds at once without one wiping another:

    OS        result                                    scratch files
    Linux     dist/linux/LeopardIDE/LeopardIDE          build/linux/
    macOS     dist/macos/LeopardIDE.app                 build/macos/
    Windows   dist/windows/LeopardIDE/LeopardIDE.exe    build/windows/

The result is the whole folder (or .app), not just the program file inside it.

This is a separate, optional distribution path from the Debian package
(packaging/stage.sh + dpkg-deb, see packaging/README.md). Most users on
Linux Mint should just use the .deb; this is for Windows, macOS, or a Linux
without apt.

Which Python builds it
----------------------
PyInstaller and PyQt6 must be installed for the Python that runs this script
(pip install -e ".[gui,build]"). A virtual environment only works on the OS
that made it, so if the project has one for this OS the script switches to it
by itself — it looks for .venv-linux / .venv-macos / .venv-windows first, then
.venv and venv — and ignores one made on another computer.

Usage:
    python build_ide.py               # python3 on Linux/macOS
    python build_ide.py --universal2  # macOS only: one app for Intel and Apple
                                      # silicon (needs a universal2 Python)
"""

from __future__ import annotations

import argparse
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import time

APP_NAME   = "LeopardIDE"
BUNDLE_ID  = "com.leopard-lang.ide"  # macOS only
SCRIPT_DIR = pathlib.Path(__file__).parent.resolve()
SRC_DIR    = SCRIPT_DIR / "src"
ENTRY_POINT = SRC_DIR / "leopard_ide" / "main.py"
ICON_SVG   = SCRIPT_DIR / "leopard-icon.svg"

SYSTEM = platform.system()  # "Linux", "Darwin" or "Windows"
OS_TAG = {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}.get(SYSTEM, SYSTEM.lower())
DIST_DIR = SCRIPT_DIR / "dist" / OS_TAG
WORK_DIR = SCRIPT_DIR / "build" / OS_TAG


# ──────────────────────────────────────────────────────────────────────
# 1. Run under the project's virtual environment for this OS, if it has one
# ──────────────────────────────────────────────────────────────────────

def _venv_python(venv_dir: pathlib.Path) -> pathlib.Path | None:
    """The Python of the virtual environment at `venv_dir`, if it is one that
    works here: made for this OS, and at this path (a venv does not survive
    being copied or synced to another computer)."""
    python = venv_dir / ("Scripts/python.exe" if SYSTEM == "Windows" else "bin/python")
    config = venv_dir / "pyvenv.cfg"
    if not python.exists() or not config.exists():
        return None
    for line in config.read_text(encoding="utf-8", errors="replace").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "command":
            # "... -m venv <the folder it was made in>"
            made_in = value.split("-m venv", 1)[-1].strip()
            if made_in and pathlib.Path(made_in).resolve() != venv_dir.resolve():
                return None
    return python


def _switch_to_project_venv() -> None:
    if sys.prefix != sys.base_prefix:
        return  # already in a virtual environment: the user's choice stands
    for name in (f".venv-{OS_TAG}", ".venv", "venv"):
        python = _venv_python(SCRIPT_DIR / name)
        if python is not None:
            print(f"[build_ide] Using the project's virtual environment: {name}")
            sys.exit(subprocess.call([str(python), str(pathlib.Path(__file__).resolve()), *sys.argv[1:]]))


def _require(module: str, extra: str) -> None:
    try:
        __import__(module)
    except ImportError:
        activate = (
            rf".venv-{OS_TAG}\Scripts\activate" if SYSTEM == "Windows" else f"source .venv-{OS_TAG}/bin/activate"
        )
        print(
            f"build_ide.py needs {module}, which isn't installed for {sys.executable}.\n"
            f"Set up a virtual environment for this OS, from {SCRIPT_DIR}:\n"
            f"    {pathlib.Path(sys.executable).name} -m venv .venv-{OS_TAG}\n"
            f"    {activate}\n"
            f'    pip install -e ".[{extra}]"\n'
            "then run build_ide.py again.",
            file=sys.stderr,
        )
        sys.exit(1)


# ──────────────────────────────────────────────────────────────────────
# 2. The application icon, in the format this OS wants
# ──────────────────────────────────────────────────────────────────────

def make_icon() -> pathlib.Path | None:
    """Draw leopard-icon.svg into the icon file this OS puts on a program:
    .ico on Windows, .icns on macOS. Linux programs carry no icon of their own
    (the window's icon is the bundled SVG, on every OS). Returns None — and the
    build goes on with PyInstaller's stock icon — if it cannot be made."""
    suffix = {"Windows": ".ico", "Darwin": ".icns"}.get(SYSTEM)
    if suffix is None:
        return None
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QGuiApplication, QImage, QPainter
        from PyQt6.QtSvg import QSvgRenderer
    except ImportError as exc:
        print(f"[build_ide] No {suffix} icon (PyQt6's SVG support is missing: {exc})")
        return None

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no display needed to draw
    app = QGuiApplication.instance() or QGuiApplication([])
    size = 256 if SYSTEM == "Windows" else 512
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(ICON_SVG)).render(painter)
    painter.end()

    icon_path = WORK_DIR / f"leopard-icon{suffix}"
    icon_path.parent.mkdir(parents=True, exist_ok=True)
    saved = image.save(str(icon_path))
    del app
    if not saved:
        print(f"[build_ide] No {suffix} icon (this Qt cannot write one); using PyInstaller's")
        return None
    return icon_path


# ──────────────────────────────────────────────────────────────────────
# 3. Build
# ──────────────────────────────────────────────────────────────────────

def clean_build_dirs() -> None:
    """Remove this OS's earlier build — and only this OS's."""
    print(f"Cleaning {DIST_DIR.relative_to(SCRIPT_DIR)} and {WORK_DIR.relative_to(SCRIPT_DIR)}...")
    for folder in (DIST_DIR, WORK_DIR):
        # A file-sync program (Dropbox, OneDrive) or a virus scanner may hold a file
        # for a moment while it looks at it — on Windows that blocks deleting it.
        for attempt in range(5):
            if not folder.exists():
                break
            try:
                shutil.rmtree(folder)
            except OSError as exc:
                if attempt == 4:
                    sys.exit(f"Could not remove {folder}: {exc}\nIs the Leopard IDE from that folder still running?")
                time.sleep(2)


def get_args(universal2: bool, icon: pathlib.Path | None) -> list[str]:
    # The spec file is written among the scratch files, so every path here is
    # given in full (PyInstaller reads a relative one as relative to the spec).
    args = [
        "--name",     APP_NAME,
        "--clean",
        "--noconfirm",
        "--windowed",
        "--distpath", str(DIST_DIR),
        "--workpath", str(WORK_DIR),
        "--specpath", str(WORK_DIR),
        "--paths",    str(SRC_DIR),
        "--hidden-import", "PyQt6",
        # `--add-data SOURCE<sep>DEST`: the separator is ; on Windows and : elsewhere
        "--add-data", f"{ICON_SVG}{os.pathsep}.",
        "--add-data", f"{SCRIPT_DIR / 'user-docs'}{os.pathsep}user-docs",
    ]
    if icon is not None:
        args += ["--icon", str(icon)]
    if SYSTEM == "Darwin":
        args += ["--osx-bundle-identifier", BUNDLE_ID]
        if universal2:
            args += ["--target-architecture", "universal2"]
    args.append(str(ENTRY_POINT))
    return args


def result_path() -> pathlib.Path:
    if SYSTEM == "Darwin":
        return DIST_DIR / f"{APP_NAME}.app"
    return DIST_DIR / APP_NAME / (f"{APP_NAME}.exe" if SYSTEM == "Windows" else APP_NAME)


def build(universal2: bool = False) -> None:
    import PyInstaller.__main__

    clean_build_dirs()
    icon = make_icon()

    print(f"Building {APP_NAME} for {SYSTEM} ({platform.machine()}) with Python {platform.python_version()} ...")
    print()
    try:
        PyInstaller.__main__.run(get_args(universal2, icon))
    except Exception as exc:
        print(f"Build failed: {exc}")
        sys.exit(1)

    result = result_path()
    if not result.exists():
        sys.exit(f"Build failed: PyInstaller finished but {result} is not there.")
    print()
    print(f"Build complete!  ->  {result}")


def main() -> None:
    parser = argparse.ArgumentParser(description=f"Build the standalone Leopard IDE for this OS ({SYSTEM}).")
    parser.add_argument(
        "--universal2", action="store_true",
        help="macOS only: build for both Intel and Apple silicon (needs a universal2 Python)",
    )
    options = parser.parse_args()
    if options.universal2 and SYSTEM != "Darwin":
        parser.error("--universal2 is for macOS only")

    _switch_to_project_venv()
    _require("PyInstaller", "gui,build")
    _require("PyQt6", "gui,build")
    os.chdir(SCRIPT_DIR)
    build(options.universal2)


if __name__ == "__main__":
    main()
