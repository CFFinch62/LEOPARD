"""Pictures of a window's real controls, for the design canvas to draw.

The controls are the same widgets the running program gets
(`leopard_lang.gui.window_builder.make_control_widget`), built on a host widget that is
never put on screen and photographed one by one. Drawing pictures rather than placing
live widgets on the canvas has two effects that matter: the designer's clicks and keys
can never reach a control, and the IDE's own theme (which is applied to every child
widget of the main window) cannot repaint the window being designed — it looks as it
will when it runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QIcon, QPalette, QPixmap
from PyQt6.QtWidgets import QMenuBar, QWidget

from leopard_lang.gui.properties import PropertyDispatcher
from leopard_lang.gui.window_builder import make_control_widget
from leopard_lang.layout import ControlItem, WindowLayout

# A property a control is given in the picture. `visible` is left out on purpose: a
# control the program starts hidden must still be seen, and selected, in the designer.
_NOT_PREVIEWED = {"visible"}


class FormPreview:
    def __init__(self, layout: WindowLayout, base_dir: Optional[Path] = None):
        self._host = QWidget()
        self._host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self._widgets: dict[str, QWidget] = {}
        self._pixmaps: dict[str, QPixmap] = {}
        self._properties = PropertyDispatcher()

        self.menu_height = 0
        self.menu_pixmap: Optional[QPixmap] = None
        if layout.menus:
            menubar = QMenuBar(self._host)
            for menu in layout.menus:
                menubar.addMenu(menu.title or "")
            self.menu_height = menubar.sizeHint().height()
            menubar.setGeometry(0, 0, int(layout.width), self.menu_height)
            self._menubar = menubar

        self._host.resize(int(layout.width), int(layout.height) + self.menu_height)
        self.background: QColor = self._host.palette().color(QPalette.ColorRole.Window)
        # The window's own colours and font, set as the running program sets them, so
        # the controls on it are pictured as they will look there.
        for prop in layout.window_properties.values():
            if prop.literal and prop.name in ("background", "color", "font", "fontsize", "bold", "italic", "underline"):
                try:
                    self._properties.set(self._host, prop.name, prop.value, prop.line)
                except Exception:  # a wrong value is the program's error to report, when run
                    continue
                if prop.name == "background" and QColor(prop.value).isValid():
                    self.background = QColor(prop.value)

        for item in layout.controls:
            if item.is_component or item.shown is None:
                continue
            self._build(item, base_dir)

        self._host.show()  # not on screen (WA_DontShowOnScreen): lets Qt polish and lay out
        if layout.menus:
            self.menu_pixmap = self._menubar.grab()

    def _build(self, item: ControlItem, base_dir: Optional[Path]) -> None:
        x, y, w, h = item.shown
        # A bmpbutton's caption is its picture's file name, relative to the program's
        # own folder — which is not the IDE's working folder, so it is loaded here.
        picture = None
        if item.kind == "bmpbutton" and item.caption and base_dir is not None:
            picture = base_dir / item.caption
        try:
            widget = make_control_widget(
                item.kind, None if picture is not None else item.caption, max(1, w), max(1, h)
            )
        except Exception:  # a control that cannot be built is simply not pictured
            return
        if picture is not None and picture.exists():
            widget.setIcon(QIcon(str(picture)))
        widget.setParent(self._host)
        widget.setGeometry(int(x), int(y) + self.menu_height, max(1, int(w)), max(1, int(h)))
        for prop in item.properties.values():
            if prop.literal and prop.name not in _NOT_PREVIEWED:
                try:
                    self._properties.set(widget, prop.name, prop.value, prop.line)
                except Exception:  # a wrong value is the program's error to report, when run
                    pass
        widget.show()
        self._widgets[item.name] = widget

    def has(self, name: str) -> bool:
        return name in self._widgets

    def pixmap(self, name: str) -> Optional[QPixmap]:
        widget = self._widgets.get(name)
        if widget is None:
            return None
        cached = self._pixmaps.get(name)
        if cached is None:
            cached = widget.grab()
            self._pixmaps[name] = cached
        return cached

    def resize(self, name: str, w: float, h: float) -> None:
        """Show `name` at another size (while it is being dragged): its picture is retaken."""
        widget = self._widgets.get(name)
        if widget is None:
            return
        w, h = max(1, int(w)), max(1, int(h))
        if widget.width() != w or widget.height() != h:
            widget.resize(w, h)
            self._pixmaps.pop(name, None)

    def dispose(self) -> None:
        self._host.hide()
        self._host.deleteLater()
        self._widgets.clear()
        self._pixmaps.clear()
