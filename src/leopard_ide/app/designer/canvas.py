"""The design surface: a picture of the window, with the mouse and keys that edit it.

The canvas changes nothing itself. It shows a `WindowLayout`, tracks the selection and
the drag in progress, and when the user lets go it *asks* for a change with a signal.
The panel (panel.py) turns that into an edit of the program's text and hands back a
fresh layout, which is the only way the picture ever changes for good.

All geometry the canvas talks about is in the window's own coordinates — what the
program's `at x, y, w, h` says — never in canvas pixels.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QKeyEvent, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from leopard_lang.layout import COMPONENT_KINDS, ControlItem, WindowLayout

from .preview import FormPreview

GRID = 5  # controls snap to this many pixels (hold Alt to place freely)
_DOTS = 10  # spacing of the grid dots drawn on the window
_MARGIN = 24
_TITLE_HEIGHT = 26
_HANDLE = 7
_TRAY_GAP = 18
_CHIP = QSize(128, 28)
_MIN_SIZE = 4

# Handle name -> which edges it moves: (left, top, right, bottom).
_HANDLES = {
    "nw": (1, 1, 0, 0), "n": (0, 1, 0, 0), "ne": (0, 1, 1, 0),
    "w": (1, 0, 0, 0), "e": (0, 0, 1, 0),
    "sw": (1, 0, 0, 1), "s": (0, 0, 0, 1), "se": (0, 0, 1, 1),
}
_HANDLE_CURSORS = {
    "nw": Qt.CursorShape.SizeFDiagCursor, "se": Qt.CursorShape.SizeFDiagCursor,
    "ne": Qt.CursorShape.SizeBDiagCursor, "sw": Qt.CursorShape.SizeBDiagCursor,
    "n": Qt.CursorShape.SizeVerCursor, "s": Qt.CursorShape.SizeVerCursor,
    "w": Qt.CursorShape.SizeHorCursor, "e": Qt.CursorShape.SizeHorCursor,
}
_ACCENT = QColor("#2f7de1")
_LOCKED = QColor("#c0392b")


def snap(value: float, free: bool = False) -> int:
    return int(round(value)) if free else int(round(value / GRID)) * GRID


# A toolbox kind being dragged onto the window: the kind's name, as UTF-8.
TOOL_FORMAT = "application/x-leopard-tool"


class DesignCanvas(QWidget):
    selection_changed = pyqtSignal(list)
    # {name: (x, y, w, h)} for every control moved or resized by one drag or key press.
    geometry_requested = pyqtSignal(dict)
    window_size_requested = pyqtSignal(int, int)
    # kind, x, y, w, h — a control drawn with the armed toolbox kind.
    draw_requested = pyqtSignal(str, int, int, int, int)
    activated = pyqtSignal(str)  # double-click: go to the control's event handler
    menus_requested = pyqtSignal()  # double-click on the window's menu bar
    delete_requested = pyqtSignal()
    context_requested = pyqtSignal(str, QPoint)  # name ("" for the window), global position
    disarmed = pyqtSignal()
    copy_requested = pyqtSignal()
    cut_requested = pyqtSignal()
    paste_requested = pyqtSignal()
    undo_requested = pyqtSignal()
    redo_requested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.layout_: Optional[WindowLayout] = None
        self._preview: Optional[FormPreview] = None
        self._selection: list[str] = []
        self._armed: Optional[str] = None
        self._editable = True
        # The drag in progress: None, or a dict with "kind" in
        # move | resize | window | band | draw, and what that kind needs.
        self._drag: Optional[dict] = None
        self._temp: dict[str, tuple[float, float, float, float]] = {}  # geometry while dragging
        self._temp_window: Optional[tuple[int, int]] = None
        self.setAcceptDrops(True)  # a kind dragged from the toolbox

    # -- what is shown ------------------------------------------------------------

    def set_layout(self, layout: Optional[WindowLayout], preview: Optional[FormPreview]) -> None:
        if self._preview is not None and self._preview is not preview:
            self._preview.dispose()
        self.layout_ = layout
        self._preview = preview
        self._drag = None
        self._temp = {}
        self._temp_window = None
        names = {item.name for item in layout.controls} if layout else set()
        kept = [name for name in self._selection if name in names]
        changed = kept != self._selection
        self._selection = kept
        self.updateGeometry()
        self.setMinimumSize(self.sizeHint())
        self.resize(self.sizeHint())
        self.update()
        if changed:
            self.selection_changed.emit(list(self._selection))

    def set_editable(self, editable: bool) -> None:
        """Off while the program's text has an error: the picture is the last good one."""
        self._editable = editable
        if not editable:
            self._drag = None
            self._temp = {}
        self.update()

    def arm(self, kind: Optional[str]) -> None:
        """The toolbox kind the next drag on the window draws, or None for the pointer."""
        self._armed = kind
        self.setCursor(Qt.CursorShape.CrossCursor if kind else Qt.CursorShape.ArrowCursor)

    def selection(self) -> list[str]:
        return list(self._selection)

    def select(self, names: list[str]) -> None:
        known = {item.name for item in self.layout_.controls} if self.layout_ else set()
        names = [name for name in names if name in known]
        if names != self._selection:
            self._selection = names
            self.update()
            self.selection_changed.emit(list(names))

    # -- geometry -----------------------------------------------------------------

    def _window_size(self) -> tuple[int, int]:
        if self._temp_window is not None:
            return self._temp_window
        return (int(self.layout_.width), int(self.layout_.height)) if self.layout_ else (0, 0)

    def _menu_height(self) -> int:
        return self._preview.menu_height if self._preview else 0

    def _origin(self) -> QPoint:
        """Canvas position of the window's (0, 0): under the title bar and the menu bar."""
        return QPoint(_MARGIN, _MARGIN + _TITLE_HEIGHT + self._menu_height())

    def _client_rect(self) -> QRect:
        w, h = self._window_size()
        return QRect(self._origin(), QSize(w, h))

    def _frame_rect(self) -> QRect:
        w, h = self._window_size()
        return QRect(_MARGIN, _MARGIN, w, _TITLE_HEIGHT + self._menu_height() + h)

    def _components(self) -> list[ControlItem]:
        """What goes in the tray under the window: components, and controls whose place
        cannot be worked out without running the program."""
        if not self.layout_:
            return []
        return [item for item in self.layout_.controls if item.is_component or item.shown is None]

    def _chip_rect(self, index: int) -> QRect:
        frame = self._frame_rect()
        per_row = max(1, (max(frame.width(), _CHIP.width()) + 8) // (_CHIP.width() + 8))
        row, col = divmod(index, per_row)
        return QRect(
            frame.left() + col * (_CHIP.width() + 8),
            frame.bottom() + _TRAY_GAP + row * (_CHIP.height() + 8),
            _CHIP.width(),
            _CHIP.height(),
        )

    def sizeHint(self) -> QSize:
        if not self.layout_:
            return QSize(200, 120)
        frame = self._frame_rect()
        chips = len(self._components())
        bottom = self._chip_rect(chips - 1).bottom() if chips else frame.bottom()
        width = max(frame.right(), _MARGIN + _CHIP.width()) + _MARGIN
        return QSize(width, bottom + _MARGIN)

    def _item(self, name: str) -> Optional[ControlItem]:
        if self.layout_:
            for item in self.layout_.controls:
                if item.name == name:
                    return item
        return None

    def _geometry(self, item: ControlItem) -> Optional[tuple[float, float, float, float]]:
        return self._temp.get(item.name, item.shown)

    def _rect(self, item: ControlItem) -> Optional[QRect]:
        """Canvas rectangle of a control drawn on the window (None for a tray item)."""
        geometry = self._geometry(item)
        if geometry is None or item.is_component:
            return None
        x, y, w, h = geometry
        origin = self._origin()
        return QRect(origin.x() + int(x), origin.y() + int(y), max(1, int(w)), max(1, int(h)))

    def _to_window(self, pos: QPoint) -> tuple[int, int]:
        origin = self._origin()
        return pos.x() - origin.x(), pos.y() - origin.y()

    def _handle_rects(self, rect: QRect) -> dict[str, QRect]:
        cx, cy = rect.center().x(), rect.center().y()
        points = {
            "nw": (rect.left(), rect.top()), "n": (cx, rect.top()), "ne": (rect.right(), rect.top()),
            "w": (rect.left(), cy), "e": (rect.right(), cy),
            "sw": (rect.left(), rect.bottom()), "s": (cx, rect.bottom()), "se": (rect.right(), rect.bottom()),
        }
        half = _HANDLE // 2
        return {name: QRect(x - half, y - half, _HANDLE, _HANDLE) for name, (x, y) in points.items()}

    def _window_handles(self) -> dict[str, QRect]:
        frame = self._frame_rect()
        half = _HANDLE // 2
        return {
            "e": QRect(frame.right() - half + 1, frame.center().y() - half, _HANDLE, _HANDLE),
            "s": QRect(frame.center().x() - half, frame.bottom() - half + 1, _HANDLE, _HANDLE),
            "se": QRect(frame.right() - half + 1, frame.bottom() - half + 1, _HANDLE, _HANDLE),
        }

    def _movable(self, item: Optional[ControlItem]) -> bool:
        return item is not None and not item.is_component and not item.locked

    # -- hit testing --------------------------------------------------------------

    def control_at(self, pos: QPoint) -> Optional[str]:
        if not self.layout_:
            return None
        for index, item in enumerate(self._components()):
            if self._chip_rect(index).contains(pos):
                return item.name
        for item in reversed(self.layout_.controls):  # later declarations are drawn on top
            rect = self._rect(item)
            if rect is not None and rect.contains(pos):
                return item.name
        return None

    def _handle_at(self, pos: QPoint) -> Optional[str]:
        if len(self._selection) != 1:
            return None
        item = self._item(self._selection[0])
        rect = self._rect(item) if self._movable(item) else None
        if rect is None:
            return None
        for name, handle in self._handle_rects(rect).items():
            if handle.adjusted(-2, -2, 2, 2).contains(pos):
                return name
        return None

    def _window_handle_at(self, pos: QPoint) -> Optional[str]:
        for name, handle in self._window_handles().items():
            if handle.adjusted(-3, -3, 3, 3).contains(pos):
                return name
        return None

    # -- mouse --------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus()
        if not self.layout_:
            return
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.RightButton:
            name = self.control_at(pos)
            if name and name not in self._selection:
                self.select([name])
            self.context_requested.emit(name or "", event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton or not self._editable:
            return

        if self._armed:
            if self._client_rect().contains(pos):
                self._drag = {"kind": "draw", "start": pos, "now": pos}
            return

        handle = self._handle_at(pos)
        if handle:
            item = self._item(self._selection[0])
            self._drag = {"kind": "resize", "handle": handle, "start": pos, "from": item.shown}
            return

        window_handle = self._window_handle_at(pos)
        if window_handle:
            self._drag = {"kind": "window", "handle": window_handle, "start": pos, "from": self._window_size()}
            return

        name = self.control_at(pos)
        toggling = bool(event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
        if name:
            if toggling:
                names = [n for n in self._selection if n != name] if name in self._selection else self._selection + [name]
                self.select(names)
                return
            if name not in self._selection:
                self.select([name])
            moving = {n: self._item(n).shown for n in self._selection if self._movable(self._item(n))}
            if moving:
                self._drag = {"kind": "move", "start": pos, "from": moving, "moved": False}
            return

        if not toggling:
            self.select([])
        self._drag = {"kind": "band", "start": pos, "now": pos, "keep": list(self._selection)}

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint()
        drag = self._drag
        if drag is None:
            self._update_cursor(pos)
            return
        free = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        dx, dy = pos.x() - drag["start"].x(), pos.y() - drag["start"].y()

        if drag["kind"] == "move":
            if not drag["moved"] and abs(dx) + abs(dy) < 3:
                return  # a click with a shaky hand is not a move
            drag["moved"] = True
            # Snap the first control and carry the others by the same amount, so the
            # distances between a group's members are kept exactly.
            first = next(iter(drag["from"].values()))
            sx = snap(first[0] + dx, free) - first[0]
            sy = snap(first[1] + dy, free) - first[1]
            self._temp = {n: (x + sx, y + sy, w, h) for n, (x, y, w, h) in drag["from"].items()}
        elif drag["kind"] == "resize":
            x, y, w, h = drag["from"]
            left, top, right, bottom = _HANDLES[drag["handle"]]
            x1, y1, x2, y2 = x, y, x + w, y + h
            if left:
                x1 = min(snap(x + dx, free), x2 - _MIN_SIZE)
            if top:
                y1 = min(snap(y + dy, free), y2 - _MIN_SIZE)
            if right:
                x2 = max(snap(x + w + dx, free), x1 + _MIN_SIZE)
            if bottom:
                y2 = max(snap(y + h + dy, free), y1 + _MIN_SIZE)
            name = self._selection[0]
            self._temp = {name: (x1, y1, x2 - x1, y2 - y1)}
            if self._preview:
                self._preview.resize(name, x2 - x1, y2 - y1)
        elif drag["kind"] == "window":
            w, h = drag["from"]
            _, _, right, bottom = _HANDLES[drag["handle"]]
            if right:
                w = max(40, snap(w + dx, free))
            if bottom:
                h = max(40, snap(h + dy, free))
            self._temp_window = (w, h)
            self.setMinimumSize(self.sizeHint())
            self.resize(self.sizeHint())
        elif drag["kind"] == "band":
            drag["now"] = pos
            band = QRect(drag["start"], pos).normalized()
            hit = [
                item.name for item in self.layout_.controls
                if (rect := self._rect(item)) is not None and band.intersects(rect)
            ]
            self._selection = drag["keep"] + [n for n in hit if n not in drag["keep"]]
        elif drag["kind"] == "draw":
            drag["now"] = pos
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        drag, self._drag = self._drag, None
        if drag is None or event.button() != Qt.MouseButton.LeftButton:
            return
        free = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        if drag["kind"] in ("move", "resize"):
            changed = {
                name: tuple(int(v) if v == int(v) else v for v in geometry)
                for name, geometry in self._temp.items()
                if tuple(geometry) != tuple(self._item(name).shown)
            }
            if changed:
                self.geometry_requested.emit(changed)  # the new layout clears _temp
            else:
                self._temp = {}
        elif drag["kind"] == "window":
            size = self._temp_window
            if size and size != drag["from"]:
                self.window_size_requested.emit(size[0], size[1])
            else:
                self._temp_window = None
        elif drag["kind"] == "band":
            self.selection_changed.emit(list(self._selection))
        elif drag["kind"] == "draw":
            x1, y1 = self._to_window(drag["start"])
            x2, y2 = self._to_window(drag["now"])
            x, y = snap(min(x1, x2), free), snap(min(y1, y2), free)
            w, h = snap(abs(x2 - x1), free), snap(abs(y2 - y1), free)
            kind = self._armed
            self.arm(None)
            self.disarmed.emit()
            # A plain click (no real drag) drops the control at its usual size.
            self.draw_requested.emit(kind, x, y, w if w >= 8 else 0, h if h >= 8 else 0)
        self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self._drag = None
        if not self._editable or not self.layout_:
            return
        pos = event.position().toPoint()
        name = self.control_at(pos)
        if name:
            self.activated.emit(name)
            return
        frame = self._frame_rect()
        menu_bar = QRect(frame.left(), frame.top() + _TITLE_HEIGHT, frame.width(), self._menu_height())
        if menu_bar.contains(pos):
            self.menus_requested.emit()

    def _update_cursor(self, pos: QPoint) -> None:
        if self._armed:
            return
        handle = self._handle_at(pos) or self._window_handle_at(pos)
        self.setCursor(_HANDLE_CURSORS[handle] if handle and self._editable else Qt.CursorShape.ArrowCursor)

    # -- a kind dragged from the toolbox ------------------------------------------

    def _dragged_kind(self, event) -> Optional[str]:
        data = event.mimeData()
        if not self._editable or not self.layout_ or data is None or not data.hasFormat(TOOL_FORMAT):
            return None
        return bytes(data.data(TOOL_FORMAT)).decode("utf-8") or None

    def dragEnterEvent(self, event) -> None:
        if self._dragged_kind(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        kind = self._dragged_kind(event)
        # A component has no place, so it can be dropped anywhere; a control goes
        # where it is dropped, which must be on the window.
        if kind and (kind in COMPONENT_KINDS or self._client_rect().contains(event.position().toPoint())):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        kind = self._dragged_kind(event)
        pos = event.position().toPoint()
        if not kind or not (kind in COMPONENT_KINDS or self._client_rect().contains(pos)):
            event.ignore()
            return
        event.acceptProposedAction()
        x, y = self._to_window(pos)
        self.setFocus()
        self.arm(None)
        self.disarmed.emit()
        self.draw_requested.emit(kind, snap(x), snap(y), 0, 0)  # 0, 0: its usual size

    # -- keys ---------------------------------------------------------------------

    def event(self, event) -> bool:
        # The IDE's Edit menu owns Ctrl+C, Ctrl+X and Ctrl+V for the code editor. While
        # the design has the keyboard they mean its controls, so claim them here first.
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.modifiers() & Qt.KeyboardModifier.ControlModifier
            and event.key() in (Qt.Key.Key_C, Qt.Key.Key_X, Qt.Key.Key_V)
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_Z:
            (self.redo_requested if modifiers & Qt.KeyboardModifier.ShiftModifier else self.undo_requested).emit()
            return
        if modifiers & Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_Y:
            self.redo_requested.emit()
            return
        if key == Qt.Key.Key_Escape:
            if self._armed:
                self.arm(None)
                self.disarmed.emit()
            else:
                self.select([])
            return
        if not self._editable or not self.layout_:
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if self._selection:
                self.delete_requested.emit()
            return
        if modifiers & Qt.KeyboardModifier.ControlModifier and key in (Qt.Key.Key_C, Qt.Key.Key_X, Qt.Key.Key_V):
            if key == Qt.Key.Key_V:
                self.paste_requested.emit()
            elif self._selection:
                (self.copy_requested if key == Qt.Key.Key_C else self.cut_requested).emit()
            return
        if modifiers & Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_A:
            self.select([item.name for item in self.layout_.controls])
            return
        arrows = {
            Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1),
        }
        if key in arrows:
            step = GRID if modifiers & Qt.KeyboardModifier.ControlModifier else 1
            dx, dy = arrows[key][0] * step, arrows[key][1] * step
            sizing = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
            changed = {}
            for name in self._selection:
                item = self._item(name)
                if not self._movable(item):
                    continue
                x, y, w, h = item.shown
                if sizing:
                    changed[name] = (x, y, max(_MIN_SIZE, w + dx), max(_MIN_SIZE, h + dy))
                else:
                    changed[name] = (x + dx, y + dy, w, h)
            changed = {n: g for n, g in changed.items() if g != tuple(self._item(n).shown)}
            if changed:
                self.geometry_requested.emit(changed)
            return
        super().keyPressEvent(event)

    # -- painting -----------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().color(self.backgroundRole()).darker(108))
        if not self.layout_:
            return
        frame = self._frame_rect()
        client = self._client_rect()
        background = self._preview.background if self._preview else QColor("#efefef")

        painter.fillRect(frame.adjusted(3, 3, 3, 3), QColor(0, 0, 0, 40))  # shadow
        painter.fillRect(frame, background)
        title = QRect(frame.left(), frame.top(), frame.width(), _TITLE_HEIGHT)
        painter.fillRect(title, QColor("#3c4654"))
        painter.setPen(QColor("#ffffff"))
        font = QFont(self.font())
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            title.adjusted(10, 0, -10, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            painter.fontMetrics().elidedText(self.layout_.title, Qt.TextElideMode.ElideRight, title.width() - 20),
        )
        painter.setFont(self.font())
        if self._preview and self._preview.menu_pixmap is not None:
            painter.save()
            painter.setClipRect(QRect(frame.left(), title.bottom() + 1, frame.width(), self._menu_height()))
            painter.drawPixmap(frame.left(), title.bottom() + 1, self._preview.menu_pixmap)
            painter.restore()

        painter.save()
        painter.setClipRect(client)
        dots = QColor(0, 0, 0, 70) if background.lightness() > 128 else QColor(255, 255, 255, 70)
        painter.setPen(dots)
        for gx in range(0, client.width(), _DOTS):
            for gy in range(0, client.height(), _DOTS):
                painter.drawPoint(client.left() + gx, client.top() + gy)
        for item in self.layout_.controls:
            rect = self._rect(item)
            if rect is None:
                continue
            pixmap = self._preview.pixmap(item.name) if self._preview else None
            if pixmap is not None:
                painter.drawPixmap(rect.topLeft(), pixmap)
            else:
                painter.setPen(QPen(QColor(120, 120, 120), 1, Qt.PenStyle.DashLine))
                painter.drawRect(rect.adjusted(0, 0, -1, -1))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, item.name)
        painter.restore()

        painter.setPen(QPen(QColor("#3c4654"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(frame.adjusted(0, 0, -1, -1))

        self._paint_tray(painter)
        self._paint_selection(painter)

        if self._editable:
            painter.setPen(QPen(QColor("#3c4654"), 1))
            painter.setBrush(QColor("#ffffff"))
            for handle in self._window_handles().values():
                painter.drawRect(handle)

        drag = self._drag
        if drag and drag["kind"] in ("band", "draw"):
            band = QRect(drag["start"], drag["now"]).normalized()
            painter.setPen(QPen(_ACCENT, 1, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(47, 125, 225, 40))
            painter.drawRect(band)

    def _paint_tray(self, painter: QPainter) -> None:
        for index, item in enumerate(self._components()):
            chip = self._chip_rect(index)
            selected = item.name in self._selection
            painter.setPen(QPen(_ACCENT if selected else QColor(120, 120, 120), 2 if selected else 1))
            painter.setBrush(QColor("#fdf6d8") if item.is_component else QColor("#f3dede"))
            painter.drawRoundedRect(chip, 5, 5)
            painter.setPen(QColor("#222222"))
            label = f"{item.kind}  {item.name}"
            painter.drawText(
                chip.adjusted(8, 0, -8, 0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                painter.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, chip.width() - 16),
            )

    def _paint_selection(self, painter: QPainter) -> None:
        single = len(self._selection) == 1
        for name in self._selection:
            item = self._item(name)
            rect = self._rect(item) if item else None
            if rect is None:
                continue
            color = _LOCKED if item.locked else _ACCENT
            painter.setPen(QPen(color, 1, Qt.PenStyle.DashLine if item.locked else Qt.PenStyle.SolidLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(0, 0, -1, -1))
            if single and self._movable(item) and self._editable:
                painter.setPen(QPen(color, 1))
                painter.setBrush(QColor("#ffffff"))
                for handle in self._handle_rects(rect).values():
                    painter.drawRect(handle)
