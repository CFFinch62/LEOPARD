"""A window's layout read out of `.lep` source, and single changes written back.

This is what the visual designer stands on (IMPLEMENTATION_PLAN.md Phase 19). The
`.lep` text is the only description of a window — there is no separate layout file —
so every change the designer makes is a change to program text:

    layout = read_layout(source)            # what is in the window, and where
    edits = layout.set_geometry("btnGo", x=40, y=12)
    source = apply_edits(source, edits)     # one number changed, nothing else

Rules this module keeps:

- **Only what is asked for changes.** An edit replaces a token, a line or a block.
  Comments, spacing, blank lines and line endings everywhere else are left exactly as
  they were.
- **Only literals are the designer's.** A control placed with numbers can be moved. One
  placed with an expression (`at margin, 10, w / 2, 24`) is reported as `locked`, and
  changing its geometry is refused: the designer cannot know what the author meant.
  The same goes for a property set from anything but a literal.
- **A `WindowLayout` describes one text.** After `apply_edits`, read the layout again.

No PyQt6 here: this is plain text work, usable and testable without a display.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from . import ast_nodes as ast
from .errors import LeopardError
from .lexer import tokenize
from .parser import COMPONENT_DECL_TYPES, CONTROL_DECL_TYPES, parse
from .tokens import KEYWORDS, Token, TokenType

CONTROL_KINDS = tuple(sorted(tok.value for tok in CONTROL_DECL_TYPES))
COMPONENT_KINDS = tuple(sorted(tok.value for tok in COMPONENT_DECL_TYPES))

# Kinds whose quoted text after the keyword is shown on the control (for a bmpbutton
# it is the picture's file name). The parser accepts one on any kind; on the others it
# does nothing, so the designer does not offer it.
CAPTION_KINDS = frozenset({"label", "button", "bmpbutton", "radiobutton", "checkbox", "groupbox"})

# The event a double-click in the designer opens. A kind not listed has no event of
# its own (gui/events.py): a label, a textbox and a groupbox raise none.
DEFAULT_EVENTS = {
    "button": "click",
    "bmpbutton": "click",
    "checkbox": "change",
    "radiobutton": "change",
    "combobox": "change",
    "textedit": "change",
    "listbox": "select",
    "graphics": "mousemove",
    "timer": "tick",
    "serialport": "receive",
    "tcpclient": "receive",
    "udplistener": "receive",
}


# Kinds the Tab key stops at when the program runs (the others cannot take the keyboard).
TAB_STOP_KINDS = frozenset(
    {"textbox", "textedit", "button", "bmpbutton", "listbox", "combobox", "radiobutton", "checkbox"}
)

# What `WindowLayout.restack` can do.
STACKINGS = ("front", "forward", "backward", "back")

# What `WindowLayout.align` can do, and the fewest controls each needs.
ALIGNMENTS = {
    "left": 2, "right": 2, "top": 2, "bottom": 2, "centres": 2, "middles": 2,
    "same_width": 2, "same_height": 2, "same_size": 2,
    "space_across": 3, "space_down": 3,
    "window_across": 1, "window_down": 1,
}


class LayoutError(Exception):
    """A change the designer was asked for that cannot be made to this text."""


@dataclass(frozen=True)
class Edit:
    """Replace the text from `start` up to (not including) `end` with `text`.

    A position is `(line, column)`: lines count from 1, columns from 0. A position on
    the line after the last one means the end of the text.
    """

    start: tuple[int, int]
    end: tuple[int, int]
    text: str


@dataclass
class PropertyItem:
    """A top-level `name.prop = value` statement in the window body."""

    name: str
    value: Any  # the Python value, when `literal`; otherwise the expression's source text
    literal: bool
    line: int


@dataclass
class ControlItem:
    kind: str
    name: str
    line: int
    is_component: bool = False
    caption: Optional[str] = None
    # Geometry, as numbers. All None for a component; an entry is None when that part
    # of the declaration is an expression, and then `locked` is True.
    x: Optional[float] = None
    y: Optional[float] = None
    w: Optional[float] = None
    h: Optional[float] = None
    locked: bool = False
    # Where to draw it: `(x, y, w, h)`. The same numbers for a control the designer may
    # move; for a locked one, what its expressions work out to when they use only
    # numbers and plainly-assigned variables, else None (it cannot be drawn in place).
    shown: Optional[tuple[float, float, float, float]] = None
    properties: dict[str, PropertyItem] = field(default_factory=dict)
    handlers: dict[str, int] = field(default_factory=dict)  # event -> line of its `on` header


@dataclass
class MenuItemInfo:
    kind: str  # "menu" | "item" | "checkitem" | "submenu" | "separator"
    title: Optional[str]
    name: Optional[str]
    line: int
    children: list["MenuItemInfo"] = field(default_factory=list)
    handlers: dict[str, int] = field(default_factory=dict)


@dataclass
class MenuSpec:
    """One entry of the menus as the menu editor wants them (`WindowLayout.set_menus`).

    `original_name` is the name the entry has in the program now, or None for a new
    one: it is how a renamed entry is told from a deleted one and a new one, so that
    its `on click` handler follows it.
    """

    kind: str  # "menu" | "item" | "checkitem" | "submenu" | "separator"
    title: str = ""
    name: str = ""
    children: list["MenuSpec"] = field(default_factory=list)
    original_name: Optional[str] = None


def read_layout(source: str) -> "WindowLayout":
    """Read the window in `source`.

    Raises LeopardSyntaxError if the text does not parse, and LayoutError if it is a
    plain script with no window: neither has a layout to show.
    """
    tokens = tokenize(source)
    program = parse(tokens)
    if program.window is None:
        raise LayoutError("this program has no window to design")
    return WindowLayout(source, tokens, program.window, [use.name for use in program.uses])


def apply_edits(source: str, edits: list[Edit]) -> str:
    """`source` with every edit made. Edits must not overlap."""
    lines = source.splitlines(keepends=True)
    newline = _newline_of(source)

    def offset(pos: tuple[int, int]) -> int:
        line, col = pos
        if line > len(lines):
            return len(source)
        return sum(len(text) for text in lines[: line - 1]) + col

    spans = sorted(((offset(e.start), offset(e.end), e.text) for e in edits), reverse=True)
    previous_start = len(source) + 1
    for start, end, text in spans:
        if end > previous_start or start > end:
            raise LayoutError("these changes overlap")
        previous_start = start
        text = text.replace("\n", newline)
        if start == len(source) and source and not source.endswith(("\n", "\r")) and text:
            text = newline + text  # the last line had no line ending of its own
        source = source[:start] + text + source[end:]
    return source


def quote(text: str) -> str:
    """`text` as a Leopard string literal."""
    out = text.replace("\\", "\\\\").replace('"', '\\"')
    out = out.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return f'"{out}"'


def format_value(value: Any) -> str:
    """A Python value as Leopard source: a number, a string, true/false, or a list of those."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _format_number(value)
    if isinstance(value, str):
        return quote(value)
    if isinstance(value, list):
        return "[" + ", ".join(format_value(item) for item in value) + "]"
    raise LayoutError(f"cannot write {value!r} as a Leopard value")


