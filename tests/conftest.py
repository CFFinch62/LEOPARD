import os
import pathlib
import sys
import tempfile

import pytest

# GUI tests (Phase 4+) run headless by default — set before any Qt import happens.
# Override by setting QT_QPA_PLATFORM yourself before running pytest if you want to
# watch them on a real display.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Headless Qt on Windows knows no fonts unless told where the system keeps them
# (on Linux and macOS it finds them by itself).
if sys.platform == "win32":
    os.environ.setdefault(
        "QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    )

# Nothing a test does may touch the real IDE's saved settings, on any OS: the
# settings file goes to a throwaway folder, and so does what Qt would otherwise
# keep in the registry (Windows), a plist (macOS) or ~/.config (Linux).
_SETTINGS_DIR = tempfile.mkdtemp(prefix="leopard-test-settings-")
os.environ["LEOPARD_IDE_CONFIG_DIR"] = _SETTINGS_DIR
try:
    from PyQt6.QtCore import QSettings
except ImportError:  # bare-script install: no GUI tests will run anyway
    pass
else:
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, _SETTINGS_DIR)

PROGRAMS_DIR = pathlib.Path(__file__).parent / "programs"


@pytest.fixture
def programs_dir() -> pathlib.Path:
    return PROGRAMS_DIR
