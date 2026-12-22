"""The designer's source layer: a window read out of `.lep` text, and single changes
written back (leopard_lang/layout.py, IMPLEMENTATION_PLAN.md Phase 19)."""

import pathlib

import pytest

from leopard_lang import ast_nodes as ast
from leopard_lang.errors import LeopardSyntaxError
from leopard_lang.layout import (
    ALIGNMENTS,
    STACKINGS,
    TAB_STOP_KINDS,
    COMPONENT_KINDS,
    CONTROL_KINDS,
    Edit,
    LayoutError,
    apply_edits,
    format_value,
    quote,
    read_layout,
)
from leopard_lang.lexer import tokenize
from leopard_lang.parser import parse

ROOT = pathlib.Path(__file__).parent.parent
ALL_PROGRAMS = sorted(
    list((ROOT / "examples").glob("*.lep")) + list((ROOT / "tests" / "programs").rglob("*.lep"))
)


def _read(path: pathlib.Path) -> str:
    # newline="" keeps the file's own line endings, as the designer must.
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def _window_programs():
    found = []
    for path in ALL_PROGRAMS:
        try:
            program = parse(tokenize(_read(path)))
        except LeopardSyntaxError:
            continue  # some fixtures are fragments, or deliberately broken
        if program.window is not None:
            found.append(path)
    return found


WINDOW_PROGRAMS = _window_programs()

GREETER = '''# Greeter
window "Greeter", 360, 160:

    label "Your name:" as nameLabel at 10, 10, 100, 24
    textbox as nameBox at 120, 10, 200, 24   # where the name goes
    button "Greet" as btnGreet at 120, 44, 80, 24
    timer as clock

    nameBox.text = "placeholder"
    clock.interval = 500

    function greeting_for(who):
        return "Hello, " & who & "!"

    on click btnGreet:
        nameLabel.text = greeting_for(nameBox.text)
        # a trailing comment in the handler

    on tick clock:
        nameBox.text = ""
'''


def changed_lines(before: str, after: str) -> list[int]:
    a, b = before.splitlines(), after.splitlines()
    assert len(a) == len(b)
    return [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y]


def edited(source: str, edits) -> str:
    result = apply_edits(source, edits)
    parse(tokenize(result))  # whatever the designer writes must still be a program
    return result


# ---------------------------------------------------------------------------
# Token columns (what every in-place edit depends on)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ALL_PROGRAMS, ids=lambda p: p.name)
def test_every_token_knows_where_it_is(path):
    source = _read(path)
    lines = source.splitlines()
    try:
        tokens = tokenize(source)
    except LeopardSyntaxError:
        pytest.skip("not lexable on purpose")
    for token in tokens:
        if token.lexeme and token.line <= len(lines):
            assert lines[token.line - 1][token.col : token.col + len(token.lexeme)] == token.lexeme


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def test_there_are_window_programs_to_test_with():
    assert len(WINDOW_PROGRAMS) >= 15


def test_reads_the_window_header():
    layout = read_layout(GREETER)
    assert (layout.title, layout.width, layout.height, layout.line) == ("Greeter", 360, 160, 2)
    assert layout.indent == "    "
    assert layout.end_line == 20


def test_reads_controls_in_order_with_their_geometry():
    layout = read_layout(GREETER)
    assert [(c.kind, c.name, c.line) for c in layout.controls] == [
        ("label", "nameLabel", 4),
        ("textbox", "nameBox", 5),
        ("button", "btnGreet", 6),
        ("timer", "clock", 7),
    ]
    button = layout.control("btnGreet")
    assert (button.caption, button.x, button.y, button.w, button.h) == ("Greet", 120, 44, 80, 24)
    assert not button.locked and not button.is_component
    clock = layout.control("clock")
    assert clock.is_component and clock.x is None


def test_reads_literal_properties_and_handlers():
    layout = read_layout(GREETER)
    text = layout.control("nameBox").properties["text"]
    assert (text.value, text.literal, text.line) == ("placeholder", True, 9)
    assert layout.control("clock").properties["interval"].value == 500
    assert layout.control("btnGreet").handlers == {"click": 15}
    assert layout.control("clock").handlers == {"tick": 19}


def test_a_control_placed_by_a_calculation_is_locked():
    source = 'window "W", 200, 100:\n    margin = 10\n    button "A" as a1 at margin, 10, 200 / 2, 24\n'
    item = read_layout(source).control("a1")
    assert item.locked
    assert (item.x, item.y, item.w, item.h) == (None, 10, None, 24)


def test_negative_and_decimal_positions_are_literals():
    source = 'window "W", 200, 100:\n    label "A" as a1 at -5, 2.5, 20, 20\n'
    item = read_layout(source).control("a1")
    assert not item.locked
    assert (item.x, item.y) == (-5, 2.5)


def test_a_property_set_by_a_calculation_is_kept_as_its_text():
    source = 'window "W", 200, 100:\n    label "A" as a1 at 0, 0, 20, 20\n    a1.text = "n: " & str(1 + 2)  # note\n'
    prop = read_layout(source).control("a1").properties["text"]
    assert (prop.literal, prop.value) == (False, '"n: " & str(1 + 2)')


def test_the_last_statement_for_a_property_is_the_one_in_effect():
    source = 'window "W", 200, 100:\n    label "A" as a1 at 0, 0, 20, 20\n    a1.text = "one"\n    a1.text = "two"\n'
    prop = read_layout(source).control("a1").properties["text"]
    assert (prop.value, prop.line) == ("two", 4)


def test_properties_set_inside_handlers_are_not_the_layouts():
    source = (
        'window "W", 200, 100:\n    button "A" as a1 at 0, 0, 20, 20\n'
        '    on click a1:\n        a1.text = "clicked"\n'
    )
    assert read_layout(source).control("a1").properties == {}


def test_reads_menus():
    source = (ROOT / "examples" / "menus.lep").read_text(encoding="utf-8")
    layout = read_layout(source)
    file_menu, view_menu = layout.menus
    assert (file_menu.kind, file_menu.title, file_menu.name) == ("menu", "&File", "fileMenu")
    assert [c.kind for c in file_menu.children] == ["item", "item", "separator", "submenu", "separator", "item"]
    assert file_menu.children[3].children[0].name == "mnuRecent1"
    assert view_menu.children[0].kind == "checkitem"
    assert file_menu.children[0].handlers == {"click": layout.source.splitlines().index("    on click mnuNew:") + 1}


def test_a_plain_script_has_no_layout():
    with pytest.raises(LayoutError, match="no window"):
        read_layout('print "hello"\n')


def test_a_broken_program_is_a_syntax_error():
    with pytest.raises(LeopardSyntaxError):
        read_layout('window "W", 10:\n    x = 1\n')


