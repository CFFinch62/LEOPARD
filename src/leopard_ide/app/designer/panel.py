"""The designer panel: toolbox, design canvas and Properties window, tied to one editor.

The program's text in the editor is the only thing there is. The panel reads a layout
out of it (`leopard_lang.layout`), shows that, and makes every change by editing the
text — so code and design cannot disagree, typing in the code view redraws the design,
and the editor's undo history is the one history for both.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from PyQt6.QtCore import QMimeData, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QTextCursor
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from leopard_lang.errors import LeopardSyntaxError
from leopard_lang.layout import (
    ALIGNMENTS,
    CAPTION_KINDS,
    COMPONENT_KINDS,
    LayoutError,
    MenuSpec,
    WindowLayout,
    apply_edits,
    read_layout,
)
from leopard_lang.lexer import tokenize
from leopard_lang.tokens import TokenType

from .canvas import TOOL_FORMAT, DesignCanvas, snap
from .menu_editor import MenuEditorDialog
from .preview import FormPreview
from .properties import PropertiesTable, rows_for
from .tab_order import TabOrderDialog

# Toolbox order, and what a control dropped with a click (not drawn) starts as.
TOOLBOX_CONTROLS = [
    "label", "button", "textbox", "textedit", "checkbox", "radiobutton",
    "listbox", "combobox", "groupbox", "graphics", "bmpbutton",
]
DEFAULT_SIZES = {
    "label": (100, 24), "button": (90, 28), "textbox": (140, 26), "textedit": (220, 120),
    "checkbox": (120, 24), "radiobutton": (120, 24), "listbox": (140, 110), "combobox": (140, 26),
    "groupbox": (200, 120), "graphics": (240, 180), "bmpbutton": (40, 40),
}
DEFAULT_CAPTIONS = {
    "label": "Label", "button": "Button", "checkbox": "Check", "radiobutton": "Option", "groupbox": "Group",
}
# The Align menu, in order: (what to do, how it reads). None is a dividing line.
ALIGN_MENU = [
    ("left", "Line up left edges"),
    ("right", "Line up right edges"),
    ("top", "Line up top edges"),
    ("bottom", "Line up bottom edges"),
    ("centres", "Centre in a column"),
    ("middles", "Centre in a row"),
    None,
    ("same_width", "Make the same width"),
    ("same_height", "Make the same height"),
    ("same_size", "Make the same size"),
    None,
    ("space_across", "Space evenly across"),
    ("space_down", "Space evenly down"),
    None,
    ("window_across", "Centre in the window, across"),
    ("window_down", "Centre in the window, down"),
]
# The Front / back menu: (what to do, how it reads, whether it needs exactly one control).
STACK_MENU = [
    ("front", "Bring to front", False),
    ("forward", "Bring forward one", True),
    ("backward", "Send backward one", True),
    ("back", "Send to back", False),
]
# A new window is empty: the user builds everything on it.
NEW_WINDOW = 'window "My Window", 400, 300:\n'

_RELOAD_DELAY_MS = 350

# Copied controls on the clipboard: JSON, the list `WindowLayout.copy_controls` gives.
CLIPBOARD_FORMAT = "application/x-leopard-controls"


class ToolboxList(QListWidget):
    """The toolbox. A kind can be clicked and then drawn on the window, or dragged
    onto the window; the drag carries the kind's name (`TOOL_FORMAT`)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)

    def mimeTypes(self) -> list[str]:
        return [TOOL_FORMAT]

    def mimeData(self, items) -> QMimeData:
        data = QMimeData()
        kind = items[0].data(Qt.ItemDataRole.UserRole) if items else ""
        if kind:  # the Pointer is not a thing to drop
            data.setData(TOOL_FORMAT, kind.encode("utf-8"))
        return data