def is_usable_name(name: str) -> bool:
    return name.isidentifier() and name.isascii() and name not in KEYWORDS


def _format_number(value: float) -> str:
    if isinstance(value, float) and value == int(value):
        value = int(value)
    return str(value)


def _newline_of(source: str) -> str:
    return "\r\n" if "\r\n" in source else "\n"


def _end_col(token: Token) -> int:
    return token.col + len(token.lexeme)


class WindowLayout:
    def __init__(
        self, source: str, tokens: list[Token], window: ast.WindowDecl, module_names: Optional[list[str]] = None
    ):
        self.source = source
        self._module_names = set(module_names or [])
        self._lines = source.splitlines()
        self._tokens = tokens
        self._window = window
        self._by_line: dict[int, list[Token]] = {}
        for token in tokens:
            if token.type not in (TokenType.INDENT, TokenType.DEDENT, TokenType.NEWLINE, TokenType.EOF):
                self._by_line.setdefault(token.line, []).append(token)

        self.title: str = window.title
        self.width: float = window.width
        self.height: float = window.height
        self.line: int = window.line
        # An empty window has no line to take its indentation from.
        self.indent: str = self._indent_of(window.body[0].line) if window.body else "    "
        self.end_line: int = self._block_end(window.line)

        self.controls: list[ControlItem] = []
        self.menus: list[MenuItemInfo] = []
        # The window's own `window.<property> = ...` lines (background, color, font).
        self.window_properties: dict[str, PropertyItem] = {}
        self._read_body()

    # -- reading ------------------------------------------------------------------

    def _read_body(self) -> None:
        by_name: dict[str, Any] = {}
        known: dict[str, Any] = {}  # variables set at the window's top level to plain values
        for stmt in self._window.body:
            if isinstance(stmt, ast.Assignment):
                try:
                    known[stmt.target] = _static_value(stmt.value, known)
                except _NotStatic:
                    known.pop(stmt.target, None)
                continue
            if isinstance(stmt, ast.ControlDecl):
                item = self._read_control(stmt, known)
            elif isinstance(stmt, ast.ComponentDecl):
                item = ControlItem(kind=stmt.kind, name=stmt.name, line=stmt.line, is_component=True)
            elif isinstance(stmt, ast.MenuDecl):
                menu = self._read_menu(stmt, "menu")
                self.menus.append(menu)
                for info in _walk_menu(menu):
                    if info.name:
                        by_name.setdefault(info.name, info)
                continue
            else:
                continue
            self.controls.append(item)
            by_name.setdefault(item.name, item)

        for stmt in self._window.body:
            if isinstance(stmt, ast.EventHandler) and stmt.target in by_name:
                by_name[stmt.target].handlers.setdefault(stmt.event, stmt.line)
            elif isinstance(stmt, ast.PropertyAssignment):
                target = stmt.target
                if not (isinstance(target, ast.PropertyAccess) and isinstance(target.obj, ast.Identifier)):
                    continue
                if target.obj.name == "window" and "window" not in by_name:
                    literal, value = _literal(stmt.value)
                    if not literal:
                        value = self._value_text(stmt.line)
                    self.window_properties[target.name] = PropertyItem(
                        name=target.name, value=value, literal=literal, line=stmt.line
                    )
                elif (
                    isinstance(target, ast.PropertyAccess)
                    and isinstance(target.obj, ast.Identifier)
                    and isinstance(by_name.get(target.obj.name), ControlItem)
                ):
                    literal, value = _literal(stmt.value)
                    if not literal:
                        value = self._value_text(stmt.line)
                    # A later statement for the same property is the one in effect.
                    by_name[target.obj.name].properties[target.name] = PropertyItem(
                        name=target.name, value=value, literal=literal, line=stmt.line
                    )

    def _read_control(self, stmt: ast.ControlDecl, known: dict[str, Any]) -> ControlItem:
        item = ControlItem(kind=stmt.kind, name=stmt.name, line=stmt.line, caption=stmt.caption)
        shown: list[Any] = []
        for attr in ("x", "y", "w", "h"):
            literal, value = _literal(getattr(stmt, attr))
            if literal and isinstance(value, (int, float)) and not isinstance(value, bool):
                setattr(item, attr, value)
                shown.append(value)
                continue
            item.locked = True
            try:
                value = _static_value(getattr(stmt, attr), known)
            except _NotStatic:
                value = None
            shown.append(value if isinstance(value, (int, float)) and not isinstance(value, bool) else None)
        if all(value is not None for value in shown):
            item.shown = tuple(shown)
        return item

    def _read_menu(self, stmt: Any, kind: str) -> MenuItemInfo:
        info = MenuItemInfo(kind=kind, title=stmt.title, name=stmt.name, line=stmt.line)
        for child in stmt.body:
            if isinstance(child, ast.SubmenuDecl):
                info.children.append(self._read_menu(child, "submenu"))
            elif isinstance(child, ast.Separator):
                info.children.append(MenuItemInfo(kind="separator", title=None, name=None, line=child.line))
            else:
                kind_name = "checkitem" if isinstance(child, ast.CheckItemDecl) else "item"
                info.children.append(
                    MenuItemInfo(kind=kind_name, title=child.title, name=child.name, line=child.line)
                )
        return info

    def control(self, name: str) -> ControlItem:
        for item in self.controls:
            if item.name == name:
                return item
        raise LayoutError(f"there is no control named '{name}' in this window")

    def names(self) -> set[str]:
        """Every name written anywhere in the program (so a new one can avoid them all)."""
        # A word after a dot is a property or method of something else (`feed.port`),
        # not a name of its own, so it is no obstacle to a control called `port`.
        written = {token.lexeme for token in self._name_tokens(None)}
        # A `use "shapes.lep"` line names `shapes` without the word appearing as a token.
        return written | self._module_names

    def unused_name(self, kind: str) -> str:
        """`button1`, `button2`, ... — the first that nothing in the program is called."""
        taken = self.names()
        number = 1
        while f"{kind}{number}" in taken:
            number += 1
        return f"{kind}{number}"

    def references(self, name: str) -> list[int]:
        """Lines that mention `name`, other than its own declaration."""
        own = self.control(name).line
        lines = {token.line for token in self._name_tokens(name) if token.line != own}
        return sorted(lines)

    # -- text helpers -------------------------------------------------------------

    def _indent_of(self, line: int) -> str:
        text = self._lines[line - 1]
        return text[: len(text) - len(text.lstrip(" \t"))]

    def _value_text(self, line: int) -> str:
        tokens = self._by_line[line]
        eq = next(i for i, token in enumerate(tokens) if token.type is TokenType.EQ)
        return self._lines[line - 1][tokens[eq + 1].col : _end_col(tokens[-1])]

    def _block_end(self, line: int) -> int:
        """The last line of the statement that starts on `line`, with its indented block
        and any comment lines that trail that block at its depth."""
        start = next(i for i, token in enumerate(self._tokens) if token.line == line)
        i = start
        while self._tokens[i].type is not TokenType.NEWLINE:
            i += 1
        end = line
        i += 1
        if i < len(self._tokens) and self._tokens[i].type is TokenType.INDENT:
            depth = 0
            while i < len(self._tokens):
                token = self._tokens[i]
                if token.type is TokenType.INDENT:
                    depth += 1
                elif token.type is TokenType.DEDENT:
                    depth -= 1
                    if depth == 0:
                        break
                elif token.type is TokenType.NEWLINE:
                    end = token.line
                i += 1
        header_indent = len(self._indent_of(line))
        probe = end
        while probe < len(self._lines):
            text = self._lines[probe]
            stripped = text.strip()
            if stripped == "":
                probe += 1  # blank lines belong to the block only if a comment follows
                continue
            if stripped.startswith("#") and len(self._indent_of(probe + 1)) > header_indent and end != line:
                probe += 1
                end = probe
                continue
            break
        return end

    def _name_tokens(self, name: Optional[str]) -> list[Token]:
        """Every token that is the name `name` (not a `.name` property of something
        else) — or, for None, every token that is a name at all."""
        found = []
        previous: Optional[Token] = None
        for token in self._tokens:
            if token.type is TokenType.IDENTIFIER and (name is None or token.lexeme == name):
                if previous is None or previous.type is not TokenType.DOT or previous.line != token.line:
                    found.append(token)
            if token.type not in (TokenType.INDENT, TokenType.DEDENT, TokenType.NEWLINE):
                previous = token
        return found

    def _delete_lines(self, first: int, last: int) -> Edit:
        """Remove whole lines, and one of the blank lines around them if that would
        otherwise leave two together."""
        before_blank = first >= 2 and self._lines[first - 2].strip() == ""
        after_blank = last < len(self._lines) and self._lines[last].strip() == ""
        if after_blank and (before_blank or last + 1 >= len(self._lines)):
            last += 1
        elif before_blank and all(text.strip() == "" for text in self._lines[last:]):
            first -= 1  # the removed lines ended the text: take the blank line above them
        return Edit((first, 0), (last + 1, 0), "")

    def _last_declaration_line(self) -> Optional[int]:
        lines = [item.line for item in self.controls]
        return max(lines) if lines else None

    # -- the window header --------------------------------------------------------

    def set_window(
        self, title: Optional[str] = None, width: Optional[float] = None, height: Optional[float] = None
    ) -> list[Edit]:
        tokens = self._by_line[self.line]  # window "title" , width , height :
        edits = []
        if title is not None and title != self.title:
            edits.append(self._replace_token(tokens[1], quote(title)))
        if width is not None and width != self.width:
            edits.append(self._replace_token(tokens[3], _format_number(_whole(width, "a window's width"))))
        if height is not None and height != self.height:
            edits.append(self._replace_token(tokens[5], _format_number(_whole(height, "a window's height"))))
        return edits

    def set_window_property(self, prop: str, value: Any) -> list[Edit]:
        """Set `window.prop = value` among the window's own statements: change the
        line that is there, or add one at the top of the window."""
        text = format_value(value)
        existing = self.window_properties.get(prop)
        if existing is not None:
            if not existing.literal:
                raise LayoutError(
                    f"'window.{prop}' is set by a calculation in the program, so it can only be changed in the code"
                )
            if existing.value == value and type(existing.value) is type(value):
                return []
            tokens = self._by_line[existing.line]
            eq = next(i for i, token in enumerate(tokens) if token.type is TokenType.EQ)
            return [Edit((existing.line, tokens[eq + 1].col), (existing.line, _end_col(tokens[-1])), text)]
        own_lines = [p.line for p in self.window_properties.values()]
        after = max(own_lines) if own_lines else self.line
        return [Edit((after + 1, 0), (after + 1, 0), f"{self.indent}window.{prop} = {text}\n")]

    def remove_window_property(self, prop: str) -> list[Edit]:
        existing = self.window_properties.get(prop)
        if existing is None:
            return []
        return [Edit((existing.line, 0), (existing.line + 1, 0), "")]

    @staticmethod
    def _replace_token(token: Token, text: str) -> Edit:
        return Edit((token.line, token.col), (token.line, _end_col(token)), text)

    # -- controls -----------------------------------------------------------------

    def set_geometry(
        self,
        name: str,
        x: Optional[float] = None,
        y: Optional[float] = None,
        w: Optional[float] = None,
        h: Optional[float] = None,
    ) -> list[Edit]:
        item = self.control(name)
        if item.is_component:
            raise LayoutError(f"'{name}' is a {item.kind}, which has no position or size")
        if item.locked:
            raise LayoutError(
                f"'{name}' is placed by a calculation in the program, so it can only be changed in the code"
            )
        tokens = self._by_line[item.line]
        at = next(i for i, token in enumerate(tokens) if token.type is TokenType.AT)
        groups: list[list[Token]] = [[]]
        for token in tokens[at + 1 :]:
            if token.type is TokenType.COMMA:
                groups.append([])
            else:
                groups[-1].append(token)
        edits = []
        wanted = (x, y, w, h)
        current = (item.x, item.y, item.w, item.h)
        for group, new, old, what in zip(groups, wanted, current, ("x", "y", "width", "height")):
            if new is None or new == old:
                continue
            if what in ("width", "height") and new < 1:
                raise LayoutError(f"a control's {what} must be at least 1")
            edits.append(
                Edit((item.line, group[0].col), (item.line, _end_col(group[-1])), _format_number(new))
            )
        return edits

    def align(self, names: list[str], how: str) -> list[Edit]:
        """Line the named controls up with each other. `how` is one of `ALIGNMENTS`:

        - `left`, `right`, `top`, `bottom`: that edge of each goes to the outermost one.
        - `centres`: one above another, on the middle of the space they take up;
          `middles`: side by side, likewise.
        - `same_width`, `same_height`, `same_size`: as wide / tall as the largest.
        - `space_across`, `space_down`: the outer two stay; the gaps between are evened.
        - `window_across`, `window_down`: the group, kept as it is, centred in the window.

        Components, and controls placed by a calculation, cannot be moved and take no
        part. Results are whole numbers.
        """
        if how not in ALIGNMENTS:
            raise LayoutError(f"'{how}' is not a way to align controls")
        wanted = set(names)
        items = [
            item for item in self.controls if item.name in wanted and not item.is_component and not item.locked
        ]
        need = ALIGNMENTS[how]
        if len(items) < need:
            if need == 1:
                raise LayoutError("select a control that can be moved first")
            raise LayoutError(f"select at least {need} controls that can be moved first")
        left = min(i.x for i in items)
        top = min(i.y for i in items)
        right = max(i.x + i.w for i in items)
        bottom = max(i.y + i.h for i in items)
        new: dict[str, dict[str, float]] = {}
        for i in items:
            if how == "left":
                new[i.name] = {"x": left}
            elif how == "right":
                new[i.name] = {"x": right - i.w}
            elif how == "top":
                new[i.name] = {"y": top}
            elif how == "bottom":
                new[i.name] = {"y": bottom - i.h}
            elif how == "centres":
                new[i.name] = {"x": (left + right) / 2 - i.w / 2}
            elif how == "middles":
                new[i.name] = {"y": (top + bottom) / 2 - i.h / 2}
            elif how == "same_width":
                new[i.name] = {"w": max(j.w for j in items)}
            elif how == "same_height":
                new[i.name] = {"h": max(j.h for j in items)}
            elif how == "same_size":
                new[i.name] = {"w": max(j.w for j in items), "h": max(j.h for j in items)}
            elif how == "window_across":
                new[i.name] = {"x": i.x + (self.width - (right - left)) / 2 - left}
            elif how == "window_down":
                new[i.name] = {"y": i.y + (self.height - (bottom - top)) / 2 - top}
        if how in ("space_across", "space_down"):
            at, size = ("x", "w") if how == "space_across" else ("y", "h")
            row = sorted(items, key=lambda i: (getattr(i, at), getattr(i, at) + getattr(i, size)))
            first, last = row[0], row[-1]
            free = getattr(last, at) - (getattr(first, at) + getattr(first, size))
            gap = (free - sum(getattr(i, size) for i in row[1:-1])) / (len(row) - 1)
            place = getattr(first, at) + getattr(first, size) + gap
            for i in row[1:-1]:
                new[i.name] = {at: place}
                place += getattr(i, size) + gap
        edits: list[Edit] = []
        for name, changes in new.items():
            edits += self.set_geometry(name, **{key: _round(value) for key, value in changes.items()})
        return edits

    # -- tab order ----------------------------------------------------------------
    #
    # Leopard has no tab-order setting: the Tab key visits controls in the order they
    # are declared. So the order is changed by exchanging declaration lines, and only
    # among the controls Tab stops at. Every other line, and every other control's
    # place in the file, stays as it was (order also decides which control is drawn
    # on top, so a groupbox must not drift past the controls that sit on it).

    def tab_order(self) -> list[str]:
        """The controls the Tab key stops at, in the order it visits them."""
        return [item.name for item in self.controls if item.kind in TAB_STOP_KINDS]

    def reading_order(self) -> list[str]:
        """The tab stops as a reader would take them: row by row, left to right.
        Controls whose tops are within half a control's height count as one row. A
        control with no knowable place goes last."""
        stops = [item for item in self.controls if item.kind in TAB_STOP_KINDS]
        placed = sorted((item for item in stops if item.shown is not None), key=lambda item: item.shown[1])
        rows: list[list[ControlItem]] = []
        for item in placed:
            head = rows[-1][0] if rows else None
            if head is not None and item.shown[1] < head.shown[1] + head.shown[3] / 2:
                rows[-1].append(item)
            else:
                rows.append([item])
        ordered = [item for row in rows for item in sorted(row, key=lambda item: item.shown[0])]
        return [item.name for item in ordered + [item for item in stops if item.shown is None]]

    def set_tab_order(self, names: list[str]) -> list[Edit]:
        """Make the Tab key visit the tab stops in the order of `names`, which must be
        `tab_order()` rearranged. Refused if it would put a control's declaration
        after a line that needs it, or move one whose place is calculated to before
        the lines its calculation may depend on."""
        current = self.tab_order()
        if sorted(names) != sorted(current):
            raise LayoutError("the new order must be the same controls, each once")
        slots = [self.control(name).line for name in current]
        edits: list[Edit] = []
        for line, name in zip(slots, names):
            item = self.control(name)
            if item.line != line:
                edits.append(Edit((line, 0), (line, len(self._lines[line - 1])), self._lines[item.line - 1]))
        if edits:
            self._check_moved(apply_edits(self.source, edits), names)
        return edits

    # -- front and back -----------------------------------------------------------
    #
    # Where controls overlap, the one declared later is drawn on top (and gets the
    # mouse). So a control is brought forward by moving its declaration line down the
    # file, and sent back by moving it up. Only that line moves: every other line
    # keeps its order, so the other controls' tab order does not change.

    def restack(self, names: list[str], how: str) -> list[Edit]:
        """Change which controls are drawn in front. `how` is one of `STACKINGS`:

        - `front` / `back`: in front of, or behind, every other control. Several
          controls keep their order among themselves.
        - `forward` / `backward`: one control only, past the nearest control that
          overlaps it in that direction.

        Refused if a line would move below a line that uses the control, or if a
        control placed by a calculation would move up or end up somewhere else.
        """
        if how not in STACKINGS:
            raise LayoutError(f"'{how}' is not a way to order controls")
        visual = [item for item in self.controls if not item.is_component]
        wanted = set(names)
        moving = [item for item in visual if item.name in wanted]
        if not moving:
            raise LayoutError("select a control on the window first")
        lines = {item.line for item in moving}
        if how in ("front", "back"):
            if how == "front":
                first, last = min(lines), visual[-1].line
            else:
                first, last = visual[0].line, max(lines)
        else:
            if len(moving) != 1:
                raise LayoutError("select one control to move it a step forward or backward")
            item = moving[0]
            if item.shown is None:
                raise LayoutError(f"'{item.name}' has no place that is known until the program runs")
            index = visual.index(item)
            others = visual[index + 1 :] if how == "forward" else visual[:index][::-1]
            neighbour = next((other for other in others if _overlap(item.shown, other.shown)), None)
            if neighbour is None:
                where = "in front of" if how == "forward" else "behind"
                raise LayoutError(f"nothing that overlaps '{item.name}' is {where} it")
            first, last = sorted((item.line, neighbour.line))
        block = list(range(first, last + 1))
        staying = [line for line in block if line not in lines]
        moved = [line for line in block if line in lines]
        order = staying + moved if how in ("front", "forward") else moved + staying
        if order == block:
            return []
        text = "\n".join(self._lines[line - 1] for line in order)
        edits = [Edit((first, 0), (last, len(self._lines[last - 1])), text)]
        self._check_moved(
            apply_edits(self.source, edits),
            [item.name for item in moving],
            # A line of the new text, as the line it is in this one (which the user sees).
            lambda line: order[line - first] if first <= line <= last else line,
        )
        return edits

    def _check_moved(self, new_source: str, names: list[str], line_now: Any = None) -> None:
        """Refuse a text in which the declarations of `names` have moved to where the
        program would no longer run as it did. `line_now(n)` gives the present line
        number of the new text's line `n`, for the message; by default they agree."""
        after = read_layout(new_source)
        for name in names:
            new, old = after.control(name), self.control(name)
            if old.locked and new.line < old.line:
                raise LayoutError(
                    f"'{name}' is placed by a calculation in the program, so its line cannot move up"
                )
            if new.shown != old.shown:
                raise LayoutError(f"'{name}' would end up somewhere else, because its place is calculated")
            if new.line > old.line:
                used = after._first_use_before(name, new.line)
                if used is not None:
                    used = line_now(used) if line_now else used
                    raise LayoutError(
                        f"'{name}' cannot be moved that far: line {used} uses it, "
                        "and a control must be declared before the line that uses it"
                    )

    def _first_use_before(self, name: str, line: int) -> Optional[int]:
        """The first line above `line` that would run before it and mentions `name`
        (so not a line inside a function, an event handler or a menu), if any."""
        body = self._window.body
        mentions = sorted(token.line for token in self._name_tokens(name))
        for index, stmt in enumerate(body):
            if stmt.line >= line:
                break
            if isinstance(stmt, (ast.FunctionDecl, ast.EventHandler, ast.MenuDecl)):
                continue
            end = body[index + 1].line - 1 if index + 1 < len(body) else self.end_line
            for mention in mentions:
                if stmt.line <= mention <= end:
                    return mention
        return None

    def set_caption(self, name: str, caption: str) -> list[Edit]:
        item = self.control(name)
        if item.kind not in CAPTION_KINDS:
            raise LayoutError(f"a {item.kind} has no caption")
        tokens = self._by_line[item.line]
        if tokens[1].type is TokenType.STRING:
            if caption == item.caption:
                return []
            return [self._replace_token(tokens[1], quote(caption))]
        end = _end_col(tokens[0])
        return [Edit((item.line, end), (item.line, end), " " + quote(caption))]

    def add_control(
        self,
        kind: str,
        name: Optional[str] = None,
        caption: Optional[str] = None,
        x: float = 10,
        y: float = 10,
        w: float = 100,
        h: float = 24,
    ) -> list[Edit]:
        """A new declaration, placed after the last one already in the window (or
        first in the window, if there is none)."""
        name = name or self.unused_name(kind)
        self._check_new_name(name)
        if kind in COMPONENT_KINDS:
            text = f"{kind} as {name}"
        elif kind in CONTROL_KINDS:
            shown = f" {quote(caption)}" if caption is not None and kind in CAPTION_KINDS else ""
            numbers = ", ".join(_format_number(n) for n in (x, y, w, h))
            text = f"{kind}{shown} as {name} at {numbers}"
        else:
            raise LayoutError(f"'{kind}' is not a kind of control")
        after = self._last_declaration_line() or self.line
        return [Edit((after + 1, 0), (after + 1, 0), f"{self.indent}{text}\n")]

    def copy_controls(self, names: list[str]) -> tuple[list[dict], list[str]]:
        """What it takes to make the named controls again, here or in another program:
        a list of plain dicts (so it can travel as JSON), in declaration order, and
        notes on what could not come along.

        A copy carries the kind, caption, place, size and plainly-set properties. It
        does not carry event handlers, nor a property the program works out; and a
        control whose place cannot be known without running the program is left out.
        """
        wanted = set(names)
        copies: list[dict] = []
        notes: list[str] = []
        for item in self.controls:
            if item.name not in wanted:
                continue
            copy: dict[str, Any] = {"kind": item.kind, "name": item.name}
            if not item.is_component:
                if item.shown is None:
                    notes.append(
                        f"'{item.name}' was not copied: its place is worked out when the program runs"
                    )
                    continue
                copy["x"], copy["y"], copy["w"], copy["h"] = item.shown
                if item.caption is not None and item.kind in CAPTION_KINDS:
                    copy["caption"] = item.caption
            properties = {}
            for prop in item.properties.values():
                if prop.literal:
                    properties[prop.name] = prop.value
                else:
                    notes.append(
                        f"'{item.name}' was copied without its '{prop.name}', which the program works out"
                    )
            if properties:
                copy["properties"] = properties
            copies.append(copy)
        return copies, notes

    def paste_controls(self, copies: list[dict]) -> tuple[list[Edit], list[str]]:
        """New controls made from `copy_controls` output; returns the edits and the new
        names. Each gets a fresh name. They keep their arrangement, moved together
        just far enough that none lands exactly on a control already there, and
        brought back to the top left if they would start outside the window.
        """
        if not isinstance(copies, list):
            raise LayoutError("what is on the clipboard is not Leopard controls")
        if not copies:
            raise LayoutError("there is nothing to paste")
        checked = [_checked_copy(copy) for copy in copies]
        placed = [copy for copy in checked if "x" in copy]
        dx = dy = 0
        if placed:
            left = min(copy["x"] for copy in placed)
            top = min(copy["y"] for copy in placed)
            if left >= self.width or top >= self.height or left < 0 or top < 0:
                dx, dy = 10 - left, 10 - top
            taken = {(item.shown[0], item.shown[1]) for item in self.controls if item.shown is not None}
            while any((copy["x"] + dx, copy["y"] + dy) in taken for copy in placed):
                dx += 10
                dy += 10
        taken_names = self.names()
        declarations: list[str] = []
        settings: list[str] = []
        new_names: list[str] = []
        for copy in checked:
            kind = copy["kind"]
            number = 1
            while f"{kind}{number}" in taken_names:
                number += 1
            name = f"{kind}{number}"
            taken_names.add(name)
            new_names.append(name)
            if kind in COMPONENT_KINDS:
                declarations.append(f"{kind} as {name}")
            else:
                shown = f" {quote(copy['caption'])}" if "caption" in copy else ""
                numbers = ", ".join(
                    _format_number(n) for n in (copy["x"] + dx, copy["y"] + dy, copy["w"], copy["h"])
                )
                declarations.append(f"{kind}{shown} as {name} at {numbers}")
            for prop, value in copy.get("properties", {}).items():
                settings.append(f"{name}.{prop} = {format_value(value)}")
        after = self._last_declaration_line() or self.line
        # As in add_control: apply_edits supplies a missing line end on the last line.
        text = "".join(f"{self.indent}{line}\n" for line in declarations + settings)
        return [Edit((after + 1, 0), (after + 1, 0), text)], new_names

    def _check_new_name(self, name: str) -> None:
        if not is_usable_name(name):
            raise LayoutError(f"'{name}' cannot be used as a name")
        if name in self.names():
            raise LayoutError(f"the name '{name}' is already used in this program")

    def delete_control(self, name: str, with_code: bool = True) -> list[Edit]:
        """Remove a control's declaration. With `with_code`, also its event handlers and
        the window's own `name.property = ...` lines, which could not run without it.
        Other mentions of the name are left: see `references()`.
        """
        item = self.control(name)
        spans = [(item.line, item.line)]
        if with_code:
            for stmt in self._window.body:
                if isinstance(stmt, ast.EventHandler) and stmt.target == name:
                    spans.append((stmt.line, self._block_end(stmt.line)))
                elif (
                    isinstance(stmt, ast.PropertyAssignment)
                    and isinstance(stmt.target, ast.PropertyAccess)
                    and isinstance(stmt.target.obj, ast.Identifier)
                    and stmt.target.obj.name == name
                ):
                    spans.append((stmt.line, stmt.line))
        return self._delete_spans(spans)

    def _delete_spans(self, spans: list[tuple[int, int]]) -> list[Edit]:
        """Whole-line removals, with neighbouring removals joined so that none overlap."""
        edits = sorted((self._delete_lines(first, last) for first, last in spans), key=lambda e: e.start)
        merged: list[Edit] = []
        for edit in edits:
            if merged and edit.start <= merged[-1].end:
                merged[-1] = Edit(merged[-1].start, max(merged[-1].end, edit.end), "")
            else:
                merged.append(edit)
        if merged:
            # If the removals run to the end of the text, the blank line that stood
            # before them would be left dangling there: take it too.
            last = merged[-1]
            first_line, end_line = last.start[0], last.end[0]
            if (
                first_line >= 2
                and self._lines[first_line - 2].strip() == ""
                and all(text.strip() == "" for text in self._lines[end_line - 1 :])
            ):
                merged[-1] = Edit((first_line - 1, 0), last.end, "")
        return merged

    def rename(self, old: str, new: str) -> list[Edit]:
        """Give a control another name, everywhere the program uses it."""
        self.control(old)
        if new == old:
            return []
        self._check_new_name(new)
        return [self._replace_token(token, new) for token in self._name_tokens(old)]

    # -- properties ---------------------------------------------------------------

    def set_property(self, name: str, prop: str, value: Any) -> list[Edit]:
        """Set `name.prop = value` among the window's own statements: change the line
        that is there, or add one after the declarations."""
        item = self.control(name)
        text = format_value(value)
        existing = item.properties.get(prop)
        if existing is not None:
            if not existing.literal:
                raise LayoutError(
                    f"'{name}.{prop}' is set by a calculation in the program, so it can only be changed in the code"
                )
            if existing.value == value and type(existing.value) is type(value):
                return []
            tokens = self._by_line[existing.line]
            eq = next(i for i, token in enumerate(tokens) if token.type is TokenType.EQ)
            return [Edit((existing.line, tokens[eq + 1].col), (existing.line, _end_col(tokens[-1])), text)]
        own_lines = [p.line for p in item.properties.values()]
        after = max(own_lines) if own_lines else self._last_declaration_line()
        return [Edit((after + 1, 0), (after + 1, 0), f"{self.indent}{name}.{prop} = {text}\n")]

    def remove_property(self, name: str, prop: str) -> list[Edit]:
        existing = self.control(name).properties.get(prop)
        if existing is None:
            return []
        return [Edit((existing.line, 0), (existing.line + 1, 0), "")]

    # -- menus --------------------------------------------------------------------

    def menu_specs(self) -> list[MenuSpec]:
        """The menus as they are now, in the form `set_menus` takes back."""

        def spec(info: MenuItemInfo) -> MenuSpec:
            return MenuSpec(
                kind=info.kind,
                title=info.title or "",
                name=info.name or "",
                children=[spec(child) for child in info.children],
                original_name=info.name,
            )

        return [spec(menu) for menu in self.menus]

    def set_menus(self, specs: list[MenuSpec], remove_handlers: bool = True) -> list[Edit]:
        """Make the window's menus be `specs`.

        The `menu` blocks are written afresh, where the first one is now (or after the
        declarations, if there was none). An entry whose name changed is renamed in
        the rest of the program too. With `remove_handlers`, the event handlers of
        entries that are gone go with them (`removed_menu_handlers` lists them); they
        could not run without the entry.
        """
        self._check_menu_specs(specs)
        if _same_menus(specs, self.menu_specs()):
            return []
        gone = self.removed_menu_handlers(specs) if remove_handlers else {}
        handler_spans = [
            (stmt.line, self._block_end(stmt.line))
            for stmt in self._window.body
            if isinstance(stmt, ast.EventHandler) and stmt.target in gone
        ]

        text = "".join(self._menu_text(spec, self.indent, 1) + "\n" for spec in specs)
        if self.menus:
            spans = [(menu.line, self._block_end(menu.line)) for menu in self.menus]
            first, first_end = spans[0]
            if not specs:
                edits = self._delete_spans(spans + handler_spans)
            else:
                edits = [Edit((first, 0), (first_end + 1, 0), text)]
                edits += self._delete_spans(spans[1:] + handler_spans)
        else:
            after = self._last_declaration_line() or self.line
            spans = []
            edits = [Edit((after + 1, 0), (after + 1, 0), text)] if specs else []
        spans = spans + handler_spans

        def in_menus(line: int) -> bool:
            return any(first <= line <= last for first, last in spans)

        for spec in _walk_specs(specs):
            if spec.original_name and spec.name != spec.original_name:
                edits += [
                    self._replace_token(token, spec.name)
                    for token in self._name_tokens(spec.original_name)
                    if not in_menus(token.line)
                ]
        return edits

    def _menu_text(self, spec: MenuSpec, indent: str, depth: int) -> str:
        pad = indent * depth
        if spec.kind == "separator":
            return f"{pad}separator"
        line = f"{pad}{spec.kind} {quote(spec.title)} as {spec.name}"
        if spec.kind in ("menu", "submenu"):
            body = "\n".join(self._menu_text(child, indent, depth + 1) for child in spec.children)
            return f"{line}:\n{body}"
        return line

    def removed_menu_handlers(self, specs: list[MenuSpec]) -> dict[str, list[int]]:
        """Entries `specs` no longer has that have event handlers: name -> handler lines."""
        kept = {spec.original_name for spec in _walk_specs(specs) if spec.original_name}
        return {
            info.name: sorted(info.handlers.values())
            for menu in self.menus
            for info in _walk_menu(menu)
            if info.name and info.name not in kept and info.handlers
        }

    def _check_menu_specs(self, specs: list[MenuSpec]) -> None:
        originals = {info.name for menu in self.menus for info in _walk_menu(menu) if info.name}
        # Names the rest of the program uses. An entry may keep its own name, or take
        # one a menu entry has now; it may not take a control's, a variable's or a function's.
        taken = self.names() - originals
        seen: set[str] = set()
        if any(spec.kind != "menu" for spec in specs):
            raise LayoutError("only menus can sit on the menu bar")
        for spec in _walk_specs(specs):
            if any(child.kind == "menu" for child in spec.children):
                raise LayoutError("a menu cannot be put inside another — use a submenu")
            if spec.kind == "separator":
                continue
            if spec.kind not in ("menu", "item", "checkitem", "submenu"):
                raise LayoutError(f"'{spec.kind}' is not something a menu can hold")
            if spec.kind in ("menu", "submenu"):
                if not spec.children:
                    raise LayoutError(f"the {spec.kind} '{spec.title}' needs at least one entry in it")
            elif spec.children:
                raise LayoutError(f"the {spec.kind} '{spec.title}' cannot hold other entries")
            if not is_usable_name(spec.name):
                raise LayoutError(f"'{spec.name}' cannot be used as a name")
            if spec.name in seen:
                raise LayoutError(f"two menu entries are both named '{spec.name}'")
            if spec.name in taken:
                raise LayoutError(f"the name '{spec.name}' is already used in this program")
            seen.add(spec.name)

    # -- event handlers -----------------------------------------------------------

    def add_handler(self, name: str, event: Optional[str] = None) -> tuple[list[Edit], int]:
        """An `on <event> <name>:` block at the end of the window, unless there is one.

        Returns the edits (none if it exists) and the line to put the cursor on: the
        first line of the handler's body. A block cannot be empty in Leopard, so a new
        handler starts with one harmless line for the author to replace.
        """
        item = self.control(name)
        event = event or DEFAULT_EVENTS.get(item.kind)
        if event is None:
            raise LayoutError(f"a {item.kind} has no events")
        if event in item.handlers:
            return [], item.handlers[event] + 1
        at = self.end_line + 1
        inner = self.indent * 2
        text = (
            "\n"
            f"{self.indent}on {event} {name}:\n"
            f"{inner}print {quote(f'{name}: {event}')}\n"
        )
        # If the text's last line has no line ending, apply_edits supplies it; the
        # handler's lines are numbered the same either way.
        return [Edit((at, 0), (at, 0), text)], at + 2