@pytest.mark.parametrize("path", WINDOW_PROGRAMS, ids=lambda p: p.name)
def test_reads_every_window_program_like_the_parser_does(path):
    source = _read(path)
    layout = read_layout(source)
    window = parse(tokenize(source)).window
    declared = [s for s in window.body if isinstance(s, (ast.ControlDecl, ast.ComponentDecl))]
    assert [(c.kind, c.name, c.line) for c in layout.controls] == [(s.kind, s.name, s.line) for s in declared]
    assert len(layout.menus) == sum(isinstance(s, ast.MenuDecl) for s in window.body)
    lines = source.splitlines()
    assert layout.end_line <= len(lines)
    assert all(text.strip() == "" or text.lstrip().startswith("#") for text in lines[layout.end_line :])


# ---------------------------------------------------------------------------
# Nothing changes unless asked
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", WINDOW_PROGRAMS, ids=lambda p: p.name)
def test_setting_everything_to_what_it_already_is_changes_nothing(path):
    source = _read(path)
    layout = read_layout(source)
    edits = layout.set_window(layout.title, layout.width, layout.height)
    for item in layout.controls:
        if not item.is_component and not item.locked:
            edits += layout.set_geometry(item.name, item.x, item.y, item.w, item.h)
        for prop in item.properties.values():
            if prop.literal:
                edits += layout.set_property(item.name, prop.name, prop.value)
        edits += layout.rename(item.name, item.name)
    assert edits == []
    assert apply_edits(source, edits) == source


@pytest.mark.parametrize("path", WINDOW_PROGRAMS, ids=lambda p: p.name)
def test_moving_one_control_changes_one_line_and_moving_it_back_restores_the_text(path):
    source = _read(path)
    layout = read_layout(source)
    movable = [c for c in layout.controls if not c.is_component and not c.locked]
    if not movable:
        pytest.skip("nothing the designer may move")
    for item in (movable[0], movable[-1]):
        moved = apply_edits(source, layout.set_geometry(item.name, x=item.x + 7, h=item.h + 3))
        assert changed_lines(source, moved) == [item.line]
        again = read_layout(moved)
        after = again.control(item.name)
        assert (after.x, after.y, after.w, after.h) == (item.x + 7, item.y, item.w, item.h + 3)
        assert apply_edits(moved, again.set_geometry(item.name, x=item.x, h=item.h)) == source


@pytest.mark.parametrize("path", WINDOW_PROGRAMS, ids=lambda p: p.name)
def test_renaming_every_control_there_and_back_restores_the_text(path):
    source = _read(path)
    text = source
    names = [c.name for c in read_layout(source).controls]
    for name in names:
        text = edited(text, read_layout(text).rename(name, name + "_renamed_x"))
    for name in names:
        text = edited(text, read_layout(text).rename(name + "_renamed_x", name))
    assert text == source


@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_line_endings_comments_and_spacing_survive_an_edit(line_ending):
    source = GREETER.replace("\n", line_ending)
    result = apply_edits(source, read_layout(source).set_geometry("nameBox", x=130))
    expected = GREETER.replace("at 120, 10, 200, 24   # where", "at 130, 10, 200, 24   # where")
    assert result == expected.replace("\n", line_ending)


def test_only_the_number_changes_not_the_spacing_around_it():
    source = 'window "W", 200, 100:\n\tbutton  "A"  as a1 at 1,2 ,   3,4\t# odd spacing\n'
    result = apply_edits(source, read_layout(source).set_geometry("a1", y=20, w=30))
    assert result == 'window "W", 200, 100:\n\tbutton  "A"  as a1 at 1,20 ,   30,4\t# odd spacing\n'


# ---------------------------------------------------------------------------
# Each edit
# ---------------------------------------------------------------------------


def test_set_window():
    result = edited(GREETER, read_layout(GREETER).set_window(title='The "Greeter"', height=200))
    assert result.splitlines()[1] == 'window "The \\"Greeter\\"", 360, 200:'
    assert changed_lines(GREETER, result) == [2]
    assert read_layout(result).title == 'The "Greeter"'


def test_set_geometry_writes_whole_numbers_without_a_decimal_point():
    result = edited(GREETER, read_layout(GREETER).set_geometry("btnGreet", x=12.0, y=7.5))
    assert "as btnGreet at 12, 7.5, 80, 24" in result


def test_set_geometry_can_go_negative_and_come_back():
    there = edited(GREETER, read_layout(GREETER).set_geometry("btnGreet", x=-4))
    assert "as btnGreet at -4, 44, 80, 24" in there
    assert edited(there, read_layout(there).set_geometry("btnGreet", x=120)) == GREETER


@pytest.mark.parametrize(
    "name, kwargs, message",
    [
        ("clock", {"x": 1}, "no position or size"),
        ("btnGreet", {"w": 0}, "at least 1"),
        ("nobody", {"x": 1}, "no control named 'nobody'"),
    ],
)
def test_set_geometry_refusals(name, kwargs, message):
    with pytest.raises(LayoutError, match=message):
        read_layout(GREETER).set_geometry(name, **kwargs)


def test_a_locked_control_cannot_be_moved():
    source = 'window "W", 200, 100:\n    m = 10\n    button "A" as a1 at m, 10, 50, 24\n'
    with pytest.raises(LayoutError, match="placed by a calculation"):
        read_layout(source).set_geometry("a1", y=20)


def test_set_caption_replaces_or_adds_it():
    layout = read_layout(GREETER)
    result = edited(GREETER, layout.set_caption("btnGreet", "Say \\ hi\n"))
    assert 'button "Say \\\\ hi\\n" as btnGreet' in result
    assert read_layout(result).control("btnGreet").caption == "Say \\ hi\n"

    source = 'window "W", 200, 100:\n    label as a1 at 0, 0, 20, 20\n'
    assert edited(source, read_layout(source).set_caption("a1", "Hi")).splitlines()[1] == '    label "Hi" as a1 at 0, 0, 20, 20'
    with pytest.raises(LayoutError, match="a textbox has no caption"):
        layout.set_caption("nameBox", "x")


def test_add_control_goes_after_the_last_declaration():
    layout = read_layout(GREETER)
    result = edited(GREETER, layout.add_control("checkbox", caption="Loud", x=10, y=80, w=90, h=20))
    lines = result.splitlines()
    assert lines[7] == '    checkbox "Loud" as checkbox1 at 10, 80, 90, 20'
    assert lines[:7] + lines[8:] == GREETER.splitlines()
    assert read_layout(result).control("checkbox1").line == 8


def test_add_control_to_a_window_with_none_goes_first():
    source = 'window "W", 200, 100:\n\n    # setup\n    x = 1\n'
    result = edited(source, read_layout(source).add_control("button", name="go1", caption="Go"))
    assert result == 'window "W", 200, 100:\n    button "Go" as go1 at 10, 10, 100, 24\n\n    # setup\n    x = 1\n'


def test_add_component_has_no_caption_or_place():
    result = edited(GREETER, read_layout(GREETER).add_control("serialport", name="gps"))
    assert "    serialport as gps\n" in result


def test_add_control_names_do_not_repeat():
    text = GREETER
    for expected in ("button1", "button2", "button3"):
        layout = read_layout(text)
        assert layout.unused_name("button") == expected
        text = edited(text, layout.add_control("button"))