def replace_text(editor: QPlainTextEdit, new_text: str) -> None:
    """Make the editor's text `new_text` as one undoable step, touching only the part
    that differs, so the cursor and scroll position stay where they were."""
    old_text = editor.toPlainText()
    if old_text == new_text:
        return
    limit = min(len(old_text), len(new_text))
    prefix = 0
    while prefix < limit and old_text[prefix] == new_text[prefix]:
        prefix += 1
    suffix = 0
    while suffix < limit - prefix and old_text[-1 - suffix] == new_text[-1 - suffix]:
        suffix += 1

    def utf16(text: str) -> int:  # Qt counts positions in UTF-16 units, Python in characters
        return len(text.encode("utf-16-le")) // 2

    cursor = QTextCursor(editor.document())
    cursor.beginEditBlock()
    cursor.setPosition(utf16(old_text[:prefix]))
    cursor.setPosition(utf16(old_text[: len(old_text) - suffix]), QTextCursor.MoveMode.KeepAnchor)
    cursor.insertText(new_text[prefix : len(new_text) - suffix])
    cursor.endEditBlock()


class DesignerPanel(QWidget):
    # The 1-based line the editor should show (after a double-click on a control).
    code_requested = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._editor: Optional[QPlainTextEdit] = None
        self._layout: Optional[WindowLayout] = None
        self._base_dir: Callable[[], Optional[Path]] = lambda: None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_RELOAD_DELAY_MS)
        self._timer.timeout.connect(self.reload)

        self.banner = QLabel("", self)
        self.banner.setWordWrap(True)
        self.banner.setContentsMargins(8, 4, 8, 4)
        self.banner.hide()
        self.tool_hint = QLabel("", self)
        self.tool_hint.setWordWrap(True)
        self.tool_hint.setContentsMargins(8, 4, 8, 4)
        self.tool_hint.hide()

        self.toolbox = ToolboxList(self)
        self.toolbox.setToolTip(
            "Double-click a control to put one in the middle of the window, or drag it onto the window.\n"
            "Or click it, then click or drag on the window to draw it."
        )
        pointer = QListWidgetItem("Pointer")
        pointer.setData(Qt.ItemDataRole.UserRole, "")
        self.toolbox.addItem(pointer)
        for kind in TOOLBOX_CONTROLS + sorted(COMPONENT_KINDS):
            item = QListWidgetItem(kind)
            item.setData(Qt.ItemDataRole.UserRole, kind)
            self.toolbox.addItem(item)
        self.toolbox.setCurrentRow(0)
        self.toolbox.itemClicked.connect(self._on_tool_clicked)
        # The highlighted kind is always the one in hand, however it came to be
        # highlighted (a click, the arrow keys, the start of a drag).
        self.toolbox.currentItemChanged.connect(lambda item, _previous: self._on_tool_current(item))
        self.toolbox.itemDoubleClicked.connect(self._on_tool_double_clicked)

        self.properties_heading = QLabel("", self)
        self.properties_heading.setContentsMargins(6, 4, 6, 2)
        self.properties = PropertiesTable(self)
        self.properties.edit_requested.connect(self._on_property_edit)
        self.properties.problem.connect(self._show_problem)
        properties_box = QWidget(self)
        box_layout = QVBoxLayout(properties_box)
        box_layout.setContentsMargins(0, 0, 0, 0)
        box_layout.setSpacing(0)
        box_layout.addWidget(self.properties_heading)
        box_layout.addWidget(self.properties)

        self.menus_button = QPushButton("Menus...", self)
        self.menus_button.setToolTip("Add, rename, reorder and remove this window's menus")
        self.menus_button.clicked.connect(self.edit_menus)
        toolbox_box = QWidget(self)
        toolbox_layout = QVBoxLayout(toolbox_box)
        toolbox_layout.setContentsMargins(0, 0, 0, 0)
        toolbox_layout.setSpacing(0)
        toolbox_layout.addWidget(self.toolbox, 1)
        self.align_button = QPushButton("Align", self)
        self.align_button.setToolTip("Line up, size or space out the selected controls")
        self.align_menu = self._make_align_menu(self.align_button)
        self.align_button.setMenu(self.align_menu)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(0)
        buttons.addWidget(self.menus_button)
        buttons.addWidget(self.align_button)
        toolbox_layout.addLayout(buttons)
        self.tab_order_button = QPushButton("Tab order...", self)
        self.tab_order_button.setToolTip("Choose the order the Tab key visits the controls in")
        self.tab_order_button.clicked.connect(self.edit_tab_order)
        self.stack_button = QPushButton("Front / back", self)
        self.stack_button.setToolTip("Choose which of the controls that overlap is drawn in front")
        self.stack_menu = self._make_stack_menu(self.stack_button)
        self.stack_button.setMenu(self.stack_menu)
        more_buttons = QHBoxLayout()
        more_buttons.setContentsMargins(0, 0, 0, 0)
        more_buttons.setSpacing(0)
        more_buttons.addWidget(self.tab_order_button)
        more_buttons.addWidget(self.stack_button)
        toolbox_layout.addLayout(more_buttons)

        side = QSplitter(Qt.Orientation.Vertical, self)
        side.addWidget(toolbox_box)
        side.addWidget(properties_box)
        side.setStretchFactor(0, 0)
        side.setStretchFactor(1, 1)

        self.canvas = DesignCanvas(self)
        self.scroll = QScrollArea(self)
        self.scroll.setWidget(self.canvas)
        self.scroll.setWidgetResizable(False)

        self.empty_label = QLabel("", self)
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.add_window_button = QPushButton("Add a window", self)
        self.add_window_button.clicked.connect(self.add_window)
        empty = QWidget(self)
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch(1)
        empty_layout.addWidget(self.empty_label)
        empty_layout.addWidget(self.add_window_button, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(1)

        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.scroll)
        self.pages.addWidget(empty)

        body = QSplitter(Qt.Orientation.Horizontal, self)
        body.addWidget(side)
        body.addWidget(self.pages)
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        body.setSizes([190, 520])

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.banner)
        outer.addWidget(self.tool_hint)
        outer.addWidget(body, 1)

        canvas = self.canvas
        canvas.selection_changed.connect(lambda _names: self._refresh_properties())
        canvas.geometry_requested.connect(self._on_geometry)
        canvas.window_size_requested.connect(self._on_window_size)
        canvas.draw_requested.connect(self._on_draw)
        canvas.activated.connect(self.go_to_code)
        canvas.menus_requested.connect(self.edit_menus)
        canvas.delete_requested.connect(self.delete_selected)
        canvas.copy_requested.connect(self.copy_selected)
        canvas.cut_requested.connect(self.cut_selected)
        canvas.paste_requested.connect(self.paste)
        canvas.context_requested.connect(self._on_context_menu)
        canvas.disarmed.connect(lambda: self.toolbox.setCurrentRow(0))
        canvas.undo_requested.connect(lambda: self._editor and (self._editor.undo(), self.reload()))
        canvas.redo_requested.connect(lambda: self._editor and (self._editor.redo(), self.reload()))

        self._show_empty("Open or start a Leopard program to design its window.", can_add=False)

    # -- the editor it follows ----------------------------------------------------

    def set_editor(
        self, editor: Optional[QPlainTextEdit], base_dir: Optional[Callable[[], Optional[Path]]] = None
    ) -> None:
        """Design the program in `editor`. `base_dir()` gives the folder its pictures
        (a bmpbutton's file) are found in, asked each time, since Save As can change it."""
        if self._editor is not None:
            try:
                self._editor.textChanged.disconnect(self._on_text_changed)
            except (TypeError, RuntimeError):
                pass
        self._editor = editor
        self._base_dir = base_dir or (lambda: None)
        self.properties.base_dir = self._base_dir
        self._timer.stop()
        if editor is not None:
            editor.textChanged.connect(self._on_text_changed)
        if self.isVisible() or editor is None:
            self.reload()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.reload()

    def _on_text_changed(self) -> None:
        if self.isVisible():
            self._timer.start()

    def layout_now(self) -> Optional[WindowLayout]:
        return self._layout

    def reload(self) -> None:
        """Read the editor's text again and show what it says."""
        self._timer.stop()
        if self._editor is None:
            self._layout = None
            self.canvas.set_layout(None, None)
            self._show_empty("Open or start a Leopard program to design its window.", can_add=False)
            return
        text = self._editor.toPlainText()
        try:
            layout = read_layout(text)
        except LeopardSyntaxError as exc:
            # Keep showing the last good picture, but let nothing be changed through
            # it: it no longer matches the text.
            self._layout = None
            self.canvas.set_editable(False)
            self._show_banner(f"Line {exc.line}: {exc.message}. The design will follow again once that is fixed.")
            self._refresh_properties()
            return
        except LayoutError:
            self._layout = None
            self.canvas.set_layout(None, None)
            blank = self._has_no_statements(text)
            self._show_empty(
                "This program has no window yet."
                if blank
                else "This program is a plain script with no window, so there is nothing to design.",
                can_add=blank,
            )
            self._refresh_properties()
            return
        self._layout = layout
        self.banner.hide()
        self.pages.setCurrentIndex(0)
        self.canvas.set_layout(layout, FormPreview(layout, self._base_dir()))
        self.canvas.set_editable(True)
        self._refresh_properties()

    @staticmethod
    def _has_no_statements(text: str) -> bool:
        try:
            tokens = tokenize(text)
        except LeopardSyntaxError:
            return False
        return all(t.type in (TokenType.NEWLINE, TokenType.EOF) for t in tokens)

    def _show_empty(self, message: str, can_add: bool) -> None:
        self.banner.hide()
        self.empty_label.setText(message)
        self.add_window_button.setVisible(can_add)
        self.pages.setCurrentIndex(1)

    def _show_banner(self, message: str) -> None:
        self.banner.setText(message)
        self.banner.setStyleSheet("background: #f6d9a8; color: #3a2a00;")
        self.banner.show()

    def _show_problem(self, message: str) -> None:
        self._show_banner(message)
        QTimer.singleShot(6000, lambda: self._layout is not None and self.banner.hide())

    def _refresh_properties(self) -> None:
        self.menus_button.setEnabled(self._layout is not None)
        self.align_button.setEnabled(self._alignable() >= 1)
        self.tab_order_button.setEnabled(self._layout is not None and len(self._layout.tab_order()) >= 2)
        self.stack_button.setEnabled(self._stackable() >= 1)
        if self._layout is None:
            self.properties_heading.setText("")
            self.properties.show_rows([])
            return
        heading, rows = rows_for(self._layout, self.canvas.selection())
        selection = self.canvas.selection()
        self.properties.subject = selection[0] if len(selection) == 1 else ""
        self.properties_heading.setText(heading)
        self.properties.show_rows(rows)

    # -- changing the program -----------------------------------------------------

    def _current(self) -> Optional[WindowLayout]:
        """The layout, if it still describes the editor's text exactly; else None (and
        the picture is brought up to date, so the user can try again on what is there)."""
        if self._editor is None:
            return None
        if self._layout is None or self._layout.source != self._editor.toPlainText():
            self.reload()
            return None
        return self._layout

    def _apply(self, make_text: Callable[[WindowLayout], str], select: Optional[list[str]] = None) -> bool:
        """Change the program: `make_text(layout)` returns the whole new text."""
        layout = self._current()
        if layout is None:
            return False
        try:
            new_text = make_text(layout)
            read_layout(new_text)  # never write a text the designer could not read back
        except (LayoutError, LeopardSyntaxError) as exc:
            self._show_problem(str(exc))
            self.reload()
            return False
        replace_text(self._editor, new_text)
        self.reload()
        if select is not None:
            self.canvas.select(select)
        return True

    def add_window(self) -> None:
        if self._editor is None:
            return
        text = self._editor.toPlainText()
        if text and not text.endswith("\n"):
            text += "\n"
        replace_text(self._editor, text + NEW_WINDOW)
        self.reload()

    def _on_geometry(self, changes: dict) -> None:
        def make(layout: WindowLayout) -> str:
            edits = []
            for name, (x, y, w, h) in changes.items():
                edits += layout.set_geometry(name, x, y, w, h)
            return apply_edits(layout.source, edits)

        self._apply(make)

    def _on_window_size(self, width: int, height: int) -> None:
        self._apply(lambda layout: apply_edits(layout.source, layout.set_window(width=width, height=height)))

    def _on_tool_current(self, item: Optional[QListWidgetItem]) -> None:
        """Take the highlighted kind in hand, and say what to do with it."""
        kind = item.data(Qt.ItemDataRole.UserRole) if item is not None else ""
        if kind in COMPONENT_KINDS:
            self.canvas.arm(None)
            self.tool_hint.setText(f"Click '{kind}' in the toolbox to add one. It has no place on the window.")
        elif kind:
            self.canvas.arm(kind)
            self.tool_hint.setText(
                f"Click on the window to place a {kind}, or drag to draw it at a size. Esc puts it down."
            )
        else:
            self.canvas.arm(None)
        self.tool_hint.setVisible(bool(kind) and self._layout is not None)

    def _on_tool_clicked(self, item: QListWidgetItem) -> None:
        kind = item.data(Qt.ItemDataRole.UserRole)
        if kind in COMPONENT_KINDS:
            # A component has no place on the window, so there is nothing to draw.
            self.add_control(kind)
            self.toolbox.setCurrentRow(0)
            self.canvas.arm(None)
        else:
            self.canvas.arm(kind or None)

    def _on_tool_double_clicked(self, item: QListWidgetItem) -> None:
        kind = item.data(Qt.ItemDataRole.UserRole)
        if kind and kind not in COMPONENT_KINDS:
            self.add_control(kind)
            self.toolbox.setCurrentRow(0)
            self.canvas.arm(None)

    def _on_draw(self, kind: str, x: int, y: int, w: int, h: int) -> None:
        default_w, default_h = DEFAULT_SIZES.get(kind, (100, 24))
        self.add_control(kind, x, y, w or default_w, h or default_h)

    def add_control(
        self, kind: str, x: Optional[int] = None, y: Optional[int] = None, w: Optional[int] = None, h: Optional[int] = None
    ) -> Optional[str]:
        """Add a control of `kind`; returns its name. With no place given, it goes in
        the middle of the window (as a double-click in the toolbox does in Visual
        Basic), stepped clear of anything already exactly there."""
        layout = self._current()
        if layout is None:
            return None
        name = layout.unused_name(kind)
        default_w, default_h = DEFAULT_SIZES.get(kind, (100, 24))
        if x is None or y is None:
            x = max(0, snap((layout.width - (w or default_w)) / 2))
            y = max(0, snap((layout.height - (h or default_h)) / 2))
            taken = {(c.x, c.y) for c in layout.controls}
            while (x, y) in taken:
                x += 15
                y += 15
        caption = DEFAULT_CAPTIONS.get(kind) if kind in CAPTION_KINDS else None
        ok = self._apply(
            lambda lay: apply_edits(
                lay.source, lay.add_control(kind, name, caption, x, y, w or default_w, h or default_h)
            ),
            select=[name],
        )
        return name if ok else None

    def delete_selected(self) -> None:
        layout = self._current()
        names = self.canvas.selection()
        if layout is None or not names:
            return
        with_code_lines = 0
        elsewhere: list[int] = []
        for name in names:
            item = layout.control(name)
            own = {p.line for p in item.properties.values()} | set(item.handlers.values())
            with_code_lines += len(own)
            elsewhere += [line for line in layout.references(name) if line not in own]
        with_code = True
        if with_code_lines or elsewhere:
            with_code = self.ask_delete(names, bool(with_code_lines), sorted(set(elsewhere)))
            if with_code is None:
                return

        def make(lay: WindowLayout) -> str:
            text = lay.source
            for name in names:
                current = read_layout(text)
                text = apply_edits(text, current.delete_control(name, with_code=with_code))
            return text

        self._apply(make, select=[])

    # -- tab order ----------------------------------------------------------------

    def edit_tab_order(self) -> None:
        """Open the tab-order editor, and write the order it comes back with."""
        layout = self._current()
        if layout is None:
            return
        stops = layout.tab_order()
        if len(stops) < 2:
            self._show_problem("This window has fewer than two controls for the Tab key to stop at.")
            return
        entries = []
        for name in stops:
            item = layout.control(name)
            caption = f' "{item.caption}"' if item.caption and item.kind != "bmpbutton" else ""
            entries.append((name, f"{name}   ({item.kind}{caption})"))
        names = self.ask_tab_order(entries, layout.reading_order())
        if names is not None:
            self.set_tab_order(names)

    def ask_tab_order(self, entries: list[tuple[str, str]], reading_order: list[str]) -> Optional[list[str]]:
        dialog = TabOrderDialog(entries, reading_order, self)
        if dialog.exec() != TabOrderDialog.DialogCode.Accepted:
            return None
        return dialog.names()

    def set_tab_order(self, names: list[str]) -> bool:
        """Make the Tab key visit the controls in this order, as one undo step."""
        return self._apply(lambda layout: apply_edits(layout.source, layout.set_tab_order(names)))

    # -- front and back -----------------------------------------------------------

    def _stackable(self) -> int:
        """How many of the selected things are controls on the window (not components)."""
        if self._layout is None:
            return 0
        selected = set(self.canvas.selection())
        return sum(1 for item in self._layout.controls if item.name in selected and not item.is_component)

    def _make_stack_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu("Front / back", parent)
        actions = []
        for how, label, single in STACK_MENU:
            action = menu.addAction(label)
            action.triggered.connect(lambda _checked=False, how=how: self.restack_selected(how))
            actions.append((action, single))

        def enable() -> None:
            count = self._stackable()
            for action, single in actions:
                action.setEnabled(count == 1 if single else count >= 1)

        menu.aboutToShow.connect(enable)
        enable()
        return menu

    def restack_selected(self, how: str) -> bool:
        """Bring the selected controls forward or send them back (see
        `WindowLayout.restack`), as one undo step."""
        names = self.canvas.selection()
        return self._apply(lambda layout: apply_edits(layout.source, layout.restack(names, how)), select=names)

    # -- aligning -----------------------------------------------------------------

    def _alignable(self) -> int:
        """How many of the selected controls can be moved (so can be aligned)."""
        if self._layout is None:
            return 0
        selected = set(self.canvas.selection())
        return sum(
            1 for item in self._layout.controls
            if item.name in selected and not item.is_component and not item.locked
        )

    def _make_align_menu(self, parent: QWidget) -> QMenu:
        """The Align menu. Each entry is enabled, when the menu opens, only if enough
        movable controls are selected for it."""
        menu = QMenu("Align", parent)
        actions = {}
        for entry in ALIGN_MENU:
            if entry is None:
                menu.addSeparator()
                continue
            how, label = entry
            action = menu.addAction(label)
            action.triggered.connect(lambda _checked=False, how=how: self.align_selected(how))
            actions[how] = action

        def enable() -> None:
            count = self._alignable()
            for how, action in actions.items():
                action.setEnabled(count >= ALIGNMENTS[how])

        menu.aboutToShow.connect(enable)
        enable()
        return menu

    def align_selected(self, how: str) -> bool:
        """Line up the selected controls (see `WindowLayout.align`), as one undo step."""
        names = self.canvas.selection()
        return self._apply(lambda layout: apply_edits(layout.source, layout.align(names, how)), select=names)

    # -- copy, cut and paste ------------------------------------------------------

    def copy_selected(self) -> bool:
        """Put the selected controls on the clipboard. Returns whether anything went.

        They go as Leopard controls, for pasting into a designer, and as the text of
        their declarations, for pasting anywhere else. Event handlers are not copied.
        """
        layout = self._current()
        names = self.canvas.selection()
        if layout is None or not names:
            return False
        copies, notes = layout.copy_controls(names)
        if notes:
            self._show_problem(". ".join(notes) + ".")
        if not copies:
            return False
        wanted = {copy["name"] for copy in copies}
        lines = [layout.source.splitlines()[item.line - 1].strip() for item in layout.controls if item.name in wanted]
        data = QMimeData()
        data.setData(CLIPBOARD_FORMAT, json.dumps(copies).encode("utf-8"))
        data.setText("\n".join(lines))
        QGuiApplication.clipboard().setMimeData(data)
        return True

    def cut_selected(self) -> None:
        """Copy the selected controls, then delete them (asking about their code as
        Delete does). Nothing is deleted that could not be copied."""
        layout = self._current()
        if layout is None:
            return
        names = self.canvas.selection()
        copies, _notes = layout.copy_controls(names)
        if len(copies) != len(names):
            self.copy_selected()  # says which could not be copied
            return
        if self.copy_selected():
            self.delete_selected()

    def can_paste(self) -> bool:
        data = QGuiApplication.clipboard().mimeData()
        return data is not None and data.hasFormat(CLIPBOARD_FORMAT)

    def paste(self) -> list[str]:
        """Add the controls on the clipboard to this window, under new names, and
        select them. Returns the new names (none if there was nothing to paste)."""
        if self._current() is None:
            return []
        data = QGuiApplication.clipboard().mimeData()
        if data is None or not data.hasFormat(CLIPBOARD_FORMAT):
            self._show_problem("There are no copied controls to paste.")
            return []
        try:
            copies = json.loads(bytes(data.data(CLIPBOARD_FORMAT)).decode("utf-8"))
        except ValueError:
            copies = None
        new_names: list[str] = []

        def make(layout: WindowLayout) -> str:
            edits, names = layout.paste_controls(copies)
            new_names.extend(names)
            return apply_edits(layout.source, edits)

        if not self._apply(make, select=[]):
            return []
        self.canvas.select(new_names)
        self.canvas.setFocus()
        return new_names

    def ask_delete(self, names: list[str], has_code: bool, elsewhere: list[int]) -> Optional[bool]:
        """Ask what to do about the code that goes with the controls being deleted.
        Returns True (delete it too), False (leave it), or None (cancel)."""
        what = f"'{names[0]}'" if len(names) == 1 else f"these {len(names)} things"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Delete")
        text = f"Delete {what}?"
        if has_code:
            text += "\n\nThe program has event handlers or property lines for it."
        if elsewhere:
            shown = ", ".join(str(n) for n in elsewhere[:8]) + ("..." if len(elsewhere) > 8 else "")
            text += f"\n\nIt is also used on line {shown}. Those lines will be left as they are and will need changing."
        box.setText(text)
        with_code = box.addButton("Delete with its code" if has_code else "Delete", QMessageBox.ButtonRole.AcceptRole)
        only = box.addButton("Delete the control only", QMessageBox.ButtonRole.DestructiveRole) if has_code else None
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is with_code:
            return True
        if only is not None and box.clickedButton() is only:
            return False
        return None

    def rename(self, old: str, new: str) -> bool:
        return self._apply(lambda layout: apply_edits(layout.source, layout.rename(old, new)), select=[new])

    def _on_property_edit(self, key: str, value: object) -> None:
        names = self.canvas.selection()

        def make(layout: WindowLayout) -> str:
            if not names and key.startswith("prop:"):
                if value is None:
                    edits = layout.remove_window_property(key[5:])
                else:
                    edits = layout.set_window_property(key[5:], value)
            elif not names:
                edits = layout.set_window(**{key: value})
            elif key == "caption":
                edits = layout.set_caption(names[0], value)
            elif key in ("x", "y", "w", "h"):
                edits = layout.set_geometry(names[0], **{key: value})
            elif value is None:
                edits = layout.remove_property(names[0], key[5:])
            else:
                edits = layout.set_property(names[0], key[5:], value)
            return apply_edits(layout.source, edits)

        if key == "name" and names:
            ok = self.rename(names[0], str(value))
        else:
            ok = self._apply(make)
        if not ok:
            self._refresh_properties()

    def edit_menus(self) -> None:
        """Open the menu editor, and write what it comes back with into the program."""
        layout = self._current()
        if layout is None:
            return
        specs = self.ask_menus(layout.menu_specs(), layout.names())
        if specs is not None:
            self.set_menus(specs)

    def ask_menus(self, specs: list[MenuSpec], taken: set[str]) -> Optional[list[MenuSpec]]:
        dialog = MenuEditorDialog(specs, taken, self)
        if dialog.exec() != MenuEditorDialog.DialogCode.Accepted:
            return None
        return dialog.specs()

    def set_menus(self, specs: list[MenuSpec]) -> bool:
        layout = self._current()
        if layout is None:
            return False
        remove_handlers = True
        try:
            gone = layout.removed_menu_handlers(specs)
        except LayoutError:
            gone = {}
        if gone:
            answer = self.ask_delete(sorted(gone), True, [])
            if answer is None:
                return False
            remove_handlers = answer
        return self._apply(
            lambda lay: apply_edits(lay.source, lay.set_menus(specs, remove_handlers=remove_handlers))
        )

    def go_to_code(self, name: str) -> None:
        """Show the control's event handler in the editor, writing one if there is none.
        A kind with no events of its own is shown at its declaration."""
        layout = self._current()
        if layout is None:
            return
        try:
            edits, line = layout.add_handler(name)
        except LayoutError:
            edits, line = [], layout.control(name).line
        if edits and not self._apply(lambda lay: apply_edits(lay.source, edits), select=[name]):
            return
        if self._editor is not None:
            block = self._editor.document().findBlockByNumber(line - 1)
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            self._editor.setTextCursor(cursor)
            self._editor.centerCursor()
            self._editor.setFocus()
        self.code_requested.emit(line)

    def _on_context_menu(self, name: str, position: QPoint) -> None:
        if self._layout is None:
            return
        menu = QMenu(self)
        if not name:
            paste = menu.addAction("Paste")
            paste.setEnabled(self.can_paste())
            menu.addSeparator()
            menus = menu.addAction("Menus...")
            tab_order = menu.addAction("Tab order...")
            tab_order.setEnabled(len(self._layout.tab_order()) >= 2)
            chosen = menu.exec(position)
            if chosen is menus:
                self.edit_menus()
            elif chosen is tab_order:
                self.edit_tab_order()
            elif chosen is paste:
                self.paste()
            return
        code = menu.addAction("Go to its code")
        rename = menu.addAction("Rename...")
        menu.addSeparator()
        cut = menu.addAction("Cut")
        copy = menu.addAction("Copy")
        paste = menu.addAction("Paste")
        paste.setEnabled(self.can_paste())
        delete = menu.addAction("Delete")
        menu.addSeparator()
        align = self._make_align_menu(menu)
        align.setEnabled(self._alignable() >= 1)
        menu.addMenu(align)
        stack = self._make_stack_menu(menu)
        stack.setEnabled(self._stackable() >= 1)
        menu.addMenu(stack)
        chosen = menu.exec(position)
        if chosen is cut:
            self.cut_selected()
        elif chosen is copy:
            self.copy_selected()
        elif chosen is paste:
            self.paste()
        elif chosen is code:
            self.go_to_code(name)
        elif chosen is rename:
            new, ok = QInputDialog.getText(self, "Rename", f"New name for '{name}':", text=name)
            if ok and new.strip() and new.strip() != name:
                self.rename(name, new.strip())
        elif chosen is delete:
            self.delete_selected()
