"""LeopardLanguageProvider: wires the standalone `leopard-lang` package into the IDE.

This is integration only — everything it calls into (the lexer/parser/interpreter,
the GUI runtime) was already built and proven standalone via `leopard run` before
this file existed (see LANGUAGES/Leopard/IMPLEMENTATION_PLAN.md, Phases 0-8). The
one new thing Phase 9 adds: passing the IDE's own already-running QApplication into
`run_window()` so a GUI Leopard program reuses the IDE's event loop instead of
spawning a second one.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional

from PyQt6.QtCore import QEventLoop, QProcess
from PyQt6.QtGui import QSyntaxHighlighter, QTextDocument
from PyQt6.QtWidgets import QApplication

from leopard_ide.app.language import LanguageProvider
from leopard_ide.app.syntax import HighlightRule, RuleBasedHighlighter, keyword_rule
from leopard_ide.app.themes import SyntaxColors
from leopard_lang.errors import LeopardError
from leopard_lang.interpreter import interpret
from leopard_lang.lexer import tokenize
from leopard_lang.modules import ModuleLoader
from leopard_lang.parser import parse
from leopard_lang.tokens import KEYWORDS

if TYPE_CHECKING:
    from leopard_ide.app.terminal import TerminalPane

# Turtle graphics commands (GRAMMAR.md §10) and builtins (§12) get their own
# color, layered on top of the general keyword rule below (rules are applied in
# order, later rules win on overlapping spans — see app/syntax.py). Hand-listed
# here rather than imported from `leopard_lang.parser`'s private categorization
# sets, matching every other fork's convention of its own KEYWORDS/BUILTINS
# constants (e.g. BLISS/euphoria_language.py) — those forks wrap an external
# interpreter with no importable token list at all, but the convention of
# keeping the highlighter's word lists self-contained here still applies.
_BUILTINS_AND_COMMANDS = [
    # turtle graphics (§10)
    "up", "down", "home", "go", "goto", "place", "turn", "north", "fill",
    "pen", "size", "font", "text", "backcolor", "box", "boxfilled",
    "circle", "circlefilled", "ellipse", "ellipsefilled", "drawbmp",
    # builtins (§12)
    "str", "num", "notice", "confirm", "ask", "beep", "date", "time",
    "write_file", "append_file", "read_file", "delete_file", "make_dir",
    "remove_dir", "file_exists", "open_file_dialog", "save_file_dialog",
    "color_dialog", "font_dialog", "open_url", "open_email", "run_program",
    "ascii", "set_cursor", "close_window", "maximize_window", "minimize_window",
    "play_sound", "stop_sound", "play_music", "stop_music", "pause_music",
    "download_file",
    # hex / bitwise / NMEA 0183 / serial (§17)
    "hex", "from_hex", "bit_and", "bit_or", "bit_xor", "nmea_checksum",
    "nmea_valid", "list_serial_ports",
]


def _leopard_rules() -> List[HighlightRule]:
    return [
        keyword_rule(list(KEYWORDS.keys()), "keyword"),
        keyword_rule(_BUILTINS_AND_COMMANDS, "builtin"),
        HighlightRule(re.compile(r"\b\d+\.?\d*\b"), "number"),
        HighlightRule(re.compile(r"\.\w+"), "identifier"),  # .property access
        # GRAMMAR.md §4 operators/punctuation, minus '.' (handled above, as
        # part of property access rather than a bare operator)
        HighlightRule(re.compile(r"[+\-*/%^&=<>()\[\],:]"), "operator"),
        HighlightRule(re.compile(r'"(?:\\.|[^"\\])*"'), "string"),
        HighlightRule(re.compile(r"#.*"), "comment"),
    ]


class LeopardHighlighter(RuleBasedHighlighter):
    def __init__(self, document: QTextDocument, syntax_colors: SyntaxColors):
        super().__init__(document, syntax_colors, _leopard_rules())


class _TerminalStdout:
    """Adapts a TerminalPane to the text-stream interface `print()` writes to.

    A bare (no-window) program's output is its only visible result, and
    `leo_print` (builtins_core.py) is plain Python `print()` — correct for
    `leopard run` on a real terminal, but with nowhere to go when the IDE has
    no controlling terminal of its own (e.g. launched from a desktop icon).
    Swapping this in for the duration of `interpret()` is what makes that
    output land in the terminal pane instead.

    `print()` issues one write() per fragment plus a separate one for the
    trailing "\\n", so fragments are buffered until a full line is seen —
    TerminalPane.write() always starts a new line, so writing partial
    fragments directly would fragment single print() calls across lines.
    """

    def __init__(self, terminal: "TerminalPane") -> None:
        self._terminal = terminal
        self._buffer = ""

    def write(self, text: str) -> int:
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._terminal.write(line)
        return len(text)

    def flush(self) -> None:
        if self._buffer:
            self._terminal.write(self._buffer)
            self._buffer = ""


class _TerminalStdin:
    """Adapts a TerminalPane's input line to the readline() interface
    Python's builtin `input()` needs — the counterpart to `_TerminalStdout`
    for `leo_input` (builtins_core.py), which is plain `input()`.

    `interpret()` runs synchronously on the GUI thread (see `_run_code()` in
    main_window.py), so this can't just call a blocking read — that would
    freeze the whole IDE, including the input line the user needs to type
    into. Instead it runs a nested QEventLoop, which keeps Qt's event
    processing (and so the input line) alive while sitting still until the
    terminal's `command_entered` signal fires for the next line typed in.
    """

    def __init__(self, terminal: "TerminalPane") -> None:
        self._terminal = terminal

    def readline(self, *_args: object) -> str:
        loop = QEventLoop()
        received: List[str] = []

        def _capture(text: str) -> None:
            received.append(text)
            loop.quit()

        connection = self._terminal.command_entered.connect(_capture)
        try:
            loop.exec()
        finally:
            self._terminal.command_entered.disconnect(connection)
        return f"{received[0]}\n" if received else ""


class LeopardLanguageProvider(LanguageProvider):
    _build_process: Optional[QProcess] = None  # the running PyInstaller build, if any

    @property
    def name(self) -> str:
        return "Leopard"

    @property
    def file_extensions(self) -> List[str]:
        return [".lep"]

    def create_highlighter(
        self, document: QTextDocument, syntax_colors: SyntaxColors
    ) -> Optional[QSyntaxHighlighter]:
        return LeopardHighlighter(document, syntax_colors)

    def run(self, source: str, terminal: "TerminalPane", source_path: Optional[Path] = None) -> None:
        try:
            program = parse(tokenize(source))
        except LeopardError as exc:
            terminal.write(f"{exc}\n")
            return
        # Files brought in with `use` are looked for beside the saved file; a
        # program that has never been saved has no such place (the interpreter
        # says so if it has a `use` line).
        loader = ModuleLoader.from_directory(source_path.parent) if source_path is not None else None

        try:
            if program.window is not None:
                from leopard_lang.gui.app_host import run_window

                run_window(
                    program,
                    existing_app=QApplication.instance(),
                    on_error=lambda exc: terminal.write(f"{exc}\n"),
                    module_loader=loader,
                )
            else:
                stdout = _TerminalStdout(terminal)
                stdin = _TerminalStdin(terminal)
                old_stdout, sys.stdout = sys.stdout, stdout
                old_stdin, sys.stdin = sys.stdin, stdin
                try:
                    interpret(program, module_loader=loader)
                finally:
                    stdout.flush()
                    sys.stdout = old_stdout
                    sys.stdin = old_stdin
                terminal.write("Program finished.\n")
        except LeopardError as exc:
            terminal.write(f"{exc}\n")

    def compile(
        self,
        source: str,
        name: str,
        output_dir: Path,
        terminal: "TerminalPane",
        source_path: Optional[Path] = None,
    ) -> None:
        # PyInstaller runs as a child process rather than in-process: a build takes
        # a minute or more, and running it on the IDE's own thread froze the window
        # with its log going to the IDE's (usually invisible) stderr. Here its
        # output streams into the console line by line as it works.
        if self._build_process is not None:
            terminal.write("A build is already running — wait for it to finish.\n")
            return

        try:
            from leopard_lang.build import prepare_build, pyinstaller_missing_message
        except ImportError:
            terminal.write("Compiling needs the 'build' extra: pip install -e '.[build]'\n")
            return
        # A packaged IDE cannot build: its `sys.executable` is the IDE itself, not a Python.
        if getattr(sys, "frozen", False) or importlib.util.find_spec("PyInstaller") is None:
            terminal.write(f"{pyinstaller_missing_message()}\n")
            return

        work_dir = tempfile.TemporaryDirectory()
        try:
            args, exe_path = prepare_build(
                source, name, output_dir, Path(work_dir.name),
                source_path.parent if source_path is not None else None,
            )
        except LeopardError as exc:
            work_dir.cleanup()
            terminal.write(f"{exc}\n")
            return

        terminal.write(f"Compiling {name} with PyInstaller (this can take a minute or two)...\n")
        process = QProcess()
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        pending = [""]  # partial line carried between reads

        def on_output() -> None:
            text = pending[0] + bytes(process.readAllStandardOutput()).decode(errors="replace")
            *lines, pending[0] = text.split("\n")
            for line in lines:
                if line.strip():
                    terminal.write(line.rstrip())

        def on_finished(exit_code: int, exit_status: QProcess.ExitStatus) -> None:
            on_output()
            if pending[0].strip():
                terminal.write(pending[0].rstrip())
            self._build_process = None
            work_dir.cleanup()
            if exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0 and exe_path.exists():
                terminal.write(f"\nBuild succeeded. Executable: {exe_path}\n")
            else:
                terminal.write(f"\nBuild failed (PyInstaller exit code {exit_code}) — see the log above.\n")

        def on_error(error: QProcess.ProcessError) -> None:
            if error == QProcess.ProcessError.FailedToStart:
                self._build_process = None
                work_dir.cleanup()
                terminal.write(f"Build failed: couldn't start {sys.executable}\n")

        process.readyReadStandardOutput.connect(on_output)
        process.finished.connect(on_finished)
        process.errorOccurred.connect(on_error)
        self._build_process = process  # keep a reference so it isn't garbage-collected
        process.start(sys.executable, ["-m", "PyInstaller", *args])