@pytest.mark.parametrize(
    "kind, name, message",
    [
        ("button", "nameBox", "already used"),
        ("button", "greeting_for", "already used"),
        ("button", "who", "already used"),
        ("button", "print", "cannot be used as a name"),
        ("button", "two words", "cannot be used as a name"),
        ("slider", "s1", "not a kind of control"),
    ],
)
def test_add_control_refusals(kind, name, message):
    with pytest.raises(LayoutError, match=message):
        read_layout(GREETER).add_control(kind, name=name)


def test_a_new_name_may_not_be_a_used_files_name():
    source = 'use "shapes.lep"\nwindow "W", 200, 100:\n    x = 1\n'
    with pytest.raises(LayoutError, match="already used"):
        read_layout(source).add_control("button", name="shapes")


def test_every_kind_can_be_added():
    text = GREETER
    for kind in CONTROL_KINDS + COMPONENT_KINDS:
        text = edited(text, read_layout(text).add_control(kind))
    kinds = [c.kind for c in read_layout(text).controls]
    assert sorted(kinds[4:]) == sorted(CONTROL_KINDS + COMPONENT_KINDS)


def test_delete_control_with_its_code():
    layout = read_layout(GREETER)
    result = edited(GREETER, layout.delete_control("clock"))
    assert "clock" not in result
    expected = GREETER.replace("    timer as clock\n", "").replace("    clock.interval = 500\n", "")
    expected = expected.replace('\n    on tick clock:\n        nameBox.text = ""\n', "")
    assert result == expected


def test_delete_control_takes_the_handlers_trailing_comment_and_one_blank_line():
    source = GREETER.replace("nameLabel.text = greeting_for(nameBox.text)", 'notice "hi"')
    result = edited(source, read_layout(source).delete_control("btnGreet"))
    assert "btnGreet" not in result and "trailing comment" not in result
    assert '        return "Hello, " & who & "!"\n\n    on tick clock:' in result


def test_delete_control_alone_leaves_its_code_and_reports_where():
    layout = read_layout(GREETER)
    result = apply_edits(GREETER, layout.delete_control("clock", with_code=False))
    assert result == GREETER.replace("    timer as clock\n", "")
    assert layout.references("clock") == [10, 19]
    assert layout.references("nameBox") == [9, 16, 20]


def test_the_last_line_of_a_window_can_be_deleted_leaving_it_empty():
    source = 'window "W", 200, 100:\n    button "A" as a1 at 0, 0, 20, 20\n'
    result = edited(source, read_layout(source).delete_control("a1"))
    assert result == 'window "W", 200, 100:\n'
    assert read_layout(result).controls == []


@pytest.mark.parametrize(
    "source",
    ['window "W", 200, 100:\n', 'window "W", 200, 100:', 'window "W", 200, 100:\n\n    # nothing yet\n'],
)
def test_an_empty_window_can_be_read_and_added_to(source):
    layout = read_layout(source)
    assert (layout.title, layout.width, layout.height, layout.controls, layout.menus) == ("W", 200, 100, [], [])
    result = edited(source, layout.add_control("button", "go1", "Go", 10, 20, 80, 25))
    assert result.splitlines()[:2] == ['window "W", 200, 100:', '    button "Go" as go1 at 10, 20, 80, 25']
    assert read_layout(result).control("go1").shown == (10, 20, 80, 25)


def test_deleting_neighbouring_things_does_not_overlap():
    source = (
        'window "W", 200, 100:\n    label "keep" as keep at 0, 0, 20, 20\n'
        '    button "A" as a1 at 0, 0, 20, 20\n    a1.text = "x"\n    a1.enabled = false\n'
        '    on click a1:\n        beep()\n'
    )
    result = edited(source, read_layout(source).delete_control("a1"))
    assert result == 'window "W", 200, 100:\n    label "keep" as keep at 0, 0, 20, 20\n'


def test_rename_changes_every_use_but_not_properties_of_the_same_spelling():
    source = (
        'window "W", 200, 100:\n    label "A" as text1 at 0, 0, 20, 20\n'
        '    label "B" as other at 0, 0, 20, 20\n    text1.text = "x"\n'
        '    on change other:\n        other.text1 = text1.text & "text1"  # text1\n'
    )
    result = apply_edits(source, read_layout(source).rename("text1", "title1"))
    assert result == (
        'window "W", 200, 100:\n    label "A" as title1 at 0, 0, 20, 20\n'
        '    label "B" as other at 0, 0, 20, 20\n    title1.text = "x"\n'
        '    on change other:\n        other.text1 = title1.text & "text1"  # text1\n'
    )


def test_rename_follows_handlers_and_keeps_them():
    result = edited(GREETER, read_layout(GREETER).rename("btnGreet", "btnHello"))
    assert "    on click btnHello:\n" in result
    assert read_layout(result).control("btnHello").handlers == {"click": 15}


@pytest.mark.parametrize("new, message", [("nameBox", "already used"), ("if", "cannot be used"), ("9lives", "cannot be used")])
def test_rename_refusals(new, message):
    with pytest.raises(LayoutError, match=message):
        read_layout(GREETER).rename("btnGreet", new)


def test_set_property_changes_the_line_that_is_there():
    result = edited(GREETER, read_layout(GREETER).set_property("nameBox", "text", "Your name"))
    assert changed_lines(GREETER, result) == [9]
    assert result.splitlines()[8] == '    nameBox.text = "Your name"'


def test_set_property_adds_a_line_after_the_controls_own_or_after_the_declarations():
    layout = read_layout(GREETER)
    own = edited(GREETER, layout.set_property("nameBox", "enabled", False)).splitlines()
    assert own[8:10] == ['    nameBox.text = "placeholder"', "    nameBox.enabled = false"]
    fresh = edited(GREETER, layout.set_property("btnGreet", "color", "darkblue")).splitlines()
    assert fresh[6:8] == ["    timer as clock", '    btnGreet.color = "darkblue"']


def test_set_property_writes_lists_and_keeps_a_trailing_comment():
    source = 'window "W", 200, 100:\n    listbox as fruit at 0, 0, 20, 20\n    fruit.items = ["a"]   # the fruit\n'
    result = edited(source, read_layout(source).set_property("fruit", "items", ["Apple", "Kiwi"]))
    assert result.splitlines()[2] == '    fruit.items = ["Apple", "Kiwi"]   # the fruit'
    assert read_layout(result).control("fruit").properties["items"].value == ["Apple", "Kiwi"]


def test_a_calculated_property_cannot_be_set_from_the_designer():
    source = 'window "W", 200, 100:\n    label "A" as a1 at 0, 0, 20, 20\n    a1.text = str(1)\n'
    with pytest.raises(LayoutError, match="set by a calculation"):
        read_layout(source).set_property("a1", "text", "x")


def test_remove_property():
    result = edited(GREETER, read_layout(GREETER).remove_property("nameBox", "text"))
    assert result == GREETER.replace('    nameBox.text = "placeholder"\n', "")
    assert read_layout(GREETER).remove_property("nameBox", "color") == []


