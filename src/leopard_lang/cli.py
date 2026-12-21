"""`leopard` console-script entry point: `leopard run <script.lep>`."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .errors import LeopardError
from .interpreter import interpret
from .lexer import tokenize
from .modules import ModuleLoader, collect_modules
from .parser import parse


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="leopard")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a .lep script")
    run_parser.add_argument("script", type=Path)
    run_parser.add_argument(
        "script_args", nargs=argparse.REMAINDER,
        help="Extra arguments passed through to the script, readable via command_line_args()",
    )

    check_parser = subparsers.add_parser(
        "check", help="Report syntax errors in a .lep script without running it"
    )
    check_parser.add_argument("script", type=Path)

    build_parser = subparsers.add_parser(
        "build", help="Compile a .lep script into a standalone executable"
    )
    build_parser.add_argument("script", type=Path)
    build_parser.add_argument(
        "-o", "--output", type=Path, default=Path("."), help="Output directory (default: .)"
    )
    build_parser.add_argument("-n", "--name", help="Executable name (default: script's filename)")

    args = parser.parse_args(argv)

    if args.command == "run":
        script_path = args.script.resolve()
        source = script_path.read_text(encoding="utf-8")
        try:
            program = parse(tokenize(source))
            # Relative paths in the script (play_sound, read_file, icons, ...) are
            # resolved against the script's own directory, not the shell's cwd.
            os.chdir(script_path.parent)
            loader = ModuleLoader.from_directory(script_path.parent)
            if program.window is not None:
                _run_gui(program, loader)
            else:
                interpret(program, script_args=args.script_args, module_loader=loader)
        except LeopardError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0

    if args.command == "check":
        return _check(args.script)

    if args.command == "build":
        return _build(args.script, args.output, args.name)

    return 1


def _check(script: Path) -> int:
    """Lex and parse a script, reporting errors without executing anything.

    An editor needs a way to surface syntax errors that does not involve
    running the program — a Leopard script can open dialogs, write files and
    play sound, none of which should happen just because someone asked
    whether the file parses. The files it brings in with `use` are checked the
    same way, and an error in one of them is reported under that file's own
    path. Errors are printed as `<path>:<line>: <message>`
    rather than the bare `Line <n>:` that LeopardError formats itself, so a
    tool reading this output knows which file it belongs to.
    """
    try:
        source = script.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"leopard check: cannot read {script}: {exc}", file=sys.stderr)
        return 1

    try:
        program = parse(tokenize(source))
        # The files it uses are checked too (GRAMMAR.md §18): found, parsed, no circle.
        collect_modules(program, ModuleLoader.from_directory(script.resolve().parent))
    except LeopardError as exc:
        where = script.parent / exc.file if exc.file else script
        print(f"{where}:{exc.line}: {exc.message}", file=sys.stderr)
        return 1

    print(f"{script}: no syntax errors")
    return 0


def _build(script: Path, output: Path, name: str | None) -> int:
    try:
        from .build import compile_file
    except ImportError:
        print(
            "Compiling needs the 'build' extra: pip install -e '.[build]'",
            file=sys.stderr,
        )
        return 1

    try:
        exe_path = compile_file(script, output, name)
    except (LeopardError, ImportError) as exc:  # ImportError: PyInstaller not installed
        print(str(exc), file=sys.stderr)
        return 1

    print(f"Built {exe_path}")
    return 0


def _run_gui(program, loader: ModuleLoader) -> None:
    # Imported lazily so bare-script installs (no `[gui]` extra) never need PyQt6
    # just to import this module — only running a window program needs it.
    try:
        from .gui.app_host import run_window
    except ImportError:
        print(
            "This program declares a window, which needs the 'gui' extra: "
            "pip install -e '.[gui]'",
            file=sys.stderr,
        )
        raise SystemExit(1)
    run_window(program, module_loader=loader)


if __name__ == "__main__":
    sys.exit(main())
