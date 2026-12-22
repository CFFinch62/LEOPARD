"""The Properties window: what can be set on the selected control, and its present value.

`rows_for()` decides the rows (plain data, no widgets); `PropertiesTable` shows them and
reports an edit as `(key, value)`, already turned into the right kind of value. It makes
no change itself: the panel does, in the program's text.

Keys: `name`, `caption`, `x`, `y`, `w`, `h` for a control; `title`, `width`, `height`
for the window; `prop:<name>` for a `control.<name> = ...` line. A value of None for a
`prop:` key means "remove the line", which is what clearing the cell asks for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontDatabase
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from leopard_lang.layout import CAPTION_KINDS, ControlItem, WindowLayout

_COMMON = ["color", "background", "font", "fontsize", "bold", "italic", "underline", "enabled", "visible"]

# The `.property` lines the designer offers for each kind, in the order shown. A
# property the program already sets is shown whether or not it is listed here.
CONTROL_PROPERTIES = {
    "textbox": ["text"] + _COMMON,
    "textedit": ["text"] + _COMMON,
    "label": _COMMON,
    "button": _COMMON,
    "bmpbutton": ["enabled", "visible"],
    "checkbox": ["checked"] + _COMMON,
    "radiobutton": ["checked"] + _COMMON,
    "listbox": ["items", "selected"] + _COMMON,
    "combobox": ["items", "selected"] + _COMMON,
    "groupbox": _COMMON,
    "graphics": ["enabled", "visible"],
}

# The `window.<property> = ...` lines offered for the window itself.
WINDOW_PROPERTIES = ["background", "color", "font", "fontsize", "bold", "italic", "underline"]
_WINDOW_HINTS = {
    "background": "The window's colour, for example lightblue or #ffeecc. Not set: the usual grey",
    "color": "The colour of the text on the window (window.color in the code). Not set: the usual black",
    "font": "The font of the text on the window. Not set: the usual one",
    "fontsize": "The size, in points, of the text on the window. Not set: the usual size",
    "bold": "Whether the text on the window is bold. Not set: it is not",
    "italic": "Whether the text on the window is italic. Not set: it is not",
    "underline": "Whether the text on the window is underlined. Not set: it is not",
}
# The same for a control, whose text is as the window's unless it says otherwise.
_STYLE_HINTS = {
    "bold": "Whether its text is bold. Not set: as the window's",
    "italic": "Whether its text is italic. Not set: as the window's",
    "underline": "Whether its text is underlined. Not set: as the window's",
}

# How a property is named in the table, where that is plainer than its name in the
# code: the row "foreground" writes `<name>.color = ...`.
PROPERTY_LABELS = {"color": "foreground"}


def shown_name(prop: str) -> str:
    return PROPERTY_LABELS.get(prop, prop)


# Serial settings that are always one of a few values. The words come from the
# component itself (leopard_lang.gui.components), so the lists cannot drift from it.
STANDARD_BAUDS = [300, 1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600]
# The sizes offered for a font, in points. Any other may be typed.
FONT_SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72]


def choices_for(item: Optional[ControlItem], prop: str) -> tuple[list[str], dict[str, str], bool]:
    """`(choices, choice_values, free)` for a property that is picked from a list, or
    `([], {}, True)` for one that is simply typed. `item` is None for the window."""
    if prop == "fontsize" and not (item is not None and item.is_component):
        return [str(n) for n in FONT_SIZES], {}, True
    if item is None:
        return [], {}, True
    if item.kind == "serialport":
        from leopard_lang.gui import components

        if prop == "parity":
            return list(components._PARITIES), {}, False
        if prop == "flowcontrol":
            return list(components._FLOW_CONTROLS), {}, False
        if prop == "databits":
            return [str(n) for n in components._DATA_BITS], {}, False
        if prop == "stopbits":
            return [str(n) for n in components._STOP_BITS], {}, False
        if prop == "baud":
            return [str(n) for n in STANDARD_BAUDS], {}, True
        if prop == "device":
            try:
                return [str(port) for port in components.list_serial_ports()], {}, True
            except Exception:  # no serial support on this computer: it can still be typed
                return [], {}, True
    if prop == "selected" and item.kind in ("listbox", "combobox"):
        items = item.properties.get("items")
        if items is not None and items.literal and isinstance(items.value, list) and items.value:
            shown = {f"{n}: {show_value(text)}": str(n) for n, text in enumerate(items.value, start=1)}
            return list(shown), shown, True
    return [], {}, True


PROPERTY_TYPES = {
    "text": "str", "color": "color", "background": "color", "font": "font", "fontsize": "num", "title": "str",
    "checked": "bool", "enabled": "bool", "visible": "bool",
    "bold": "bool", "italic": "bool", "underline": "bool",
    "selected": "int", "items": "list",
}

_component_defaults: dict[str, dict[str, Any]] = {}


def component_properties(kind: str) -> dict[str, Any]:
    """A component kind's settable properties and their starting values, asked of the
    component itself (leopard_lang.gui.components) so this cannot drift from it."""
    if kind not in _component_defaults:
        from leopard_lang.gui.components import build_component

        holder = QObject()
        try:
            component = build_component(kind, holder)
            _component_defaults[kind] = {name: component.get_property(name) for name in component._setters}
        except Exception:
            _component_defaults[kind] = {}
        holder.deleteLater()
    return _component_defaults[kind]


def _type_of(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "num"
    if isinstance(value, list):
        return "list"
    return "str"


@dataclass
class Row:
    key: str
    label: str
    text: str
    type: str = "str"  # str | int | num | bool | list | name | color | font | file
    editable: bool = True
    hint: str = ""
    # Values to choose from in a drop-down, as shown; `choice_values` gives what one
    # stands for where that differs ("2: Banana" stands for "2"). With `free`, a
    # value that is not in the list may be typed as well.
    choices: list[str] = field(default_factory=list)
    choice_values: dict[str, str] = field(default_factory=dict)
    free: bool = True


def show_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    if isinstance(value, list):
        return ", ".join(show_value(v) for v in value)
    return str(value)


def parse_value(text: str, kind: str) -> Any:
    """What the user typed, as a value of the row's type. Raises ValueError with a
    message fit to show."""
    if kind == "bool":
        if text.strip().lower() in ("true", "false"):
            return text.strip().lower() == "true"
        raise ValueError("type true or false")
    if kind in ("int", "num"):
        try:
            number = float(text)
        except ValueError:
            raise ValueError(f"'{text}' is not a number") from None
        if number == int(number):
            return int(number)
        if kind == "int":
            raise ValueError("this needs a whole number")
        return number
    if kind == "list":
        return [part.strip() for part in text.split(",") if part.strip()]
    return text


def rows_for(layout: WindowLayout, names: list[str]) -> tuple[str, list[Row]]:
    """`(heading, rows)` for the selection: the window itself when nothing is selected."""
    if not names:
        rows = [
            Row("title", "title", layout.title),
            Row("width", "width", show_value(layout.width), "int"),
            Row("height", "height", show_value(layout.height), "int"),
        ]
        set_now = layout.window_properties
        for name in WINDOW_PROPERTIES + [p for p in set_now if p not in WINDOW_PROPERTIES and p != "title"]:
            prop = set_now.get(name)
            kind = PROPERTY_TYPES.get(name, "str")
            if prop is None:
                row = Row(f"prop:{name}", shown_name(name), "", kind, True, _WINDOW_HINTS.get(name, "Not set"))
            elif prop.literal:
                row = Row(f"prop:{name}", shown_name(name), show_value(prop.value), kind)
            else:
                row = Row(f"prop:{name}", shown_name(name), f"= {prop.value}", kind, False, "Set by a calculation in the code")
            row.choices, row.choice_values, row.free = choices_for(None, name)
            rows.append(row)
        return "Window", rows
    if len(names) > 1:
        return f"{len(names)} controls selected", []

    item = layout.control(names[0])
    rows = [Row("name", "name", item.name, "name")]
    if item.is_component:
        offered = component_properties(item.kind)
    else:
        if item.kind in CAPTION_KINDS:
            if item.kind == "bmpbutton":
                rows.append(Row("caption", "picture", item.caption or "", "file", True, "The picture's file"))
            else:
                rows.append(Row("caption", "caption", item.caption or ""))
        geometry = (item.x, item.y, item.w, item.h)
        for key, value in zip(("x", "y", "w", "h"), geometry):
            if value is None:
                rows.append(Row(key, key, "(calculated)", "num", False, "Set by a calculation in the code"))
            else:
                hint = "Another part of this control's place is calculated in the code" if item.locked else ""
                rows.append(Row(key, key, show_value(value), "num", not item.locked, hint))
        offered = {name: None for name in CONTROL_PROPERTIES.get(item.kind, [])}

    for name in list(offered) + [p for p in item.properties if p not in offered]:
        prop = item.properties.get(name)
        default = offered.get(name)
        kind = PROPERTY_TYPES.get(name) or (_type_of(default) if default is not None else "str")
        choices, choice_values, free = choices_for(item, name)
        if prop is None:
            hint = f"Starts as {show_value(default)}" if default not in (None, "") else "Not set"
            if name in PROPERTY_LABELS:
                hint = f"The colour of its text ({item.name}.{name} in the code). Not set"
            if name == "fontsize" and not item.is_component:
                hint = "The size of its text, in points. Not set: the usual size"
            if name in _STYLE_HINTS and not item.is_component:
                hint = _STYLE_HINTS[name]
            row = Row(f"prop:{name}", shown_name(name), "", kind, True, hint)
        elif prop.literal:
            row = Row(f"prop:{name}", shown_name(name), show_value(prop.value), _type_of(prop.value) if kind == "str" and not isinstance(prop.value, str) else kind)
        else:
            row = Row(f"prop:{name}", shown_name(name), f"= {prop.value}", kind, False, "Set by a calculation in the code")
        row.choices, row.choice_values, row.free = choices, choice_values, free
        rows.append(row)
    return f"{item.kind}  {item.name}", rows


class ButtonCell(QWidget):
    """A value to type over, with a button beside it that opens a chooser."""

    committed = pyqtSignal(str)

    def __init__(self, text: str, hint: str, button_hint: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.edit = QLineEdit(text, self)
        self.edit.setFrame(False)
        self.edit.setToolTip(hint)
        self.edit.setPlaceholderText("not set")
        self.button = QToolButton(self)
        self.button.setText("...")
        self.button.setToolTip(button_hint)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 0, 0, 0)
        row.setSpacing(3)
        row.addWidget(self.edit, 1)
        row.addWidget(self.button)
        self.edit.editingFinished.connect(lambda: self.committed.emit(self.edit.text()))


class ItemsDialog(QDialog):
    """The items of a listbox or combobox, one to a line."""

    def __init__(self, items: list[str], what: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(f"Items of {what}")
        self.resize(320, 300)
        hint = QLabel("One item on each line, in the order they are to be listed.", self)
        hint.setWordWrap(True)
        self.text = QPlainTextEdit("\n".join(items), self)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, parent=self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer = QVBoxLayout(self)
        outer.addWidget(hint)
        outer.addWidget(self.text, 1)
        outer.addWidget(buttons)

    def items(self) -> list[str]:
        return [line.strip() for line in self.text.toPlainText().splitlines() if line.strip()]


class ColorCell(QWidget):
    """A colour's cell: a swatch of it, its name or #rrggbb to type over, and a
    button that opens the colour picker."""

    committed = pyqtSignal(str)

    def __init__(self, text: str, hint: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.swatch = QLabel(self)
        self.swatch.setFixedSize(16, 16)
        self.edit = QLineEdit(text, self)
        self.edit.setFrame(False)
        self.edit.setToolTip(hint)
        self.edit.setPlaceholderText("not set")
        self.button = QToolButton(self)
        self.button.setText("...")
        self.button.setToolTip("Choose a colour")
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 0, 0, 0)
        row.setSpacing(3)
        row.addWidget(self.swatch)
        row.addWidget(self.edit, 1)
        row.addWidget(self.button)
        self.edit.editingFinished.connect(lambda: self.committed.emit(self.edit.text()))
        self._paint_swatch(text)

    def _paint_swatch(self, text: str) -> None:
        color = QColor(text.strip()) if text.strip() else QColor()
        if color.isValid():
            self.swatch.setStyleSheet(f"background-color: {color.name()}; border: 1px solid #808080;")
        else:  # nothing set, or something that is not a colour's name
            self.swatch.setStyleSheet("background: transparent; border: 1px dashed #808080;")


class PropertiesTable(QTableWidget):
    edit_requested = pyqtSignal(str, object)
    problem = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(0, 2, parent)
        self.setHorizontalHeaderLabels(["Property", "Value"])
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setStretchLastSection(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self._rows: list[Row] = []
        self._filling = False
        self.itemChanged.connect(self._on_item_changed)
        # The folder the program is saved in (None until it is), which a picture is
        # looked for in and its file name written relative to. The panel sets this.
        self.base_dir: Callable[[], Optional[Path]] = lambda: None
        # What the rows are of, for a dialog's title ("fruitList").
        self.subject = ""

    def show_rows(self, rows: list[Row], enabled: bool = True) -> None:
        self._filling = True
        try:
            self._rows = rows
            self.clearContents()
            self.setRowCount(len(rows))
            for index, row in enumerate(rows):
                label = QTableWidgetItem(row.label)
                label.setFlags(Qt.ItemFlag.ItemIsEnabled)
                label.setToolTip(row.hint)
                self.setItem(index, 0, label)
                editable = row.editable and enabled
                if row.type == "bool" and editable:
                    combo = QComboBox(self)
                    combo.addItems(["", "true", "false"])
                    combo.setCurrentText(row.text)
                    combo.setToolTip(row.hint)
                    combo.activated.connect(lambda _i, r=index, c=combo: self._commit(r, c.currentText()))
                    self.setCellWidget(index, 1, combo)
                    continue
                if row.choices and editable:
                    combo = QComboBox(self)
                    combo.setEditable(row.free)
                    shown = {value: text for text, value in row.choice_values.items()}
                    combo.addItem("")
                    combo.addItems(row.choices)
                    current = shown.get(row.text, row.text)
                    if combo.findText(current) < 0 and not row.free:
                        combo.addItem(current)  # what the code says, though it is not one of them
                    combo.setCurrentText(current)
                    combo.setToolTip(row.hint)
                    if row.free:
                        combo.lineEdit().setPlaceholderText("not set")
                        combo.lineEdit().editingFinished.connect(lambda r=index, c=combo: self._commit_combo(r, c))
                    combo.activated.connect(lambda _i, r=index, c=combo: self._commit_combo(r, c))
                    self.setCellWidget(index, 1, combo)
                    continue
                if row.type in ("file", "list") and editable:
                    what = "Choose a picture" if row.type == "file" else "Edit the items, one to a line"
                    cell = ButtonCell(row.text, row.hint, what, self)
                    cell.committed.connect(lambda text, r=index: self._commit(r, text))
                    chooser = self.choose_file if row.type == "file" else self.choose_items
                    cell.button.clicked.connect(lambda _checked=False, r=index, f=chooser: f(r))
                    self.setCellWidget(index, 1, cell)
                    continue
                if row.type == "color" and editable:
                    cell = ColorCell(row.text, row.hint, self)
                    cell.committed.connect(lambda text, r=index: self._commit(r, text))
                    cell.button.clicked.connect(lambda _checked=False, r=index: self.choose_color(r))
                    self.setCellWidget(index, 1, cell)
                    continue
                if row.type == "font" and editable:
                    combo = QComboBox(self)
                    combo.setEditable(True)
                    combo.addItem("")
                    combo.addItems(self.font_families())
                    combo.setCurrentText(row.text)
                    combo.setToolTip(row.hint)
                    combo.lineEdit().setPlaceholderText("not set")
                    combo.activated.connect(lambda _i, r=index, c=combo: self._commit(r, c.currentText()))
                    combo.lineEdit().editingFinished.connect(lambda r=index, c=combo: self._commit_combo(r, c))
                    self.setCellWidget(index, 1, combo)
                    continue
                value = QTableWidgetItem(row.text)
                value.setToolTip(row.hint)
                if editable:
                    value.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEditable)
                else:
                    value.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    value.setForeground(QColor(128, 128, 128))
                self.setItem(index, 1, value)
        finally:
            self._filling = False

    @staticmethod
    def font_families() -> list[str]:
        """The fonts on this computer, for the font list. Names that start with a
        dot or an at sign are the system's own and no use to a program."""
        return [name for name in QFontDatabase.families() if name[:1] not in (".", "@")]

    def choose_color(self, index: int) -> None:
        """Open the colour picker for the row, and enter what is chosen."""
        row = self._rows[index]
        chosen = self.pick_color(row.text, row.label)
        if chosen is not None:
            self._commit(index, chosen)

    def choose_file(self, index: int) -> None:
        """Open the file dialog for a picture row, and enter the file chosen: by a
        path from the program's own folder if it is in or under it, else in full."""
        row = self._rows[index]
        folder = self.base_dir()
        chosen = self.pick_file(row.text, folder)
        if not chosen:
            return
        path = Path(chosen)
        if folder is not None:
            try:
                path = path.resolve().relative_to(folder.resolve())
            except ValueError:
                pass  # somewhere else: keep the whole path
        self._commit(index, path.as_posix())

    def pick_file(self, current: str, folder: Optional[Path]) -> Optional[str]:
        """Ask for a picture file; returns its path, or None if the dialog is cancelled."""
        start = folder or Path.home()
        if current and (start / current).exists():
            start = start / current
        name, _filter = QFileDialog.getOpenFileName(
            self, "Choose a picture", str(start), "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.svg *.ico);;All files (*)"
        )
        return name or None

    def choose_items(self, index: int) -> None:
        """Open the list editor for an items row, and enter the list it comes back with."""
        row = self._rows[index]
        current = parse_value(row.text, "list")
        items = self.pick_items(current, self.subject or row.label)
        if items is None or items == current:
            return
        self.edit_requested.emit(row.key, items if items else None)

    def pick_items(self, current: list[str], what: str) -> Optional[list[str]]:
        """Ask for a list of items; returns it, or None if the dialog is cancelled."""
        dialog = ItemsDialog(current, what, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.items()

    def pick_color(self, current: str, what: str) -> Optional[str]:
        """Ask for a colour; returns it as #rrggbb, or None if the dialog is cancelled."""
        start = QColor(current.strip()) if current.strip() else QColor()
        color = QColorDialog.getColor(start if start.isValid() else QColor("#ffffff"), self, f"Choose the {what}")
        return color.name() if color.isValid() else None

    def _commit_combo(self, index: int, combo: QComboBox) -> None:
        try:
            text = combo.currentText()
        except RuntimeError:  # the row was redrawn (and this box deleted) by an earlier signal
            return
        if index < len(self._rows) and self.cellWidget(index, 1) is combo:
            # "2: Banana" in a list of a listbox's items stands for 2.
            self._commit(index, self._rows[index].choice_values.get(text, text))

    def row_text(self, key: str) -> Optional[str]:
        for row in self._rows:
            if row.key == key:
                return row.text
        return None

    def set_value(self, key: str, text: str) -> None:
        """Enter `text` for `key`, as typing it in the cell would."""
        for index, row in enumerate(self._rows):
            if row.key == key:
                self._commit(index, text)
                return
        raise KeyError(key)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if not self._filling and item.column() == 1:
            self._commit(item.row(), item.text())

    def _commit(self, index: int, text: str) -> None:
        row = self._rows[index]
        if text == row.text or not row.editable:
            return
        if row.key.startswith("prop:") and text.strip() == "":
            self.edit_requested.emit(row.key, None)
            return
        try:
            value = text.strip() if row.type == "name" else parse_value(text, row.type)
        except ValueError as exc:
            self.problem.emit(f"{row.label}: {exc}")
            self.show_rows(self._rows)  # put the old text back
            return
        if row.key == "prop:fontsize" and not 1 <= value <= 500:
            self.problem.emit(f"{row.label}: a size in points, from 1 to 500")
            self.show_rows(self._rows)
            return
        self.edit_requested.emit(row.key, value)