def test_add_handler_goes_at_the_end_of_the_window_and_says_where_to_type():
    source = 'window "W", 200, 100:\n    button "A" as a1 at 0, 0, 20, 20\n    # the end\n\n# after the window\n'
    edits, cursor = read_layout(source).add_handler("a1")
    result = edited(source, edits)
    assert result == (
        'window "W", 200, 100:\n    button "A" as a1 at 0, 0, 20, 20\n    # the end\n'
        '\n    on click a1:\n        print "a1: click"\n'
        "\n# after the window\n"
    )
    assert result.splitlines()[cursor - 1] == '        print "a1: click"'
    assert read_layout(result).control("a1").handlers == {"click": 5}


def test_add_handler_when_the_text_has_no_final_line_ending():
    source = 'window "W", 200, 100:\n    timer as t1'
    edits, cursor = read_layout(source).add_handler("t1")
    result = edited(source, edits)
    assert result == 'window "W", 200, 100:\n    timer as t1\n\n    on tick t1:\n        print "t1: tick"\n'
    assert result.splitlines()[cursor - 1] == '        print "t1: tick"'


def test_add_handler_that_exists_only_says_where_it_is():
    edits, cursor = read_layout(GREETER).add_handler("btnGreet")
    assert edits == []
    assert GREETER.splitlines()[cursor - 1].strip() == "nameLabel.text = greeting_for(nameBox.text)"


def test_add_handler_uses_tabs_where_the_program_does():
    source = 'window "W", 200, 100:\n\tbutton "A" as a1 at 0, 0, 20, 20\n'
    result = edited(source, read_layout(source).add_handler("a1", "click")[0])
    assert result.endswith('\n\ton click a1:\n\t\tprint "a1: click"\n')


def test_a_kind_with_no_events_has_no_handler():
    with pytest.raises(LayoutError, match="a label has no events"):
        read_layout(GREETER).add_handler("nameLabel")


# ---------------------------------------------------------------------------
# apply_edits and value writing
# ---------------------------------------------------------------------------


def test_apply_edits_takes_them_in_any_order():
    source = "abc\ndef\n"
    edits = [Edit((1, 0), (1, 1), "X"), Edit((2, 1), (2, 2), "YY"), Edit((3, 0), (3, 0), "end\n")]
    assert apply_edits(source, edits) == "Xbc\ndYYf\nend\n"
    assert apply_edits(source, list(reversed(edits))) == "Xbc\ndYYf\nend\n"


def test_apply_edits_refuses_overlapping_changes():
    with pytest.raises(LayoutError, match="overlap"):
        apply_edits("abcdef\n", [Edit((1, 0), (1, 3), "x"), Edit((1, 2), (1, 4), "y")])


@pytest.mark.parametrize(
    "value, text",
    [
        (True, "true"),
        (False, "false"),
        (3, "3"),
        (3.0, "3"),
        (-2.5, "-2.5"),
        ('say "hi"\\', '"say \\"hi\\"\\\\"'),
        (["a", 1, True], '["a", 1, true]'),
        ([], "[]"),
    ],
)
def test_format_value_round_trips_through_the_parser(value, text):
    assert format_value(value) == text
    source = f'window "W", 10, 10:\n    label "A" as a1 at 0, 0, 1, 1\n    a1.text = {text}\n'
    read = read_layout(source).control("a1").properties["text"].value
    assert read == value and type(read) is type(value if not isinstance(value, float) or value != int(value) else int(value))


def test_quote_escapes_what_the_lexer_unescapes():
    text = 'tab\there "q" back\\slash\r\nend'
    assert tokenize(quote(text) + "\n")[0].value == text


# ---------------------------------------------------------------------------
# Where a locked control is drawn
# ---------------------------------------------------------------------------


def test_a_movable_control_is_shown_where_it_is():
    assert read_layout(GREETER).control("btnGreet").shown == (120, 44, 80, 24)
    assert read_layout(GREETER).control("clock").shown is None


def test_a_locked_control_is_shown_where_its_sums_put_it():
    source = (
        'window "W", 200, 100:\n    margin = 10\n    gap = margin / 2\n'
        '    button "A" as a1 at margin, margin + gap, 200 - 2 * margin, 24\n'
        "    margin = 99\n"
        '    button "B" as b1 at margin, 0, 10, 10\n'
    )
    layout = read_layout(source)
    assert layout.control("a1").locked and layout.control("a1").shown == (10, 15, 180, 24)
    assert layout.control("b1").shown == (99, 0, 10, 10)


@pytest.mark.parametrize(
    "setup, expr",
    [
        ("", "nobody"),
        ("n = num(\"3\")", "n"),
        ("n = 3\n    n = random_int(1, 9)", "n"),
        ("n = 0", "10 / n"),
        ('n = "3"', "n + 1"),
        ("", "window.width"),
    ],
)
def test_a_locked_control_that_needs_the_program_to_run_is_not_shown(setup, expr):
    source = f'window "W", 200, 100:\n    x = 1\n    {setup}\n    button "A" as a1 at {expr}, 0, 10, 10\n'
    item = read_layout(source).control("a1")
    assert item.locked and item.shown is None


# ---------------------------------------------------------------------------
# Menus
# ---------------------------------------------------------------------------

from leopard_lang.layout import MenuSpec  # noqa: E402

MENUS = '''window "Editor", 500, 400:
    textedit as editorBox at 0, 0, 500, 380

    menu "&File" as fileMenu:
        item "&New" as mnuNew
        # a comment inside the menu
        separator
        submenu "Open &Recent" as mnuRecent:
            item "report.lep" as mnuRecent1
        item "E&xit" as mnuExit

    menu "&View" as viewMenu:
        checkitem "Show &Toolbar" as mnuToolbar

    on click mnuNew:
        editorBox.text = ""

    on click mnuExit:
        close_window()

    on change mnuToolbar:
        editorBox.enabled = mnuToolbar.checked
'''


def test_menu_specs_read_what_is_there():
    file_menu, view_menu = read_layout(MENUS).menu_specs()
    assert (file_menu.kind, file_menu.title, file_menu.name, file_menu.original_name) == ("menu", "&File", "fileMenu", "fileMenu")
    assert [c.kind for c in file_menu.children] == ["item", "separator", "submenu", "item"]
    assert view_menu.children[0].kind == "checkitem"


def test_setting_the_menus_to_what_they_are_changes_nothing():
    layout = read_layout(MENUS)
    assert layout.set_menus(layout.menu_specs()) == []


def test_changing_a_title_rewrites_the_menu_blocks_only():
    layout = read_layout(MENUS)
    specs = layout.menu_specs()
    specs[0].children[0].title = "&New file"
    result = edited(MENUS, layout.set_menus(specs))
    assert '        item "&New file" as mnuNew\n' in result
    head, tail = MENUS.split('    menu "&File"')[0], MENUS[MENUS.index("    on click mnuNew:"):]
    assert result.startswith(head) and result.endswith(tail)
    assert [m.name for m in read_layout(result).menus] == ["fileMenu", "viewMenu"]


