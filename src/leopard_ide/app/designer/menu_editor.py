"""The menu editor: a window's menus as a tree to add to, rename, reorder and prune.

The dialog only edits a tree of `MenuSpec`. Nothing in the program changes until it
is accepted and the panel hands the tree to `WindowLayout.set_menus`.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from leopard_lang.layout import MenuSpec

_KIND_ROLE = Qt.ItemDataRole.UserRole
_ORIGINAL_ROLE = Qt.ItemDataRole.UserRole + 1
_HOLDERS = ("menu", "submenu")
_NAME_STEMS = {"menu": "menu", "submenu": "submenu", "item": "mnuItem", "checkitem": "mnuCheck"}
_TITLES = {"menu": "&Menu", "submenu": "Submenu", "item": "Item", "checkitem": "Check item"}


class MenuEditorDialog(QDialog):
    def __init__(self, specs: list[MenuSpec], taken_names: set[str], parent: Optional[QWidget] = None):
        """`taken_names`: every name the program already uses, so new entries avoid them."""
        super().__init__(parent)
        self.setWindowTitle("Menu Editor")
        self.resize(560, 420)
        self._taken = set(taken_names)

        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels(["Title  (& marks the shortcut letter)", "Name", "Kind"])
        self.tree.setColumnWidth(0, 260)
        self.tree.setColumnWidth(1, 150)
        for spec in specs:
            self.tree.addTopLevelItem(self._item_from(spec))
        self.tree.expandAll()

        buttons = QVBoxLayout()
        for label, slot in [
            ("Add Menu", lambda: self.add("menu")),
            ("Add Item", lambda: self.add("item")),
            ("Add Check Item", lambda: self.add("checkitem")),
            ("Add Submenu", lambda: self.add("submenu")),
            ("Add Separator", lambda: self.add("separator")),
            ("Move Up", lambda: self.move(-1)),
            ("Move Down", lambda: self.move(1)),
            ("Delete", self.delete_current),
        ]:
            button = QPushButton(label, self)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.addStretch(1)

        middle = QHBoxLayout()
        middle.addWidget(self.tree, 1)
        middle.addLayout(buttons)

        self.message = QLabel("Double-click a title or a name to change it.", self)
        self.message.setWordWrap(True)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(middle, 1)
        layout.addWidget(self.message)
        layout.addWidget(box)

    # -- the tree -----------------------------------------------------------------

    def _item_from(self, spec: MenuSpec) -> QTreeWidgetItem:
        item = self._new_item(spec.kind, spec.title, spec.name, spec.original_name)
        for child in spec.children:
            item.addChild(self._item_from(child))
        return item

    def _new_item(self, kind: str, title: str, name: str, original: Optional[str] = None) -> QTreeWidgetItem:
        separator = kind == "separator"
        item = QTreeWidgetItem(["――――――" if separator else title, "" if separator else name, kind])
        item.setData(0, _KIND_ROLE, kind)
        item.setData(0, _ORIGINAL_ROLE, original)
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if not separator:
            flags |= Qt.ItemFlag.ItemIsEditable
        item.setFlags(flags)
        return item

    @staticmethod
    def _kind(item: QTreeWidgetItem) -> str:
        return item.data(0, _KIND_ROLE)

    def _all_items(self) -> list[QTreeWidgetItem]:
        found: list[QTreeWidgetItem] = []

        def walk(item: QTreeWidgetItem) -> None:
            found.append(item)
            for index in range(item.childCount()):
                walk(item.child(index))

        for index in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(index))
        return found

    def _unused_name(self, kind: str) -> str:
        used = self._taken | {item.text(1) for item in self._all_items()}
        number = 1
        while f"{_NAME_STEMS[kind]}{number}" in used:
            number += 1
        return f"{_NAME_STEMS[kind]}{number}"

    # -- the buttons --------------------------------------------------------------

    def add(self, kind: str) -> Optional[QTreeWidgetItem]:
        """Add an entry of `kind`: a menu goes on the bar; anything else goes into the
        selected menu or submenu, or after the selected entry."""
        new = self._new_item(kind, _TITLES.get(kind, ""), "" if kind == "separator" else self._unused_name(kind))
        current = self.tree.currentItem()
        if kind == "menu":
            top = current
            while top is not None and top.parent() is not None:
                top = top.parent()
            index = self.tree.indexOfTopLevelItem(top) + 1 if top is not None else self.tree.topLevelItemCount()
            self.tree.insertTopLevelItem(index, new)
        elif current is None:
            self.message.setText("Add a menu first, then select it to put entries in it.")
            return None
        elif self._kind(current) in _HOLDERS:
            current.addChild(new)
            current.setExpanded(True)
        else:
            parent = current.parent()
            parent.insertChild(parent.indexOfChild(current) + 1, new)
        self.tree.setCurrentItem(new)
        return new

    def delete_current(self) -> None:
        current = self.tree.currentItem()
        if current is None:
            return
        parent = current.parent()
        if parent is None:
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(current))
        else:
            parent.removeChild(current)

    def move(self, delta: int) -> None:
        """Move the selected entry up or down among its neighbours."""
        current = self.tree.currentItem()
        if current is None:
            return
        parent = current.parent()
        if parent is None:
            index = self.tree.indexOfTopLevelItem(current)
            target = index + delta
            if 0 <= target < self.tree.topLevelItemCount():
                expanded = current.isExpanded()
                self.tree.takeTopLevelItem(index)
                self.tree.insertTopLevelItem(target, current)
                current.setExpanded(expanded)
        else:
            index = parent.indexOfChild(current)
            target = index + delta
            if 0 <= target < parent.childCount():
                expanded = current.isExpanded()
                parent.takeChild(index)
                parent.insertChild(target, current)
                current.setExpanded(expanded)
        self.tree.setCurrentItem(current)

    # -- the result ---------------------------------------------------------------

    def specs(self) -> list[MenuSpec]:
        def spec(item: QTreeWidgetItem) -> MenuSpec:
            kind = self._kind(item)
            if kind == "separator":
                return MenuSpec("separator")
            return MenuSpec(
                kind=kind,
                title=item.text(0),
                name=item.text(1).strip(),
                children=[spec(item.child(i)) for i in range(item.childCount())],
                original_name=item.data(0, _ORIGINAL_ROLE),
            )

        return [spec(self.tree.topLevelItem(i)) for i in range(self.tree.topLevelItemCount())]
