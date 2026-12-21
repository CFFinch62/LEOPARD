"""QApplication lifecycle: own one when run standalone, reuse one when hosted.

This is the one mechanism `leopard run` (Phase 4, standalone) and the eventual IDE
integration (Phase 9) share, so GUI-runtime code never needs to know which is hosting
it — pass `existing_app=None` (or omit it) to own the loop; pass an app to reuse one.

A runtime error inside an event handler stops the program (GRAMMAR.md §16) but can't be
raised from inside Qt's loop. When this function owns the loop it re-raises that error
once the loop ends, so `leopard run` reports it like any other; a host passes `on_error`
to be told about it instead (the IDE writes it to its console).
"""

from __future__ import annotations

import sys
from typing import Callable, Optional

from PyQt6.QtWidgets import QApplication

from .. import ast_nodes as ast
from ..errors import LeopardRuntimeError
from .components import list_serial_ports
from ..interpreter import Interpreter
from ..modules import ModuleLoader
from .dialogs import build_gui_builtins
from .methods import MethodDispatcher
from .properties import PropertyDispatcher
from .sound import build_sound_builtins
from .window_builder import LeopardWindow, build_window_body


def run_window(
    program: ast.Program,
    *,
    existing_app: Optional[QApplication] = None,
    on_error: Optional[Callable[[LeopardRuntimeError], None]] = None,
    module_loader: Optional[ModuleLoader] = None,
) -> LeopardWindow:
    if program.window is None:
        raise LeopardRuntimeError(0, "run_window() needs a program with a window header")

    owns_app = existing_app is None
    app = existing_app if existing_app is not None else QApplication(sys.argv)

    window_decl = program.window
    window = LeopardWindow()
    window.setWindowTitle(window_decl.title)
    window.resize(int(window_decl.width), int(window_decl.height))

    interpreter = Interpreter(
        gui_properties=PropertyDispatcher(), gui_methods=MethodDispatcher(), module_loader=module_loader
    )
    interpreter.gui_builtins = build_gui_builtins(window)
    interpreter.gui_builtins.update(build_sound_builtins(window))
    interpreter.gui_builtins["list_serial_ports"] = list_serial_ports
    interpreter.globals.set("window", window)
    if on_error is not None:
        window.leo_error_reporter = on_error
    elif not owns_app:
        window.leo_error_reporter = lambda exc: print(exc, file=sys.stderr)

    try:
        # Modules load after the dialogs/sound builtins exist, so a module's own
        # top-level code and functions can use them like the main program does.
        interpreter.load_uses(program, interpreter.globals)
        build_window_body(window_decl, interpreter, interpreter.globals, window)
    except BaseException:
        # A port opened by setup code before the error mustn't stay open in a host process.
        window.shutdown_components()
        window.deleteLater()
        raise

    window.show()

    if owns_app:
        app.exec()
        if window.leo_error is not None:
            raise window.leo_error

    return window