def test_renaming_a_menu_entry_renames_its_handler_and_uses():
    layout = read_layout(MENUS)
    specs = layout.menu_specs()
    specs[1].children[0].name = "mnuBar"
    result = edited(MENUS, layout.set_menus(specs))
    assert "mnuToolbar" not in result
    assert "    on change mnuBar:\n        editorBox.enabled = mnuBar.checked\n" in result


def test_adding_and_reordering_menu_entries():
    layout = read_layout(MENUS)
    specs = layout.menu_specs()
    specs[1].children.append(MenuSpec("item", "Zoom &In", "mnuZoomIn"))
    specs.append(MenuSpec("menu", "&Help", "helpMenu", [MenuSpec("item", "&About", "mnuAbout")]))
    specs[0], specs[1] = specs[1], specs[0]
    result = edited(MENUS, layout.set_menus(specs))
    menus = read_layout(result).menus
    assert [m.name for m in menus] == ["viewMenu", "fileMenu", "helpMenu"]
    assert [c.name for c in menus[0].children] == ["mnuToolbar", "mnuZoomIn"]
    assert menus[1].children[2].children[0].name == "mnuRecent1"
    assert read_layout(result).menus[1].children[0].handlers == {"click": result.splitlines().index("    on click mnuNew:") + 1}


def test_removing_a_menu_entry_takes_its_handler_unless_told_not_to():
    layout = read_layout(MENUS)
    specs = layout.menu_specs()
    del specs[0].children[3]  # Exit
    assert layout.removed_menu_handlers(specs) == {"mnuExit": [18]}
    result = edited(MENUS, layout.set_menus(specs))
    assert "mnuExit" not in result and "close_window" not in result
    kept = apply_edits(MENUS, layout.set_menus(specs, remove_handlers=False))
    assert "    on click mnuExit:\n        close_window()\n" in kept and 'as mnuExit' not in kept


def test_removing_every_menu():
    result = edited(MENUS, read_layout(MENUS).set_menus([]))
    assert "menu" not in result and "mnu" not in result
    assert result == 'window "Editor", 500, 400:\n    textedit as editorBox at 0, 0, 500, 380\n'


def test_menus_added_to_a_window_that_had_none_go_after_the_declarations():
    specs = [MenuSpec("menu", "&File", "fileMenu", [MenuSpec("item", 'Say "hi"', "mnuHi"), MenuSpec("separator")])]
    result = edited(GREETER, read_layout(GREETER).set_menus(specs))
    lines = result.splitlines()
    assert lines[7:11] == ['    menu "&File" as fileMenu:', '        item "Say \\"hi\\"" as mnuHi', "        separator", ""]
    assert lines[:7] + lines[10:] == GREETER.splitlines()


@pytest.mark.parametrize(
    "specs, message",
    [
        ([MenuSpec("item", "Loose", "loose1")], "only menus can sit on the menu bar"),
        ([MenuSpec("menu", "Empty", "emptyMenu")], "needs at least one entry"),
        ([MenuSpec("menu", "M", "m1", [MenuSpec("item", "A", "editorBox")])], "already used"),
        ([MenuSpec("menu", "M", "m1", [MenuSpec("item", "A", "a1"), MenuSpec("item", "B", "a1")])], "both named 'a1'"),
        ([MenuSpec("menu", "M", "m1", [MenuSpec("item", "A", "two words")])], "cannot be used as a name"),
        ([MenuSpec("menu", "M", "m1", [MenuSpec("menu", "Inner", "m2", [MenuSpec("separator")])])], "use a submenu"),
        ([MenuSpec("menu", "M", "m1", [MenuSpec("item", "A", "a1", [MenuSpec("separator")])])], "cannot hold other entries"),
    ],
)
def test_set_menus_refusals(specs, message):
    with pytest.raises(LayoutError, match=message):
        read_layout(MENUS).set_menus(specs)


def test_a_menu_entry_may_take_the_name_another_entry_had():
    layout = read_layout(MENUS)
    specs = layout.menu_specs()
    del specs[0].children[3]  # Exit goes...
    specs[0].children[0].name = "mnuExit"  # ...and New takes its name
    result = edited(MENUS, layout.set_menus(specs))
    assert '        item "&New" as mnuExit\n' in result
    assert result.count("on click mnuExit:") == 1 and 'editorBox.text = ""' in result
    assert "close_window" not in result


# ---------------------------------------------------------------------------
# Copy and paste of controls
# ---------------------------------------------------------------------------

COPYABLE = '''window "Form", 300, 200:
    gap = 10
    button "Go" as btnGo at 20, 30, 80, 25
    listbox as names at gap, 60, 100, 80
    label "?" as where at mouse_x(), 0, 50, 20
    timer as clock
    btnGo.enabled = false
    btnGo.text = "Go " & str(gap)
    names.items = ["a", "b"]
    clock.interval = 500

    on click btnGo:
        print "went"
'''


def test_copy_carries_kind_caption_place_and_plain_properties():
    copies, notes = read_layout(COPYABLE).copy_controls(["clock", "btnGo"])
    assert copies == [  # in declaration order, whatever order they were picked in
        {"kind": "button", "name": "btnGo", "x": 20, "y": 30, "w": 80, "h": 25, "caption": "Go",
         "properties": {"enabled": False}},
        {"kind": "timer", "name": "clock", "properties": {"interval": 500}},
    ]
    assert notes == ["'btnGo' was copied without its 'text', which the program works out"]


def test_copy_uses_a_worked_out_place_when_it_can_be_known_and_says_when_it_cannot():
    copies, notes = read_layout(COPYABLE).copy_controls(["names", "where"])
    assert [(c["name"], c["x"]) for c in copies] == [("names", 10)]
    assert notes == ["'where' was not copied: its place is worked out when the program runs"]


def test_paste_adds_renamed_copies_after_the_declarations_and_leaves_the_rest_alone():
    layout = read_layout(COPYABLE)
    copies, _ = layout.copy_controls(["btnGo", "names", "clock"])
    edits, new_names = layout.paste_controls(copies)
    assert new_names == ["button1", "listbox1", "timer1"]
    after = apply_edits(COPYABLE, edits)
    added = '''    button "Go" as button1 at 30, 40, 80, 25
    listbox as listbox1 at 20, 70, 100, 80
    timer as timer1
    button1.enabled = false
    listbox1.items = ["a", "b"]
    timer1.interval = 500
'''
    assert after == COPYABLE.replace("    timer as clock\n", "    timer as clock\n" + added)
    pasted = read_layout(after)
    assert pasted.control("button1").handlers == {}  # event handlers are not copied
    assert pasted.control("btnGo").handlers == {"click": 12 + 6}


