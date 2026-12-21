"""Finding and reading the files a program brings in with `use` (GRAMMAR.md §18).

A module is known by its *key*: its path relative to the main program's folder, with
forward slashes (`helpers.lep`, `lib/geometry.lep`). The main program's own key is "".
A `use` path is relative to the file it is written in, so `lib/geometry.lep` saying
`use "angles.lep"` means `lib/angles.lep`.

Two loaders share that one scheme: `ModuleLoader.from_directory` reads from disk
(`leopard run`, the IDE), and `ModuleLoader.embedded` reads from a dict carried inside
a built executable (build.py), whose keys are the same strings. Nothing here imports
the interpreter or PyQt6.
"""

from __future__ import annotations

import posixpath
from pathlib import Path
from typing import Callable, Optional

from . import ast_nodes as ast
from .errors import LeopardError, LeopardRuntimeError
from .lexer import tokenize
from .parser import parse

MAIN_KEY = ""


class ModuleLoader:
    def __init__(self, read: Callable[[str], Optional[str]]):
        """`read(key)` returns the file's text, or None if there is no such file."""
        self._read = read

    @classmethod
    def from_directory(cls, base_dir: Path) -> "ModuleLoader":
        base = Path(base_dir)

        def read(key: str) -> Optional[str]:
            try:
                return (base / key).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return None

        return cls(read)

    @classmethod
    def embedded(cls, sources: dict[str, str]) -> "ModuleLoader":
        return cls(sources.get)

    @staticmethod
    def resolve(importer_key: str, path: str) -> str:
        """The key of the file `path` names when written inside `importer_key`."""
        path = path.replace("\\", "/")
        if not path.lower().endswith(".lep"):
            path += ".lep"
        return posixpath.normpath(posixpath.join(posixpath.dirname(importer_key), path))

    def read(self, key: str) -> Optional[str]:
        return self._read(key)

    def parse(self, key: str, line: int, importer_key: str = MAIN_KEY) -> ast.Program:
        """Read and parse the module `key`, used on `line` of `importer_key`.

        Errors name the file they are in: a missing file is an error in the
        importing file, a syntax error is an error in the module itself.
        """
        source = self.read(key)
        if source is None:
            raise in_file(LeopardRuntimeError(line, f"cannot find the file '{key}' to use"), importer_key)
        try:
            program = parse(tokenize(source))
        except LeopardError as exc:
            raise in_file(exc, key)
        if program.window is not None:
            raise in_file(
                LeopardRuntimeError(
                    program.window.line,
                    "a file brought in with 'use' cannot have a window — only the main program can",
                ),
                key,
            )
        return program


def in_file(exc: LeopardError, key: str) -> LeopardError:
    """Mark `exc` as belonging to the module `key`, unless it is already marked
    (the innermost file is the one the line number refers to)."""
    if exc.file is None and key != MAIN_KEY:
        exc.file = key
    return exc


def collect_modules(program: ast.Program, loader: Optional[ModuleLoader]) -> dict[str, str]:
    """Every file `program` uses, directly or through another module: key -> source.

    Also checks them: each one is parsed, and a missing file, a syntax error or two
    files that use each other is raised as a LeopardError naming the file. Used by
    `leopard check` and by build.py, which embeds the result in the executable.
    """
    sources: dict[str, str] = {}
    _collect(program, MAIN_KEY, loader, sources, [MAIN_KEY])
    return sources


def _collect(
    program: ast.Program, key: str, loader: Optional[ModuleLoader], sources: dict[str, str], chain: list[str]
) -> None:
    for use in program.uses:
        if loader is None:
            raise in_file(LeopardRuntimeError(use.line, NO_LOADER_MESSAGE), key)
        used_key = ModuleLoader.resolve(key, use.path)
        if used_key in chain:
            raise in_file(LeopardRuntimeError(use.line, circular_message(chain, used_key)), key)
        if used_key in sources:
            continue
        used_program = loader.parse(used_key, use.line, key)
        sources[used_key] = loader.read(used_key) or ""
        _collect(used_program, used_key, loader, sources, chain + [used_key])


NO_LOADER_MESSAGE = "'use' needs the program to be saved to a file first, so the other file can be found"


def circular_message(chain: list[str], key: str) -> str:
    names = [name or "the main program" for name in chain[chain.index(key):] + [key]]
    return "these files use each other in a circle: " + " -> ".join(names)
