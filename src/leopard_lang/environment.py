"""Variable scoping (GRAMMAR.md §3): module scope + one scope per function call.

"Ordinary Python-like scoping" with no nested function declarations means only two
levels ever exist. Assignment always creates/updates a variable in the *current*
scope (GRAMMAR.md: "scoped to the function/handler it's assigned in") — there's no
`global` keyword, so a function can read a module-level variable but never write one
by plain assignment. Reads fall through to the parent scope when not found locally.
"""

from __future__ import annotations

from typing import Any, Optional

from .errors import LeopardRuntimeError

_MISSING = object()


class Environment:
    def __init__(self, parent: Optional["Environment"] = None):
        self.parent = parent
        self.values: dict[str, Any] = {}
        # The file-level scope this one belongs to, and that file's functions
        # (GRAMMAR.md §18): the main program and each module have their own, so a
        # function's bare-name calls and global reads stay inside its own file.
        if parent is None:
            self.root: "Environment" = self
            self.functions: dict[str, Any] = {}
        else:
            self.root = parent.root
            self.functions = parent.functions

    def get(self, name: str, line: int) -> Any:
        env: Optional["Environment"] = self
        while env is not None:
            value = env.values.get(name, _MISSING)
            if value is not _MISSING:
                return value
            env = env.parent
        raise LeopardRuntimeError(line, f"'{name}' is not defined")

    def set(self, name: str, value: Any) -> None:
        self.values[name] = value

    def has(self, name: str) -> bool:
        env: Optional["Environment"] = self
        while env is not None:
            if name in env.values:
                return True
            env = env.parent
        return False