def test_pasting_twice_steps_clear_of_the_first_paste_and_names_go_on():
    layout = read_layout(COPYABLE)
    copies, _ = layout.copy_controls(["btnGo"])
    edits, _ = layout.paste_controls(copies)
    once = read_layout(apply_edits(COPYABLE, edits))
    edits, new_names = once.paste_controls(copies)
    assert new_names == ["button2"]
    twice = read_layout(apply_edits(once.source, edits))
    assert twice.control("button2").shown == (40, 50, 80, 25)


def test_paste_into_another_window_keeps_the_place_if_free_and_comes_inside_if_outside():
    copies, _ = read_layout(COPYABLE).copy_controls(["btnGo", "names"])
    other = read_layout('window "Other", 400, 300:\n    label "x" as button1 at 0, 0, 10, 10')
    edits, new_names = other.paste_controls(copies)
    assert new_names == ["button2", "listbox1"]  # `button1` is taken there
    result = read_layout(apply_edits(other.source, edits))
    assert result.control("button2").shown == (20, 30, 80, 25)
    assert result.control("listbox1").shown == (10, 60, 100, 80)

    small = read_layout('window "Small", 5, 200:\n    label "x" as a at 0, 0, 10, 10')
    edits, _ = small.paste_controls(copies)
    result = read_layout(apply_edits(small.source, edits))
    # Moved together so the leftmost starts at 10, 10: the arrangement is kept.
    assert result.control("listbox1").shown == (10, 40, 100, 80)
    assert result.control("button1").shown == (20, 10, 80, 25)


@pytest.mark.parametrize(
    "copies",
    [
        None,
        [],
        "button",
        [{"kind": "window"}],
        [{"kind": "button", "x": 1, "y": 1, "w": 10}],
        [{"kind": "button", "x": "1", "y": 1, "w": 10, "h": 10}],
        [{"kind": "button", "x": 1, "y": 1, "w": 0, "h": 10}],
        [{"kind": "button", "x": 1, "y": 1, "w": 10, "h": 10, "caption": 5}],
        [{"kind": "timer", "properties": {"interval = 1\nprint 1 #": 5}}],
        [{"kind": "timer", "properties": {"interval": {"a": 1}}}],
        [{"kind": "timer", "properties": {"interval": [[1]]}}],
    ],
)
def test_paste_refuses_what_is_not_copied_controls(copies):
    with pytest.raises(LayoutError):
        read_layout(COPYABLE).paste_controls(copies)


# ---------------------------------------------------------------------------
# Aligning controls
# ---------------------------------------------------------------------------

ALIGNABLE = '''window "Form", 400, 300:
    gap = 10
    button "A" as a at 20, 30, 80, 25   # first
    button "B" as b at 150, 10, 60, 40
    button "C" as c at 300, 100, 50, 20
    label "L" as fixed at gap, 200, 50, 20
    timer as clock

    on click a:
        print "a"
'''


def aligned(how, names=("a", "b", "c"), source=ALIGNABLE):
    layout = read_layout(source)
    after = read_layout(apply_edits(source, layout.align(list(names), how)))
    return {name: after.control(name).shown for name in names}


@pytest.mark.parametrize(
    "how, expected",
    [
        ("left", {"a": (20, 30, 80, 25), "b": (20, 10, 60, 40), "c": (20, 100, 50, 20)}),
        ("right", {"a": (270, 30, 80, 25), "b": (290, 10, 60, 40), "c": (300, 100, 50, 20)}),
        ("top", {"a": (20, 10, 80, 25), "b": (150, 10, 60, 40), "c": (300, 10, 50, 20)}),
        ("bottom", {"a": (20, 95, 80, 25), "b": (150, 80, 60, 40), "c": (300, 100, 50, 20)}),
        # They take up 20..350 across and 10..120 down: centres at 185 and 65.
        ("centres", {"a": (145, 30, 80, 25), "b": (155, 10, 60, 40), "c": (160, 100, 50, 20)}),
        ("middles", {"a": (20, 53, 80, 25), "b": (150, 45, 60, 40), "c": (300, 55, 50, 20)}),
        ("same_width", {"a": (20, 30, 80, 25), "b": (150, 10, 80, 40), "c": (300, 100, 80, 20)}),
        ("same_height", {"a": (20, 30, 80, 40), "b": (150, 10, 60, 40), "c": (300, 100, 50, 40)}),
        ("same_size", {"a": (20, 30, 80, 40), "b": (150, 10, 80, 40), "c": (300, 100, 80, 40)}),
        # Across: 200 free between a's right (100) and c's left (300), less b's 60: two gaps of 70.
        ("space_across", {"a": (20, 30, 80, 25), "b": (170, 10, 60, 40), "c": (300, 100, 50, 20)}),
        # Down, top to bottom b, a, c: 50 free between b's bottom (50) and c's top (100), less a's 25.
        ("space_down", {"a": (20, 63, 80, 25), "b": (150, 10, 60, 40), "c": (300, 100, 50, 20)}),
        # The group is 330 wide in a 400 window: its left goes from 20 to 35.
        ("window_across", {"a": (35, 30, 80, 25), "b": (165, 10, 60, 40), "c": (315, 100, 50, 20)}),
        # ... and 110 tall in a 300 window: its top goes from 10 to 95.
        ("window_down", {"a": (20, 115, 80, 25), "b": (150, 95, 60, 40), "c": (300, 185, 50, 20)}),
    ],
)
def test_align(how, expected):
    assert aligned(how) == expected


def test_every_alignment_is_tested():
    marks = [mark for mark in test_align.pytestmark if mark.name == "parametrize"]
    assert {case[0] for case in marks[0].args[1]} == set(ALIGNMENTS)


def test_align_changes_only_the_numbers_it_must():
    layout = read_layout(ALIGNABLE)
    after = apply_edits(ALIGNABLE, layout.align(["a", "b", "c"], "left"))
    assert after == ALIGNABLE.replace("at 150, 10, 60, 40", "at 20, 10, 60, 40").replace(
        "at 300, 100, 50, 20", "at 20, 100, 50, 20"
    )
    assert layout.align(["a", "b", "c"], "left") and not read_layout(after).align(["a", "b", "c"], "left")


def test_align_leaves_out_what_cannot_be_moved():
    # `fixed` is placed by a calculation and `clock` has no place: only a and b line up.
    layout = read_layout(ALIGNABLE)
    after = read_layout(apply_edits(ALIGNABLE, layout.align(["a", "b", "fixed", "clock"], "left")))
    assert after.control("b").shown == (20, 10, 60, 40)
    assert "at gap, 200, 50, 20" in after.source


def test_one_control_can_be_centred_in_the_window():
    assert aligned("window_across", names=("a",)) == {"a": (160, 30, 80, 25)}


@pytest.mark.parametrize(
    "names, how, message",
    [
        (["a"], "left", "at least 2"),
        (["a", "fixed"], "top", "at least 2"),
        (["a", "b"], "space_across", "at least 3"),
        (["clock"], "window_across", "can be moved"),
        (["a", "b"], "diagonal", "not a way"),
    ],
)
def test_align_refusals(names, how, message):
    with pytest.raises(LayoutError, match=message):
        read_layout(ALIGNABLE).align(names, how)