def _checked_copy(copy: Any) -> dict:
    """A copied control, checked: it may have come off the clipboard from anywhere."""
    problem = LayoutError("what is on the clipboard is not Leopard controls")
    if not isinstance(copy, dict):
        raise problem
    kind = copy.get("kind")
    out: dict[str, Any] = {"kind": kind}
    if kind in COMPONENT_KINDS:
        pass
    elif kind in CONTROL_KINDS:
        for key in ("x", "y", "w", "h"):
            value = copy.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise problem
            out[key] = value
        if out["w"] < 1 or out["h"] < 1:
            raise problem
        caption = copy.get("caption")
        if caption is not None and kind in CAPTION_KINDS:
            if not isinstance(caption, str):
                raise problem
            out["caption"] = caption
    else:
        raise problem
    properties = copy.get("properties", {})
    if not isinstance(properties, dict):
        raise problem
    for prop, value in properties.items():
        # A property may be a reserved word (`text`), so only its shape is checked.
        if not (isinstance(prop, str) and prop.isidentifier() and prop.isascii() and _is_plain_value(value)):
            raise problem
    if properties:
        out["properties"] = dict(properties)
    return out


def _is_plain_value(value: Any) -> bool:
    if isinstance(value, list):
        return all(not isinstance(item, list) and _is_plain_value(item) for item in value)
    return isinstance(value, (bool, int, float, str))


