"""The fixed-width font of the code editor and the console.

The font named in the settings (JetBrains Mono unless the user chose another) is
not installed on every computer, and a font Qt cannot find is silently replaced —
on Windows and macOS by a proportional one, which makes code unreadable. So the
font asked for is followed by the fixed-width fonts each OS is sure to have.
"""

from __future__ import annotations

import sys

from PyQt6.QtGui import QFont, QFontInfo

if sys.platform == "win32":
    _FALLBACKS = ["Cascadia Mono", "Consolas", "Courier New"]
elif sys.platform == "darwin":
    _FALLBACKS = ["Menlo", "Monaco", "Courier New"]
else:
    _FALLBACKS = ["DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", "Monospace"]


def code_font(family: str, size: int) -> QFont:
    """`family` at `size` points, or the nearest fixed-width font this computer has."""
    font = QFont()
    font.setFamilies([family, *(name for name in _FALLBACKS if name != family)])
    font.setPointSize(size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    return font


def resolved_family(family: str) -> str:
    """The font actually shown when `family` is asked for (itself, if installed)."""
    return QFontInfo(code_font(family, 10)).family()