# ---------------------------------------------------------------------------
# Tab order
# ---------------------------------------------------------------------------

TABBED = '''# A form
window "Form", 400, 300:
    groupbox "Who" as whoBox at 5, 5, 390, 80
    label "Name:" as nameLabel at 10, 30, 60, 24
    textbox as nameBox at 80, 30, 120, 24   # the name
    button "OK" as okButton at 300, 200, 80, 25
    checkbox "Member" as member at 220, 32, 100, 24
    timer as clock
    listbox as choices at 10, 100, 120, 80

    nameBox.text = "?"

    on click okButton:
        print nameBox.text
'''


def test_tab_order_is_the_declaration_order_of_the_controls_tab_stops_at():
    assert read_layout(TABBED).tab_order() == ["nameBox", "okButton", "member", "choices"]


def test_reading_order_goes_row_by_row_then_left_to_right():
    # member's top (32) is within half of nameBox's height of nameBox's top (30): one row.
    assert read_layout(TABBED).reading_order() == ["nameBox", "member", "choices", "okButton"]


def test_set_tab_order_exchanges_only_those_declaration_lines():
    layout = read_layout(TABBED)
    after = apply_edits(TABBED, layout.set_tab_order(["nameBox", "member", "choices", "okButton"]))
    assert after == '''# A form
window "Form", 400, 300:
    groupbox "Who" as whoBox at 5, 5, 390, 80
    label "Name:" as nameLabel at 10, 30, 60, 24
    textbox as nameBox at 80, 30, 120, 24   # the name
    checkbox "Member" as member at 220, 32, 100, 24
    listbox as choices at 10, 100, 120, 80
    timer as clock
    button "OK" as okButton at 300, 200, 80, 25

    nameBox.text = "?"

    on click okButton:
        print nameBox.text
'''
    again = read_layout(after)
    assert again.tab_order() == ["nameBox", "member", "choices", "okButton"]
    # Nothing about any control changed but where its line is.
    for name in ("whoBox", "nameLabel", "nameBox", "okButton", "member", "clock", "choices"):
        before, now = layout.control(name), again.control(name)
        assert (now.kind, now.caption, now.shown, set(now.properties)) == (
            before.kind, before.caption, before.shown, set(before.properties)
        )
    assert again.control("okButton").handlers == {"click": 13}
    assert again.control("whoBox").line == 3 and again.control("nameLabel").line == 4  # stayed put


def test_set_tab_order_to_the_same_order_changes_nothing():
    layout = read_layout(TABBED)
    assert layout.set_tab_order(layout.tab_order()) == []


@pytest.mark.parametrize(
    "names",
    [["nameBox", "okButton"], ["nameBox", "okButton", "member", "choices", "whoBox"],
     ["nameBox", "nameBox", "member", "choices"], []],
)
def test_set_tab_order_wants_the_same_controls_each_once(names):
    with pytest.raises(LayoutError, match="same controls"):
        read_layout(TABBED).set_tab_order(names)


def test_a_control_is_not_moved_below_a_line_that_uses_it():
    source = TABBED.replace('    nameBox.text = "?"\n', "").replace(
        "    checkbox", '    nameBox.text = "?"\n    checkbox'
    )
    layout = read_layout(source)
    with pytest.raises(LayoutError, match="line 7 uses it"):
        layout.set_tab_order(["okButton", "member", "choices", "nameBox"])
    # Uses inside an event handler run later, so they are no obstacle.
    assert layout.set_tab_order(["nameBox", "member", "choices", "okButton"])


def test_a_control_placed_by_a_calculation_may_go_later_but_not_earlier():
    source = '''window "Form", 400, 300:
    button "A" as a at 10, 10, 80, 25
    gap = 100
    button "B" as b at gap, 10, 80, 25
    button "C" as c at 200, 10, 80, 25
'''
    layout = read_layout(source)
    with pytest.raises(LayoutError, match="'b' is placed by a calculation"):
        layout.set_tab_order(["b", "a", "c"])
    after = read_layout(apply_edits(source, layout.set_tab_order(["a", "c", "b"])))
    assert after.tab_order() == ["a", "c", "b"]
    assert after.control("b").shown == (100, 10, 80, 25)


def test_a_calculated_place_that_would_come_out_different_is_refused():
    source = '''window "Form", 400, 300:
    gap = 100
    button "B" as b at gap, 10, 80, 25
    gap = 200
    button "C" as c at 300, 10, 80, 25
'''
    with pytest.raises(LayoutError, match="'b' would end up somewhere else"):
        read_layout(source).set_tab_order(["c", "b"])


def test_tab_stop_kinds_are_the_kinds_the_running_controls_take_tab_focus_for():
    QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
    from PyQt6.QtCore import Qt

    from leopard_lang.gui.window_builder import make_control_widget

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    takes_tab = set()
    for kind in CONTROL_KINDS:
        widget = make_control_widget(kind, None, 50, 50)
        if widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
            takes_tab.add(kind)
        widget.deleteLater()
    assert takes_tab == set(TAB_STOP_KINDS)


def test_the_running_window_tabs_in_the_order_that_was_set():
    """The point of it all: after `set_tab_order`, the real window's Tab key agrees."""
    QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
    from leopard_lang.gui.app_host import run_window

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def tab_chain(source):
        window = run_window(parse(tokenize(source)), existing_app=app)
        try:
            layout = read_layout(source)
            by_widget = {}
            children = [w for w in window.children() if isinstance(w, QtWidgets.QWidget)]
            controls = [item for item in layout.controls if not item.is_component]
            assert len(children) == len(controls)
            for widget, item in zip(children, controls):  # children are in creation order
                by_widget[widget] = item.name
            first = next(w for w in children if by_widget[w] in layout.tab_order())
            chain, widget = [], first
            while True:
                if widget in by_widget and by_widget[widget] in layout.tab_order():
                    chain.append(by_widget[widget])
                widget = widget.nextInFocusChain()
                if widget is first:
                    return chain
        finally:
            window.close()
            window.deleteLater()

    assert tab_chain(TABBED) == ["nameBox", "okButton", "member", "choices"]
    wanted = ["choices", "nameBox", "member", "okButton"]
    changed = apply_edits(TABBED, read_layout(TABBED).set_tab_order(wanted))
    assert tab_chain(changed) == wanted


# ---------------------------------------------------------------------------
# Front and back
# ---------------------------------------------------------------------------

STACKED = '''window "Form", 400, 300:
    # the name
    textbox as nameBox at 20, 30, 120, 24
    button "OK" as okButton at 30, 40, 80, 25   # overlaps nameBox
    timer as clock
    nameBox.text = "?"

    label "Far" as farLabel at 300, 200, 50, 20
    groupbox "Who" as whoBox at 5, 5, 200, 100
    checkbox "Member" as member at 60, 50, 100, 24

    on click okButton:
        print nameBox.text
'''


# The same without the line that uses nameBox, which pins nameBox above it.
STACKED_FREE = STACKED.replace('    nameBox.text = "?"\n', "")


