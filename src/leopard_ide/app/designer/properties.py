"""The Properties window: what can be set on the selected control, and its present value.

`rows_for()` decides the rows (plain data, no widgets); `PropertiesTable` shows them and
reports an edit as `(key, value)`, already turned into the right kind of value. It makes
no change itself: the panel does, in the program's text.

Keys: `name`, `caption`, `x`, `y`, `w`, `h` for a control; `title`, `width`, `height`
for the window; `prop:<name>` for a `control.<name> = ...` line. A value of None for a
`prop:` key means "remove the line", which is what clearing the cell asks for.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QAbstractItemView, QComboBox, QHeaderView, QTableWidget, QTableWidgetItem, QWidget

from leopard_lang.layout import CAPTION_KINDS, ControlItem, WindowLayout

_COMMON = ["color", "background", "font", "enabled", "visible"]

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

PROPERTY_TYPES = {
    "text": "str", "color": "str", "background": "str", "font": "str", "title": "str",
    "checked": "bool", "enabled": "bool", "visible": "bool",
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
    type: str = "str"  # str | int | num | bool | list | name
    editable: bool = True
    hint: str = ""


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
        return "Window", [
            Row("title", "title", layout.title),
            Row("width", "width", show_value(layout.width), "int"),
            Row("height", "height", show_value(layout.height), "int"),
        ]
    if len(names) > 1:
        return f"{len(names)} controls selected", []

    item = layout.control(names[0])
    rows = [Row("name", "name", item.name, "name")]
    if item.is_component:
        offered = component_properties(item.kind)
    else:
        if item.kind in CAPTION_KINDS:
            label = "picture" if item.kind == "bmpbutton" else "caption"
            rows.append(Row("caption", label, item.caption or ""))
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
        if prop is None:
            hint = f"Starts as {show_value(default)}" if default not in (None, "") else "Not set"
            rows.append(Row(f"prop:{name}", name, "", kind, True, hint))
        elif prop.literal:
            rows.append(Row(f"prop:{name}", name, show_value(prop.value), _type_of(prop.value) if kind == "str" and not isinstance(prop.value, str) else kind))
        else:
            rows.append(Row(f"prop:{name}", name, f"= {prop.value}", kind, False, "Set by a calculation in the code"))
    return f"{item.kind}  {item.name}", rows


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
        self.edit_requested.emit(row.key, value)
