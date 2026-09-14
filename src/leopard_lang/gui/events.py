"""`on click`/`change`/`select` -> Qt signal wiring (GRAMMAR.md §9).

Targets are either a control widget or, since Phase 5, a menu `item`/`checkitem`
`QAction` (GRAMMAR.md §8) — an item's `on click` and a checkitem's `on change` work
the same way a button's/checkbox's do, just on a different Qt class. Since Phase 7,
`on change page` (GRAMMAR.md §11) works the same way too — `page` is just a QTextEdit,
same as `textedit`, so `on change` fires on its `textChanged` signal.

`on close` has no target widget (it's window-level) and is handled separately by
`window_builder.LeopardWindow.closeEvent`, not here.

`on mousemove` (Phase 16) is the one event here with no Qt signal of its own to hook —
`TurtleCanvas.mouseMoved` (turtle_canvas.py) is a custom `pyqtSignal` the canvas emits from
its `mouseMoveEvent` override, wired the same way as every native Qt signal below.

`on receive`/`on disconnect`/`on tick` (Phase 17) target a component (components.py), which
names the signal behind each event it supports in its own `events` table.

A runtime error inside a handler can't propagate: the handler runs inside a Qt signal, and
PyQt6 aborts the whole process on an exception escaping a slot — which, run from the IDE,
takes the IDE down with it. `run_handler` hands the error to `LeopardWindow.fail` instead,
which stops the program the way GRAMMAR.md §16 says every error does.
"""

from __future__ import annotations

from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QCheckBox, QComboBox, QListWidget, QPushButton, QRadioButton, QTextEdit

from .. import ast_nodes as ast
from ..environment import Environment
from ..errors import LeopardRuntimeError
from ..interpreter import Interpreter
from .components import LeopardComponent
from .turtle_canvas import TurtleCanvas


def wire_event_handler(
    handler: ast.EventHandler, interpreter: Interpreter, env: Environment, window
) -> None:
    if handler.target is None:
        raise LeopardRuntimeError(handler.line, f"'on {handler.event}' needs a control name")
    if not env.has(handler.target):
        raise LeopardRuntimeError(handler.line, f"'{handler.target}' is not a declared control")
    target = env.get(handler.target, handler.line)

    def run_handler(*_qt_args: object) -> None:
        if window.leo_error is not None:
            return  # the program already stopped on an error
        try:
            interpreter._exec_block(handler.body, env)
        except LeopardRuntimeError as exc:
            window.fail(exc)

    if isinstance(target, LeopardComponent):
        signal_name = target.events.get(handler.event)
        if signal_name is None:
            raise LeopardRuntimeError(
                handler.line, f"'on {handler.event}' is not an event a {target.kind} has"
            )
        getattr(target, signal_name).connect(run_handler)
    elif handler.event == "click":
        if isinstance(target, (QPushButton, QAction)):
            (target.clicked if isinstance(target, QPushButton) else target.triggered).connect(run_handler)
        else:
            raise LeopardRuntimeError(handler.line, "'on click' needs a button or menu item")
    elif handler.event == "change":
        if isinstance(target, (QCheckBox, QRadioButton)) or (
            isinstance(target, QAction) and target.isCheckable()
        ):
            target.toggled.connect(run_handler)
        elif isinstance(target, QComboBox):
            target.currentIndexChanged.connect(run_handler)
        elif isinstance(target, QTextEdit):
            target.textChanged.connect(run_handler)
        else:
            raise LeopardRuntimeError(
                handler.line,
                "'on change' needs a checkbox, radiobutton, combobox, checkitem, or page/textedit",
            )
    elif handler.event == "select":
        if isinstance(target, QListWidget):
            target.itemSelectionChanged.connect(run_handler)
        elif isinstance(target, QComboBox):
            target.currentIndexChanged.connect(run_handler)
        else:
            raise LeopardRuntimeError(handler.line, "'on select' needs a listbox or combobox")
    elif handler.event == "mousemove":
        if isinstance(target, TurtleCanvas):
            target.mouseMoved.connect(run_handler)
        else:
            raise LeopardRuntimeError(handler.line, "'on mousemove' needs a graphics control")
    elif handler.event in ("receive", "disconnect"):
        raise LeopardRuntimeError(
            handler.line, f"'on {handler.event}' needs a serialport, tcpclient, or udplistener"
        )
    elif handler.event == "tick":
        raise LeopardRuntimeError(handler.line, "'on tick' needs a timer")
    else:
        raise LeopardRuntimeError(handler.line, f"'on {handler.event}' is not supported here")