def restacked(names, how, source=STACKED):
    layout = read_layout(source)
    after = read_layout(apply_edits(source, layout.restack(list(names), how)))
    return [item.name for item in after.controls]


def test_declaration_order_is_back_to_front():
    assert [c.name for c in read_layout(STACKED).controls] == [
        "nameBox", "okButton", "clock", "farLabel", "whoBox", "member",
    ]


def test_send_to_back_moves_only_that_line_to_before_the_first_control():
    layout = read_layout(STACKED)
    after = apply_edits(STACKED, layout.restack(["whoBox"], "back"))
    group = '    groupbox "Who" as whoBox at 5, 5, 200, 100\n'
    assert after == STACKED.replace(group, "").replace("    textbox as nameBox", group + "    textbox as nameBox")
    again = read_layout(after)
    assert again.tab_order() == layout.tab_order()  # a groupbox is no tab stop: tab order is untouched
    assert again.control("okButton").handlers == {"click": 12}
    assert again.control("nameBox").properties["text"].value == "?"


def test_bring_to_front_moves_the_line_to_after_the_last_control():
    assert restacked(["nameBox"], "front", STACKED_FREE) == [
        "okButton", "clock", "farLabel", "whoBox", "member", "nameBox",
    ]


def test_several_keep_their_order_among_themselves():
    assert restacked(["farLabel", "nameBox"], "front", STACKED_FREE) == [
        "okButton", "clock", "whoBox", "member", "nameBox", "farLabel",
    ]
    assert restacked(["member", "farLabel"], "back") == [
        "farLabel", "member", "nameBox", "okButton", "clock", "whoBox",
    ]


def test_forward_and_backward_step_past_the_nearest_control_that_overlaps():
    # farLabel is next in the file after okButton but nowhere near it; whoBox overlaps it.
    assert restacked(["okButton"], "forward") == ["nameBox", "clock", "farLabel", "whoBox", "okButton", "member"]
    assert restacked(["member"], "backward") == ["nameBox", "okButton", "clock", "farLabel", "member", "whoBox"]
    assert restacked(["okButton"], "backward") == ["okButton", "nameBox", "clock", "farLabel", "whoBox", "member"]


def test_restacking_what_is_already_there_changes_nothing():
    layout = read_layout(STACKED)
    assert layout.restack(["member"], "front") == []
    assert layout.restack(["nameBox"], "back") == []


def test_the_other_controls_keep_their_tab_order():
    layout = read_layout(STACKED)
    after = read_layout(apply_edits(STACKED, layout.restack(["okButton"], "front")))
    assert layout.tab_order() == ["nameBox", "okButton", "member"]
    assert after.tab_order() == ["nameBox", "member", "okButton"]  # only the one moved changed place


@pytest.mark.parametrize(
    "names, how, message",
    [
        (["clock"], "front", "select a control on the window"),
        ([], "back", "select a control on the window"),
        (["nameBox", "okButton"], "forward", "select one control"),
        (["farLabel"], "forward", "nothing that overlaps 'farLabel' is in front of it"),
        (["nameBox"], "backward", "nothing that overlaps 'nameBox' is behind it"),
        (["nameBox"], "sideways", "not a way"),
        # nameBox.text = "?" on line 6 needs nameBox declared above it.
        (["nameBox"], "front", "line 6 uses it"),
    ],
)
def test_restack_refusals(names, how, message):
    with pytest.raises(LayoutError, match=message):
        read_layout(STACKED).restack(names, how)


def test_a_control_placed_by_a_calculation_can_come_forward_but_not_go_back():
    source = '''window "Form", 400, 300:
    button "A" as a at 10, 10, 80, 25
    gap = 20
    button "B" as b at gap, 15, 80, 25
    button "C" as c at 30, 20, 80, 25
'''
    layout = read_layout(source)
    with pytest.raises(LayoutError, match="'b' is placed by a calculation"):
        layout.restack(["b"], "back")
    after = read_layout(apply_edits(source, layout.restack(["b"], "front")))
    assert [item.name for item in after.controls] == ["a", "c", "b"]
    assert after.control("b").shown == (20, 15, 80, 25)


def test_the_running_window_stacks_as_was_set():
    QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
    from PyQt6.QtCore import QPoint

    from leopard_lang.gui.app_host import run_window

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def on_top_at(source, x, y):
        window = run_window(parse(tokenize(source)), existing_app=app)
        try:
            return type(window.childAt(QPoint(x, y))).__name__
        finally:
            window.close()
            window.deleteLater()

    source = STACKED_FREE
    assert on_top_at(source, 100, 45) == "QGroupBox"  # the groupbox, declared later, covers the button
    behind = apply_edits(source, read_layout(source).restack(["whoBox"], "back"))
    assert on_top_at(behind, 100, 45) == "QPushButton"


# ---------------------------------------------------------------------------
# The window's own properties: window.background, window.color, window.font
# ---------------------------------------------------------------------------

PLAIN = 'window "Form", 300, 200:\n\n    button "Go" as go1 at 10, 10, 80, 25\n'


def test_window_property_lines_are_read():
    source = PLAIN.replace("\n\n", '\n    window.background = "lightblue"\n    window.color = pick()\n\n')
    props = read_layout(source).window_properties
    assert (props["background"].value, props["background"].literal, props["background"].line) == ("lightblue", True, 2)
    assert (props["color"].value, props["color"].literal) == ("pick()", False)
    assert read_layout(PLAIN).window_properties == {}


def test_a_window_property_is_added_at_the_top_of_the_window_then_changed_then_removed():
    layout = read_layout(PLAIN)
    one = edited(PLAIN, layout.set_window_property("background", "lightblue"))
    assert one == 'window "Form", 300, 200:\n    window.background = "lightblue"\n\n    button "Go" as go1 at 10, 10, 80, 25\n'
    two = edited(one, read_layout(one).set_window_property("color", "navy"))
    assert two.splitlines()[1:3] == ['    window.background = "lightblue"', '    window.color = "navy"']
    three = edited(two, read_layout(two).set_window_property("background", "#ffeecc"))
    assert three.splitlines()[1] == '    window.background = "#ffeecc"'
    assert read_layout(three).set_window_property("background", "#ffeecc") == []
    back = edited(three, read_layout(three).remove_window_property("background"))
    back = edited(back, read_layout(back).remove_window_property("color"))
    assert back == PLAIN
    assert read_layout(PLAIN).remove_window_property("background") == []


def test_a_window_property_can_be_set_on_an_empty_window():
    source = 'window "Form", 300, 200:\n'
    result = edited(source, read_layout(source).set_window_property("background", "black"))
    assert result == 'window "Form", 300, 200:\n    window.background = "black"\n'
    assert edited(result, read_layout(result).remove_window_property("background")) == source


def test_a_calculated_window_property_is_left_to_the_code():
    source = PLAIN.replace("\n\n", "\n    window.background = pick()\n\n")
    with pytest.raises(LayoutError, match="window.background.*calculation"):
        read_layout(source).set_window_property("background", "red")