def _round(value: float) -> int:
    """The nearest whole number, halves going up (so results do not depend on evenness)."""
    return int(value // 1 + (1 if value % 1 >= 0.5 else 0))


def _overlap(a: Optional[tuple], b: Optional[tuple]) -> bool:
    """Whether two (x, y, w, h) rectangles share any area."""
    if a is None or b is None:
        return False
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _whole(value: float, what: str) -> int:
    if value != int(value) or value < 1:
        raise LayoutError(f"{what} must be a whole number, 1 or more")
    return int(value)


def _walk_specs(specs: list[MenuSpec]):
    for spec in specs:
        yield spec
        yield from _walk_specs(spec.children)


def _same_menus(a: list[MenuSpec], b: list[MenuSpec]) -> bool:
    return len(a) == len(b) and all(
        (x.kind, x.title if x.kind != "separator" else "", x.name if x.kind != "separator" else "")
        == (y.kind, y.title if y.kind != "separator" else "", y.name if y.kind != "separator" else "")
        and _same_menus(x.children, y.children)
        for x, y in zip(a, b)
    )


def _walk_menu(info: MenuItemInfo):
    yield info
    for child in info.children:
        yield from _walk_menu(child)


class _NotStatic(Exception):
    pass


def _static_value(expr: Any, known: dict[str, Any]) -> Any:
    """What `expr` works out to, if it is only numbers, strings, arithmetic and variables
    in `known`. Nothing is called and nothing is run, so reading a layout has no effects;
    anything else raises _NotStatic."""
    if isinstance(expr, ast.Literal):
        return expr.value
    if isinstance(expr, ast.Identifier) and expr.name in known:
        return known[expr.name]
    if isinstance(expr, ast.UnaryOp) and expr.op == "-":
        value = _static_value(expr.operand, known)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return -value
    if isinstance(expr, ast.BinaryOp) and expr.op in ("+", "-", "*", "/", "%", "^"):
        left = _static_value(expr.left, known)
        right = _static_value(expr.right, known)
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (left, right)):
            try:
                if expr.op == "+":
                    return left + right
                if expr.op == "-":
                    return left - right
                if expr.op == "*":
                    return left * right
                if expr.op == "/":
                    return left / right
                if expr.op == "%":
                    return left % right
                return left**right
            except (ArithmeticError, ValueError):
                pass
    raise _NotStatic()


def _literal(expr: Any) -> tuple[bool, Any]:
    """`(True, value)` if `expr` is a literal the designer can read and write back."""
    if isinstance(expr, ast.Literal):
        return True, expr.value
    if isinstance(expr, (int, float, str)):  # the window header's numbers are plain values
        return True, expr
    if (
        isinstance(expr, ast.UnaryOp)
        and expr.op == "-"
        and isinstance(expr.operand, ast.Literal)
        and isinstance(expr.operand.value, (int, float))
        and not isinstance(expr.operand.value, bool)
    ):
        return True, -expr.operand.value
    if isinstance(expr, ast.ListLiteral):
        values = []
        for element in expr.elements:
            ok, value = _literal(element)
            if not ok:
                return False, None
            values.append(value)
        return True, values
    return False, None


__all__ = [
    "CAPTION_KINDS",
    "COMPONENT_KINDS",
    "CONTROL_KINDS",
    "DEFAULT_EVENTS",
    "ControlItem",
    "Edit",
    "LayoutError",
    "LeopardError",
    "MenuItemInfo",
    "MenuSpec",
    "PropertyItem",
    "WindowLayout",
    "apply_edits",
    "format_value",
    "is_usable_name",
    "quote",
    "read_layout",
]
