"""The tab-order editor: the controls the Tab key stops at, as a list to rearrange.

The dialog only rearranges names. Nothing in the program changes until it is accepted
and the panel hands the order to `WindowLayout.set_tab_order`.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

_NAME_ROLE = Qt.ItemDataRole.UserRole


class TabOrderDialog(QDialog):
    def __init__(
        self,
        entries: list[tuple[str, str]],
        reading_order: list[str],
        parent: Optional[QWidget] = None,
    ):
        """`entries`: (name, description) for each tab stop, in the present order.
        `reading_order`: the same names row by row, for the button that offers it."""
        super().__init__(parent)
        self.setWindowTitle("Tab Order")
        self.resize(380, 400)
        self._descriptions = dict(entries)
        self._reading_order = list(reading_order)

        hint = QLabel(
            "The Tab key visits these controls from the top of the list down. "
            "Drag a control, or select it and use the buttons, to change the order.",
            self,
        )
        hint.setWordWrap(True)

        self.list = QListWidget(self)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.model().rowsMoved.connect(lambda *_args: self._renumber())
        self.list.currentRowChanged.connect(lambda _row: self._update_buttons())

        self.up_button = QPushButton("Move up", self)
        self.down_button = QPushButton("Move down", self)
        self.reading_button = QPushButton("Top to bottom", self)
        self.reading_button.setToolTip("Put them in reading order: row by row, left to right")
        self.up_button.clicked.connect(lambda: self.move(-1))
        self.down_button.clicked.connect(lambda: self.move(1))
        self.reading_button.clicked.connect(self.use_reading_order)
        side = QVBoxLayout()
        side.addWidget(self.up_button)
        side.addWidget(self.down_button)
        side.addSpacing(12)
        side.addWidget(self.reading_button)
        side.addStretch(1)

        middle = QHBoxLayout()
        middle.addWidget(self.list, 1)
        middle.addLayout(side)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, parent=self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        outer = QVBoxLayout(self)
        outer.addWidget(hint)
        outer.addLayout(middle, 1)
        outer.addWidget(buttons)

        self._fill([name for name, _description in entries])
        if self.list.count():
            self.list.setCurrentRow(0)
        self._update_buttons()

    def _fill(self, names: list[str]) -> None:
        self.list.clear()
        for name in names:
            item = QListWidgetItem()
            item.setData(_NAME_ROLE, name)
            self.list.addItem(item)
        self._renumber()

    def _renumber(self) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setText(f"{row + 1}.  {self._descriptions[item.data(_NAME_ROLE)]}")
        self._update_buttons()

    def _update_buttons(self) -> None:
        row = self.list.currentRow()
        self.up_button.setEnabled(row > 0)
        self.down_button.setEnabled(0 <= row < self.list.count() - 1)
        self.reading_button.setEnabled(self.names() != self._reading_order)

    def names(self) -> list[str]:
        """The order as it stands in the dialog."""
        return [self.list.item(row).data(_NAME_ROLE) for row in range(self.list.count())]

    def move(self, step: int) -> None:
        """Move the selected control one place up (-1) or down (+1)."""
        row = self.list.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)
        self._renumber()

    def use_reading_order(self) -> None:
        selected = self.list.currentItem().data(_NAME_ROLE) if self.list.currentItem() else None
        self._fill(self._reading_order)
        if selected in self._reading_order:
            self.list.setCurrentRow(self._reading_order.index(selected))
        self._update_buttons()
