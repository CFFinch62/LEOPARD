"""The visual designer in the IDE (leopard_ide/app/designer), driven without a display.

The text layer under it has its own tests (test_layout.py). These check the part a
person touches: that mouse, keys, toolbox and Properties window each end up as the
right change to the program's text, and that the text is always what is shown.
"""

import pytest

QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QMouseEvent  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QPlainTextEdit  # noqa: E402

from leopard_ide.app.designer import DesignerPanel  # noqa: E402
from leopard_ide.app.designer.canvas import GRID, snap  # noqa: E402
from leopard_ide.app.designer.panel import NEW_WINDOW, replace_text  # noqa: E402
from leopard_ide.app.designer.properties import component_properties, parse_value, rows_for  # noqa: E402
from leopard_lang.layout import read_layout  # noqa: E402
from leopard_lang.lexer import tokenize  # noqa: E402
from leopard_lang.parser import parse  # noqa: E402

GREETER = '''# Greeter
window "Greeter", 360, 160:

    label "Your name:" as nameLabel at 10, 10, 100, 24
    textbox as nameBox at 120, 10, 200, 24   # where the name goes
    button "Greet" as btnGreet at 120, 45, 80, 25
    timer as clock

    nameBox.text = "placeholder"

    on click btnGreet:
        nameLabel.text = nameBox.text
'''


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def designer(qapp):
    """`make(text)` -> (panel, editor): a designer showing a program, as in the IDE."""
    made = []

    def make(text: str = GREETER):
        editor = QPlainTextEdit()
        editor.setPlainText(text)
        editor.document().clearUndoRedoStacks()
        panel = DesignerPanel()
        panel.resize(900, 600)
        panel.show()
        panel.set_editor(editor)
        panel.reload()
        made.append((panel, editor))
        return panel, editor

    yield make
    for panel, editor in made:
        panel.close()
        panel.deleteLater()
        editor.deleteLater()


def centre(panel, name) -> QPoint:
    canvas = panel.canvas
    return canvas._rect(canvas._item(name)).center()


def drag(canvas, start: QPoint, end: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, modifiers, start)
    steps = 4
    for i in range(1, steps + 1):
        point = QPoint(start.x() + (end.x() - start.x()) * i // steps, start.y() + (end.y() - start.y()) * i // steps)
        # QTest.mouseMove cannot hold a modifier key down, so the move is sent by hand.
        move = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(point), QPointF(canvas.mapToGlobal(point)),
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, modifiers,
        )
        QApplication.sendEvent(canvas, move)
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, modifiers, end)


def changed_lines(before: str, after: str) -> list[int]:
    a, b = before.splitlines(), after.splitlines()
    assert len(a) == len(b)
    return [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y]


# ---------------------------------------------------------------------------
# Showing a program
# ---------------------------------------------------------------------------


def test_shows_the_window_and_its_controls(designer):
    panel, _ = designer()
    assert panel.pages.currentIndex() == 0
    assert [c.name for c in panel.layout_now().controls] == ["nameLabel", "nameBox", "btnGreet", "clock"]
    assert panel.properties_heading.text() == "Window"
    assert panel.properties.row_text("title") == "Greeter"


def test_the_picture_is_of_the_real_controls(designer):
    panel, _ = designer()
    preview = panel.canvas._preview
    assert preview.has("btnGreet") and not preview.has("clock")
    assert preview.pixmap("btnGreet").width() >= 80
    assert preview._widgets["nameBox"].text() == "placeholder"  # the program's own setting is shown


def test_a_plain_script_has_nothing_to_design(designer):
    panel, _ = designer('print "hello"\n')
    assert panel.pages.currentIndex() == 1
    assert "plain script" in panel.empty_label.text()
    assert not panel.add_window_button.isVisibleTo(panel)


def test_an_empty_program_offers_to_add_a_window(designer):
    panel, editor = designer("# my program\n")
    assert panel.add_window_button.isVisibleTo(panel)
    panel.add_window_button.click()
    assert editor.toPlainText() == "# my program\n" + NEW_WINDOW
    assert panel.pages.currentIndex() == 0
    assert [c.name for c in panel.layout_now().controls] == ["label1"]


def test_typing_in_the_code_redraws_the_design(designer):
    panel, editor = designer()
    editor.setPlainText(GREETER.replace("at 120, 45, 80, 25", "at 200, 100, 80, 25"))
    assert panel._timer.isActive()  # it waits for a pause in the typing
    panel.reload()
    assert panel.layout_now().control("btnGreet").shown == (200, 100, 80, 25)


def test_a_syntax_error_freezes_the_design_until_it_is_fixed(designer):
    panel, editor = designer()
    panel.canvas.select(["btnGreet"])
    editor.setPlainText(GREETER.replace('window "Greeter", 360, 160:', 'window "Greeter", 360:'))
    panel.reload()
    assert panel.banner.isVisibleTo(panel) and "Line 2" in panel.banner.text()
    before = editor.toPlainText()
    drag(panel.canvas, centre(panel, "btnGreet"), centre(panel, "btnGreet") + QPoint(40, 0))
    QTest.keyClick(panel.canvas, Qt.Key.Key_Delete)
    assert editor.toPlainText() == before  # nothing can be changed through a stale picture
    editor.setPlainText(GREETER)
    panel.reload()
    assert not panel.banner.isVisibleTo(panel)


# ---------------------------------------------------------------------------
# Mouse and keys
# ---------------------------------------------------------------------------


def test_clicking_selects_and_shows_its_properties(designer):
    panel, _ = designer()
    QTest.mouseClick(panel.canvas, Qt.MouseButton.LeftButton, pos=centre(panel, "btnGreet"))
    assert panel.canvas.selection() == ["btnGreet"]
    assert panel.properties_heading.text() == "button  btnGreet"
    assert (panel.properties.row_text("caption"), panel.properties.row_text("x")) == ("Greet", "120")


def test_a_click_alone_changes_nothing(designer):
    panel, editor = designer()
    QTest.mouseClick(panel.canvas, Qt.MouseButton.LeftButton, pos=centre(panel, "btnGreet"))
    assert editor.toPlainText() == GREETER
    assert not editor.document().isUndoAvailable()


def test_dragging_moves_a_control_and_changes_one_line(designer):
    panel, editor = designer()
    start = centre(panel, "btnGreet")
    drag(panel.canvas, start, start + QPoint(42, 21))
    after = editor.toPlainText()
    assert changed_lines(GREETER, after) == [6]
    assert '    button "Greet" as btnGreet at 160, 65, 80, 25' in after  # snapped to the grid
    assert panel.canvas.selection() == ["btnGreet"]


def test_alt_drag_places_freely(designer):
    panel, editor = designer()
    start = centre(panel, "btnGreet")
    drag(panel.canvas, start, start + QPoint(42, 21), Qt.KeyboardModifier.AltModifier)
    assert "as btnGreet at 162, 66, 80, 25" in editor.toPlainText()


def test_dragging_a_handle_resizes(designer):
    panel, editor = designer()
    panel.canvas.select(["btnGreet"])
    rect = panel.canvas._rect(panel.canvas._item("btnGreet"))
    drag(panel.canvas, rect.bottomRight(), rect.bottomRight() + QPoint(31, 14))
    assert "as btnGreet at 120, 45, 110, 40" in editor.toPlainText()


def test_dragging_several_keeps_them_together(designer):
    panel, editor = designer()
    panel.canvas.select(["nameLabel", "nameBox"])
    start = centre(panel, "nameBox")
    drag(panel.canvas, start, start + QPoint(0, 60))
    text = editor.toPlainText()
    assert "as nameLabel at 10, 70, 100, 24" in text and "as nameBox at 120, 70, 200, 24" in text
    assert changed_lines(GREETER, text) == [4, 5]
    editor.undo()  # one drag is one step back
    assert editor.toPlainText() == GREETER


def test_rubber_band_selects_what_it_touches(designer):
    panel, _ = designer()
    origin = panel.canvas._origin()
    drag(panel.canvas, origin + QPoint(2, 2), origin + QPoint(150, 30))
    assert panel.canvas.selection() == ["nameLabel", "nameBox"]


def test_control_click_adds_to_and_takes_from_the_selection(designer):
    panel, _ = designer()
    ctrl = Qt.KeyboardModifier.ControlModifier
    QTest.mouseClick(panel.canvas, Qt.MouseButton.LeftButton, pos=centre(panel, "btnGreet"))
    QTest.mouseClick(panel.canvas, Qt.MouseButton.LeftButton, ctrl, centre(panel, "nameBox"))
    assert panel.canvas.selection() == ["btnGreet", "nameBox"]
    QTest.mouseClick(panel.canvas, Qt.MouseButton.LeftButton, ctrl, centre(panel, "btnGreet"))
    assert panel.canvas.selection() == ["nameBox"]
    assert panel.properties_heading.text() == "textbox  nameBox"


def test_arrow_keys_nudge_and_shift_arrows_size(designer):
    panel, editor = designer()
    panel.canvas.select(["btnGreet"])
    QTest.keyClick(panel.canvas, Qt.Key.Key_Right)
    QTest.keyClick(panel.canvas, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(panel.canvas, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert f"as btnGreet at 121, {45 + GRID}, 81, 25" in editor.toPlainText()


def test_dragging_the_windows_corner_resizes_the_window(designer):
    panel, editor = designer()
    corner = panel.canvas._window_handles()["se"].center()
    drag(panel.canvas, corner, corner + QPoint(40, 20))
    assert editor.toPlainText().splitlines()[1] == 'window "Greeter", 400, 180:'
    assert changed_lines(GREETER, editor.toPlainText()) == [2]


def test_a_component_is_in_the_tray_and_can_be_selected_but_not_moved(designer):
    panel, editor = designer()
    chip = panel.canvas._chip_rect(0).center()
    assert panel.canvas.control_at(chip) == "clock"
    drag(panel.canvas, chip, chip + QPoint(50, 0))
    assert panel.canvas.selection() == ["clock"]
    assert editor.toPlainText() == GREETER
    assert panel.properties.row_text("prop:interval") == ""


def test_a_calculated_control_is_drawn_but_cannot_be_dragged(designer):
    source = 'window "W", 300, 200:\n    m = 20\n    button "A" as a1 at m, m * 2, 80, 24\n'
    panel, editor = designer(source)
    assert panel.layout_now().control("a1").shown == (20, 40, 80, 24)
    start = centre(panel, "a1")
    drag(panel.canvas, start, start + QPoint(50, 50))
    assert editor.toPlainText() == source
    assert panel.canvas.selection() == ["a1"]
    assert panel.properties.row_text("x") == "(calculated)"


def test_undo_from_the_canvas_takes_back_a_move(designer):
    panel, editor = designer()
    start = centre(panel, "btnGreet")
    drag(panel.canvas, start, start + QPoint(40, 0))
    assert editor.toPlainText() != GREETER
    QTest.keyClick(panel.canvas, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert editor.toPlainText() == GREETER
    assert panel.layout_now().control("btnGreet").shown == (120, 45, 80, 25)
    QTest.keyClick(panel.canvas, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    assert "as btnGreet at 160, 45, 80, 25" in editor.toPlainText()


# ---------------------------------------------------------------------------
# Toolbox
# ---------------------------------------------------------------------------


def tool(panel, kind):
    for row in range(panel.toolbox.count()):
        if panel.toolbox.item(row).data(Qt.ItemDataRole.UserRole) == kind:
            return panel.toolbox.item(row)
    raise KeyError(kind)


def test_drawing_a_control_with_the_toolbox(designer):
    panel, editor = designer()
    panel.toolbox.itemClicked.emit(tool(panel, "checkbox"))
    origin = panel.canvas._origin()
    drag(panel.canvas, origin + QPoint(11, 82), origin + QPoint(131, 108))
    lines = editor.toPlainText().splitlines()
    assert lines[7] == '    checkbox "Check" as checkbox1 at 10, 80, 120, 25'
    assert panel.canvas.selection() == ["checkbox1"]
    assert panel.toolbox.currentRow() == 0  # back to the pointer after one control
    assert panel.canvas._armed is None


def test_a_click_with_a_tool_drops_it_at_its_usual_size(designer):
    panel, editor = designer()
    panel.toolbox.itemClicked.emit(tool(panel, "listbox"))
    QTest.mouseClick(panel.canvas, Qt.MouseButton.LeftButton, pos=panel.canvas._origin() + QPoint(20, 80))
    assert "    listbox as listbox1 at 20, 80, 140, 110\n" in editor.toPlainText()


def test_double_clicking_a_tool_adds_one_clear_of_what_is_there(designer):
    panel, editor = designer()
    panel.toolbox.itemDoubleClicked.emit(tool(panel, "button"))
    assert '    button "Button" as button1 at 25, 25, 90, 28\n' in editor.toPlainText()  # (10, 10) is taken


def test_clicking_a_component_adds_it_at_once(designer):
    panel, editor = designer()
    panel.toolbox.itemClicked.emit(tool(panel, "serialport"))
    assert "    serialport as serialport1\n" in editor.toPlainText()
    assert panel.canvas.selection() == ["serialport1"]


def test_escape_puts_the_tool_down(designer):
    panel, _ = designer()
    panel.toolbox.itemClicked.emit(tool(panel, "button"))
    assert panel.canvas._armed == "button"
    QTest.keyClick(panel.canvas, Qt.Key.Key_Escape)
    assert panel.canvas._armed is None and panel.toolbox.currentRow() == 0


# ---------------------------------------------------------------------------
# Properties window
# ---------------------------------------------------------------------------


def test_properties_change_the_declaration(designer):
    panel, editor = designer()
    panel.canvas.select(["btnGreet"])
    panel.properties.set_value("caption", "Say hello")
    panel.properties.set_value("w", "110")
    assert '    button "Say hello" as btnGreet at 120, 45, 110, 25' in editor.toPlainText()
    assert panel.canvas.selection() == ["btnGreet"]


def test_properties_add_change_and_remove_a_property_line(designer):
    panel, editor = designer()
    panel.canvas.select(["btnGreet"])
    panel.properties.set_value("prop:enabled", "false")
    assert "    btnGreet.enabled = false\n" in editor.toPlainText()
    panel.properties.set_value("prop:enabled", "true")
    assert "    btnGreet.enabled = true\n" in editor.toPlainText()
    panel.properties.set_value("prop:color", "darkblue")
    assert '    btnGreet.color = "darkblue"\n' in editor.toPlainText()
    panel.properties.set_value("prop:enabled", "")
    panel.properties.set_value("prop:color", "")
    assert editor.toPlainText() == GREETER


def test_properties_rename_a_control_everywhere(designer):
    panel, editor = designer()
    panel.canvas.select(["nameBox"])
    panel.properties.set_value("name", "whoBox")
    text = editor.toPlainText()
    assert "nameBox" not in text
    assert "textbox as whoBox at" in text and 'whoBox.text = "placeholder"' in text and "nameLabel.text = whoBox.text" in text
    assert panel.canvas.selection() == ["whoBox"]


def test_properties_of_the_window(designer):
    panel, editor = designer()
    panel.properties.set_value("title", "Hello there")
    panel.properties.set_value("width", "420")
    assert editor.toPlainText().splitlines()[1] == 'window "Hello there", 420, 160:'


def test_a_list_and_a_component_property(designer):
    panel, editor = designer(GREETER + "    listbox as fruit at 10, 80, 100, 60\n")
    panel.canvas.select(["fruit"])
    panel.properties.set_value("prop:items", "Apple, Kiwi")
    assert '    fruit.items = ["Apple", "Kiwi"]\n' in editor.toPlainText()
    panel.canvas.select(["clock"])
    panel.properties.set_value("prop:interval", "250")
    assert "    clock.interval = 250\n" in editor.toPlainText()


@pytest.mark.parametrize(
    "key, text, message",
    [
        ("x", "left", "is not a number"),
        ("name", "nameBox", "already used"),
        ("name", "two words", "cannot be used as a name"),
        ("w", "0", "at least 1"),
    ],
)
def test_a_bad_value_is_refused_with_a_reason_and_changes_nothing(designer, key, text, message):
    panel, editor = designer()
    panel.canvas.select(["btnGreet"])
    panel.properties.set_value(key, text)
    assert editor.toPlainText() == GREETER
    assert message in panel.banner.text()
    assert panel.properties.row_text("x") == "120"


def test_component_properties_come_from_the_component(qapp):
    assert component_properties("timer")["interval"] > 0
    assert set(component_properties("tcpclient")) == {"host", "port", "timeout"}


def test_parse_value():
    assert parse_value("TRUE", "bool") is True
    assert parse_value("12", "num") == 12 and isinstance(parse_value("12", "num"), int)
    assert parse_value("1.5", "num") == 1.5
    assert parse_value(" a , b,, ", "list") == ["a", "b"]
    with pytest.raises(ValueError, match="whole number"):
        parse_value("1.5", "int")


def test_rows_for_several_selected_controls():
    heading, rows = rows_for(read_layout(GREETER), ["nameBox", "btnGreet"])
    assert (heading, rows) == ("2 controls selected", [])


# ---------------------------------------------------------------------------
# Deleting, and going to the code
# ---------------------------------------------------------------------------


def test_delete_key_removes_a_control_with_nothing_attached_without_asking(designer):
    panel, editor = designer(GREETER + '    label "x" as spare at 0, 100, 20, 20\n')
    panel.ask_delete = lambda *args: pytest.fail("there was nothing to ask about")
    panel.canvas.select(["spare"])
    QTest.keyClick(panel.canvas, Qt.Key.Key_Delete)
    assert editor.toPlainText() == GREETER
    assert panel.canvas.selection() == []


def test_deleting_a_control_with_code_asks_and_can_take_the_code_too(designer):
    panel, editor = designer()
    asked = []
    panel.ask_delete = lambda names, has_code, elsewhere: asked.append((names, has_code, elsewhere)) or True
    panel.canvas.select(["btnGreet"])
    panel.delete_selected()
    assert asked == [(["btnGreet"], True, [])]
    assert "btnGreet" not in editor.toPlainText()
    parse(tokenize(editor.toPlainText()))


def test_deleting_says_where_else_the_control_is_used(designer):
    panel, editor = designer()
    asked = []
    panel.ask_delete = lambda names, has_code, elsewhere: asked.append((has_code, elsewhere)) or False
    panel.canvas.select(["nameBox"])
    panel.delete_selected()
    assert asked == [(True, [12])]  # its own property line, and a use in btnGreet's handler
    assert editor.toPlainText() == GREETER.replace("    textbox as nameBox at 120, 10, 200, 24   # where the name goes\n", "")


def test_cancelling_a_delete_changes_nothing(designer):
    panel, editor = designer()
    panel.ask_delete = lambda *args: None
    panel.canvas.select(["btnGreet", "nameBox"])
    panel.delete_selected()
    assert editor.toPlainText() == GREETER


def test_deleting_several_at_once_is_one_undo_step(designer):
    panel, editor = designer()
    panel.ask_delete = lambda *args: True
    panel.canvas.select(["btnGreet", "nameBox", "clock"])
    panel.delete_selected()
    assert [c.name for c in panel.layout_now().controls] == ["nameLabel"]
    editor.undo()
    assert editor.toPlainText() == GREETER


def test_double_click_goes_to_the_handler_that_is_there(designer):
    panel, editor = designer()
    lines = []
    panel.code_requested.connect(lines.append)
    QTest.mouseDClick(panel.canvas, Qt.MouseButton.LeftButton, pos=centre(panel, "btnGreet"))
    assert editor.toPlainText() == GREETER
    assert lines == [12]
    assert editor.textCursor().block().text().strip() == "nameLabel.text = nameBox.text"


def test_double_click_writes_a_handler_when_there_is_none(designer):
    panel, editor = designer()
    panel.go_to_code("clock")
    assert editor.toPlainText() == GREETER + '\n    on tick clock:\n        print "clock: tick"\n'
    assert editor.textCursor().block().text() == '        print "clock: tick"'
    assert panel.layout_now().control("clock").handlers == {"tick": 14}


def test_double_click_on_a_control_with_no_events_shows_its_declaration(designer):
    panel, editor = designer()
    panel.go_to_code("nameLabel")
    assert editor.toPlainText() == GREETER
    assert editor.textCursor().blockNumber() + 1 == 4


# ---------------------------------------------------------------------------
# Writing into the editor
# ---------------------------------------------------------------------------


def test_replace_text_touches_only_what_differs_and_is_one_undo_step(qapp):
    editor = QPlainTextEdit()
    editor.setPlainText("one\ntwo 😀 three\nfour\n")  # an emoji: Qt and Python count it differently
    editor.document().clearUndoRedoStacks()
    cursor = editor.textCursor()
    cursor.setPosition(2)
    editor.setTextCursor(cursor)
    replace_text(editor, "one\ntwo 😀 3\nfour\nfive\n")
    assert editor.toPlainText() == "one\ntwo 😀 3\nfour\nfive\n"
    assert editor.textCursor().position() == 2  # the cursor was before the change, and stays
    editor.undo()
    assert editor.toPlainText() == "one\ntwo 😀 three\nfour\n"
    assert not editor.document().isUndoAvailable()


def test_snap():
    assert (snap(12), snap(13), snap(12, free=True), snap(-3)) == (10, 15, 12, -5)


def test_every_example_window_can_be_shown(designer, qapp):
    import pathlib

    examples = pathlib.Path(__file__).parent.parent / "examples"
    shown = 0
    for path in sorted(examples.glob("*.lep")):
        text = path.read_text(encoding="utf-8")
        if parse(tokenize(text)).window is None:
            continue
        panel, _ = designer(text)
        assert panel.pages.currentIndex() == 0, path.name
        panel.canvas.select([c.name for c in panel.layout_now().controls])
        panel.canvas.grab()  # paints everything, selection and tray included
        shown += 1
    assert shown >= 12


# ---------------------------------------------------------------------------
# Menu editor
# ---------------------------------------------------------------------------

from leopard_ide.app.designer.menu_editor import MenuEditorDialog  # noqa: E402
from leopard_lang.layout import MenuSpec  # noqa: E402

WITH_MENU = GREETER + '''
    menu "&File" as fileMenu:
        item "&New" as mnuNew
        separator
        item "E&xit" as mnuExit

    on click mnuExit:
        close_window()
'''


def shape(specs):
    return [(s.kind, s.title, s.name, shape(s.children)) for s in specs]


def test_menu_editor_shows_the_menus_and_gives_them_back_unchanged(qapp):
    specs = read_layout(WITH_MENU).menu_specs()
    dialog = MenuEditorDialog(specs, read_layout(WITH_MENU).names())
    assert shape(dialog.specs()) == shape(specs)
    assert [s.original_name for s in dialog.specs()[0].children] == ["mnuNew", None, "mnuExit"]
    assert read_layout(WITH_MENU).set_menus(dialog.specs()) == []


def test_menu_editor_adds_entries_where_the_selection_says(qapp):
    layout = read_layout(WITH_MENU)
    dialog = MenuEditorDialog(layout.menu_specs(), layout.names())
    file_item = dialog.tree.topLevelItem(0)
    dialog.tree.setCurrentItem(file_item.child(0))  # "New": the new entry goes after it
    dialog.add("checkitem")
    dialog.tree.setCurrentItem(file_item)  # a menu: the new entry goes inside, at the end
    submenu = dialog.add("submenu")
    dialog.add("item")  # the submenu is selected now, so this goes inside it
    dialog.add("menu")
    dialog.add("separator")
    specs = dialog.specs()
    assert [c.kind for c in specs[0].children] == ["item", "checkitem", "separator", "item", "submenu"]
    assert [c.kind for c in specs[0].children[4].children] == ["item"]
    assert (specs[1].kind, [c.kind for c in specs[1].children]) == ("menu", ["separator"])
    names = [s.name for s in dialog.specs()[0].children if s.name] + [specs[0].children[4].children[0].name, specs[1].name]
    assert len(set(names)) == len(names) and submenu.text(1) == "submenu1"
    parse(tokenize(apply_edits_text(WITH_MENU, layout.set_menus(specs))))


def apply_edits_text(source, edits):
    from leopard_lang.layout import apply_edits

    return apply_edits(source, edits)


def test_menu_editor_new_names_avoid_the_programs(qapp):
    dialog = MenuEditorDialog([], {"menu1", "mnuItem1"})
    dialog.add("menu")
    dialog.add("item")
    assert shape(dialog.specs()) == [("menu", "&Menu", "menu2", [("item", "Item", "mnuItem2", [])])]


def test_menu_editor_needs_a_menu_before_an_item(qapp):
    dialog = MenuEditorDialog([], set())
    assert dialog.add("item") is None
    assert "Add a menu first" in dialog.message.text()


def test_menu_editor_moves_and_deletes(qapp):
    layout = read_layout(WITH_MENU)
    dialog = MenuEditorDialog(layout.menu_specs(), layout.names())
    file_item = dialog.tree.topLevelItem(0)
    dialog.tree.setCurrentItem(file_item.child(2))  # Exit
    dialog.move(-1)
    dialog.move(-1)
    dialog.move(-1)  # already first: stays
    assert [c.name for c in dialog.specs()[0].children] == ["mnuExit", "mnuNew", ""]
    dialog.tree.setCurrentItem(file_item.child(2))  # the separator
    dialog.delete_current()
    assert [c.kind for c in dialog.specs()[0].children] == ["item", "item"]


def test_edited_menus_are_written_into_the_program(designer):
    panel, editor = designer(WITH_MENU)

    def edit(specs, taken):
        assert "btnGreet" in taken
        specs[0].children[0].title = "&New greeting"
        specs[0].children[0].name = "mnuFresh"
        specs.append(MenuSpec("menu", "&Help", "helpMenu", [MenuSpec("item", "&About", "mnuAbout")]))
        return specs

    panel.ask_menus = edit
    panel.menus_button.click()
    text = editor.toPlainText()
    assert '        item "&New greeting" as mnuFresh\n' in text
    assert '    menu "&Help" as helpMenu:\n        item "&About" as mnuAbout\n' in text
    assert [m.name for m in panel.layout_now().menus] == ["fileMenu", "helpMenu"]
    assert panel.canvas._preview.menu_height > 0
    editor.undo()
    assert editor.toPlainText() == WITH_MENU


def test_cancelling_the_menu_editor_changes_nothing(designer):
    panel, editor = designer(WITH_MENU)
    panel.ask_menus = lambda specs, taken: None
    panel.edit_menus()
    assert editor.toPlainText() == WITH_MENU


def test_removing_a_menu_entry_with_a_handler_asks_about_the_handler(designer):
    panel, editor = designer(WITH_MENU)
    asked = []
    panel.ask_delete = lambda names, has_code, elsewhere: asked.append(names) or True

    def drop_exit(specs, taken):
        del specs[0].children[2]
        return specs

    panel.ask_menus = drop_exit
    panel.edit_menus()
    assert asked == [["mnuExit"]]
    assert "mnuExit" not in editor.toPlainText() and "close_window" not in editor.toPlainText()


def test_a_menu_the_program_cannot_have_is_refused_with_a_reason(designer):
    panel, editor = designer(WITH_MENU)
    panel.ask_menus = lambda specs, taken: specs + [MenuSpec("menu", "Empty", "emptyMenu")]
    panel.edit_menus()
    assert editor.toPlainText() == WITH_MENU
    assert "needs at least one entry" in panel.banner.text()


def test_the_window_grows_by_its_menu_bar_and_controls_sit_under_it(designer):
    plain, _ = designer(GREETER)
    with_menu, _ = designer(WITH_MENU)
    assert with_menu.canvas._origin().y() == plain.canvas._origin().y() + with_menu.canvas._preview.menu_height
    assert with_menu.canvas._frame_rect().height() == plain.canvas._frame_rect().height() + with_menu.canvas._preview.menu_height


# ---------------------------------------------------------------------------
# Copy, cut and paste
# ---------------------------------------------------------------------------


@pytest.fixture
def clipboard(qapp):
    board = QApplication.clipboard()
    board.clear()
    yield board
    board.clear()


def ctrl(canvas, key) -> None:
    QTest.keyClick(canvas, key, Qt.KeyboardModifier.ControlModifier)


def test_copy_and_paste_keys_add_a_renamed_copy_and_select_it(designer, clipboard):
    panel, editor = designer()
    panel.canvas.select(["btnGreet"])
    ctrl(panel.canvas, Qt.Key.Key_C)
    assert editor.toPlainText() == GREETER  # copying changes nothing
    ctrl(panel.canvas, Qt.Key.Key_V)
    assert editor.toPlainText() == GREETER.replace(
        "    timer as clock\n", '    timer as clock\n    button "Greet" as button1 at 130, 55, 80, 25\n'
    )
    assert panel.canvas.selection() == ["button1"]
    assert panel.canvas._preview.has("button1")
    ctrl(panel.canvas, Qt.Key.Key_V)
    assert panel.layout_now().control("button2").shown == (140, 65, 80, 25)
    editor.undo()
    editor.undo()
    assert editor.toPlainText() == GREETER  # each paste is one undo step


def test_copy_puts_the_declarations_on_the_clipboard_as_text_too(designer, clipboard):
    panel, _ = designer()
    panel.canvas.select(["clock", "nameBox"])
    assert panel.copy_selected()
    assert clipboard.text() == "textbox as nameBox at 120, 10, 200, 24   # where the name goes\ntimer as clock"


def test_a_copy_takes_its_plain_properties_but_not_its_handlers(designer, clipboard):
    panel, editor = designer()
    panel.canvas.select(["nameBox", "btnGreet"])
    panel.copy_selected()
    assert panel.paste() == ["textbox1", "button1"]
    text = editor.toPlainText()
    assert '    textbox1.text = "placeholder"\n' in text
    assert text.count("on click") == 1
    parse(tokenize(text))


def test_cut_removes_the_controls_and_paste_puts_them_back_where_they_were(designer, clipboard):
    panel, editor = designer(GREETER + '    label "x" as spare at 0, 100, 20, 20\n')
    panel.canvas.select(["spare"])
    ctrl(panel.canvas, Qt.Key.Key_X)
    assert editor.toPlainText() == GREETER
    ctrl(panel.canvas, Qt.Key.Key_V)
    assert panel.layout_now().control("label1").shown == (0, 100, 20, 20)
    assert panel.layout_now().control("label1").caption == "x"


def test_cut_asks_about_code_as_delete_does_and_can_be_cancelled(designer, clipboard):
    panel, editor = designer()
    panel.ask_delete = lambda *args: None
    panel.canvas.select(["btnGreet"])
    panel.cut_selected()
    assert editor.toPlainText() == GREETER


def test_paste_into_another_program(designer, clipboard):
    panel, _ = designer()
    panel.canvas.select(["nameLabel", "btnGreet"])
    panel.copy_selected()
    other, other_editor = designer(NEW_WINDOW)
    assert other.paste() == ["label2", "button1"]  # NEW_WINDOW already has a label1
    assert other_editor.toPlainText() == NEW_WINDOW + (
        '    label "Your name:" as label2 at 20, 20, 100, 24\n'
        '    button "Greet" as button1 at 130, 55, 80, 25\n'
    )


def test_paste_with_nothing_copied_says_so_and_changes_nothing(designer, clipboard):
    panel, editor = designer()
    clipboard.setText("button \"Go\" as b at 1, 1, 10, 10")  # plain text is not copied controls
    assert not panel.can_paste()
    ctrl(panel.canvas, Qt.Key.Key_V)
    assert editor.toPlainText() == GREETER
    assert "no copied controls" in panel.banner.text()


def test_paste_refuses_rubbish_on_the_clipboard(designer, clipboard):
    from PyQt6.QtCore import QMimeData

    from leopard_ide.app.designer.panel import CLIPBOARD_FORMAT

    panel, editor = designer()
    for payload in (b"not json", b'[{"kind": "window"}]'):
        data = QMimeData()
        data.setData(CLIPBOARD_FORMAT, payload)
        clipboard.setMimeData(data)
        assert panel.paste() == []
        assert editor.toPlainText() == GREETER
        assert "not Leopard controls" in panel.banner.text()


def test_a_control_placed_by_the_running_program_is_not_copied_or_cut(designer, clipboard):
    text = GREETER + "    label \"?\" as where at mouse_x(), 0, 50, 20\n"
    panel, editor = designer(text)
    panel.canvas.select(["where"])
    assert not panel.copy_selected()
    assert "was not copied" in panel.banner.text()
    panel.cut_selected()
    assert editor.toPlainText() == text
    assert not panel.can_paste()


def test_in_the_ide_the_edit_keys_and_menu_mean_controls_while_the_design_has_the_keyboard(
    qapp, clipboard, tmp_path, monkeypatch
):
    """The IDE's Edit menu has Ctrl+C/X/V for the code editor. With the design in use
    they must copy controls — not paste the clipboard's text into the code."""
    monkeypatch.setenv("HOME", str(tmp_path))  # the IDE keeps its settings under the home folder
    from leopard_ide.app.main_window import MainWindow

    program = tmp_path / "greeter.lep"
    program.write_text(GREETER, encoding="utf-8")
    window = MainWindow()
    try:
        window.resize(1100, 650)
        window.show()
        window._open_file(program)
        window.toggle_designer_action.setChecked(True)
        qapp.processEvents()
        panel, editor = window.designer, window._current_editor()
        assert editor.toPlainText() == GREETER

        panel.canvas.select(["btnGreet"])
        panel.canvas.setFocus()
        ctrl(panel.canvas, Qt.Key.Key_C)
        ctrl(panel.canvas, Qt.Key.Key_V)
        one = GREETER.replace(
            "    timer as clock\n", '    timer as clock\n    button "Greet" as button1 at 130, 55, 80, 25\n'
        )
        assert editor.toPlainText() == one

        window._copy()  # Edit > Copy and Edit > Paste, with the design still in use
        window._paste()
        assert [c.name for c in panel.layout_now().controls][-1] == "button2"

        editor.setFocus()  # back in the code, Paste is the editor's own again
        before = editor.toPlainText()
        window._paste()
        assert editor.toPlainText() != before
        assert editor.toPlainText().count('button "Greet" as button1 at 130, 55, 80, 25') == 2  # as text
        assert program.read_text(encoding="utf-8") == GREETER  # nothing was saved
    finally:
        window.hide()
        window.deleteLater()


# ---------------------------------------------------------------------------
# Aligning
# ---------------------------------------------------------------------------


def align_actions(panel) -> dict:
    panel.align_menu.aboutToShow.emit()
    return {action.text(): action for action in panel.align_menu.actions() if not action.isSeparator()}


def test_the_align_menu_lines_controls_up_as_one_undo_step_and_keeps_them_selected(designer):
    panel, editor = designer()
    panel.canvas.select(["nameLabel", "nameBox", "btnGreet"])
    align_actions(panel)["Line up left edges"].trigger()
    assert editor.toPlainText() == GREETER.replace("at 120, 10, 200, 24", "at 10, 10, 200, 24").replace(
        "at 120, 45, 80, 25", "at 10, 45, 80, 25"
    )
    assert panel.canvas.selection() == ["nameLabel", "nameBox", "btnGreet"]
    assert panel.canvas._preview.pixmap("btnGreet") is not None
    editor.undo()
    assert editor.toPlainText() == GREETER


def test_the_align_menu_offers_only_what_the_selection_allows(designer):
    panel, _ = designer()
    assert not panel.align_button.isEnabled()  # nothing selected
    panel.canvas.select(["clock"])
    assert not panel.align_button.isEnabled()  # a timer has no place to align

    panel.canvas.select(["btnGreet"])
    assert panel.align_button.isEnabled()
    one = {text for text, action in align_actions(panel).items() if action.isEnabled()}
    assert one == {"Centre in the window, across", "Centre in the window, down"}

    panel.canvas.select(["btnGreet", "nameBox"])
    two = align_actions(panel)
    assert two["Make the same width"].isEnabled() and not two["Space evenly across"].isEnabled()

    panel.canvas.select(["btnGreet", "nameBox", "nameLabel"])
    assert all(action.isEnabled() for action in align_actions(panel).values())


def test_every_alignment_is_on_the_menu(designer):
    from leopard_ide.app.designer.panel import ALIGN_MENU
    from leopard_lang.layout import ALIGNMENTS

    assert [entry[0] for entry in ALIGN_MENU if entry] == list(ALIGNMENTS)


def test_centre_one_control_in_the_window(designer):
    panel, editor = designer()
    panel.canvas.select(["btnGreet"])
    assert panel.align_selected("window_across")
    assert panel.layout_now().control("btnGreet").shown == (140, 45, 80, 25)  # (360 - 80) / 2


def test_aligning_what_is_already_aligned_changes_nothing(designer):
    panel, editor = designer()
    panel.canvas.select(["nameBox", "btnGreet"])
    assert panel.align_selected("left")
    assert editor.toPlainText() == GREETER
    assert not editor.document().isUndoAvailable()


# ---------------------------------------------------------------------------
# Tab order
# ---------------------------------------------------------------------------

TABBED = '''window "Form", 400, 300:
    label "Name:" as nameLabel at 10, 30, 60, 24
    textbox as nameBox at 80, 30, 120, 24
    button "OK" as okButton at 300, 200, 80, 25
    checkbox "Member" as member at 220, 32, 100, 24
    listbox as choices at 10, 100, 120, 80
'''


def tab_dialog(qapp):
    from leopard_ide.app.designer.tab_order import TabOrderDialog

    layout = read_layout(TABBED)
    entries = [(name, f"{name} ({layout.control(name).kind})") for name in layout.tab_order()]
    return TabOrderDialog(entries, layout.reading_order())


def test_tab_order_dialog_lists_the_stops_numbered_and_gives_them_back_unchanged(qapp):
    dialog = tab_dialog(qapp)
    assert [dialog.list.item(row).text() for row in range(4)] == [
        "1.  nameBox (textbox)", "2.  okButton (button)", "3.  member (checkbox)", "4.  choices (listbox)",
    ]
    assert dialog.names() == ["nameBox", "okButton", "member", "choices"]
    assert not dialog.up_button.isEnabled() and dialog.down_button.isEnabled()  # the first is selected


def test_tab_order_dialog_moves_a_control_and_renumbers(qapp):
    dialog = tab_dialog(qapp)
    dialog.list.setCurrentRow(1)
    dialog.down_button.click()
    dialog.down_button.click()
    assert dialog.names() == ["nameBox", "member", "choices", "okButton"]
    assert dialog.list.currentRow() == 3 and not dialog.down_button.isEnabled()
    assert dialog.list.item(3).text() == "4.  okButton (button)"
    dialog.up_button.click()
    assert dialog.names() == ["nameBox", "member", "okButton", "choices"]


def test_tab_order_dialog_offers_reading_order_until_it_is_in_it(qapp):
    dialog = tab_dialog(qapp)
    dialog.list.setCurrentRow(3)
    assert dialog.reading_button.isEnabled()
    dialog.reading_button.click()
    assert dialog.names() == ["nameBox", "member", "choices", "okButton"]
    assert dialog.list.currentItem().text() == "3.  choices (listbox)"  # the same control stays selected
    assert not dialog.reading_button.isEnabled()


def test_a_new_tab_order_is_written_into_the_program_as_one_undo_step(designer):
    panel, editor = designer(TABBED)
    asked = []
    panel.ask_tab_order = lambda entries, reading: asked.append((entries, reading)) or reading
    panel.tab_order_button.click()
    assert [entry[0] for entry in asked[0][0]] == ["nameBox", "okButton", "member", "choices"]
    assert asked[0][0][1][1] == 'okButton   (button "OK")'
    assert panel.layout_now().tab_order() == ["nameBox", "member", "choices", "okButton"]
    assert sorted(editor.toPlainText().splitlines()) == sorted(TABBED.splitlines())  # lines moved, none changed
    assert panel.canvas._preview.has("okButton")
    editor.undo()
    assert editor.toPlainText() == TABBED


def test_cancelling_the_tab_order_editor_changes_nothing(designer):
    panel, editor = designer(TABBED)
    panel.ask_tab_order = lambda entries, reading: None
    panel.edit_tab_order()
    assert editor.toPlainText() == TABBED


def test_a_tab_order_the_program_cannot_have_is_refused_with_a_reason(designer):
    text = TABBED + '    nameBox.text = "?"\n    button "Last" as lastButton at 10, 200, 80, 25\n'
    panel, editor = designer(text)
    assert not panel.set_tab_order(["okButton", "member", "choices", "lastButton", "nameBox"])
    assert editor.toPlainText() == text
    assert "line 7 uses it" in panel.banner.text()


def test_the_tab_order_button_needs_two_stops(designer):
    panel, _ = designer(NEW_WINDOW)  # one label: nothing for Tab to stop at
    assert not panel.tab_order_button.isEnabled()
    panel, _ = designer()  # the Greeter: a textbox and a button
    assert panel.tab_order_button.isEnabled()


# ---------------------------------------------------------------------------
# The console keeps out of the designer's way
# ---------------------------------------------------------------------------


@pytest.fixture
def ide(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))  # the IDE keeps its settings under the home folder
    from leopard_ide.app.main_window import MainWindow

    window = MainWindow()
    window.resize(1100, 650)
    window.show()
    qapp.processEvents()
    yield window
    window.hide()
    window.deleteLater()


def console_is_below(window) -> bool:
    """Whether the console sits under the editor (rather than beside it)."""
    return window.terminal.parentWidget().orientation() == Qt.Orientation.Vertical


def test_showing_the_designer_moves_a_console_on_the_right_to_the_bottom_and_back(ide, qapp):
    ide.console_right_action.trigger()
    assert not console_is_below(ide)

    ide.toggle_designer_action.setChecked(True)
    qapp.processEvents()
    assert console_is_below(ide) and ide.terminal.isVisible() and ide.designer.isVisible()
    assert ide.console_below_action.isChecked() and not ide.console_right_action.isEnabled()

    ide.toggle_designer_action.setChecked(False)
    qapp.processEvents()
    assert not console_is_below(ide)  # back where the user had put it
    assert ide.console_right_action.isChecked() and ide.console_right_action.isEnabled()
    assert ide.terminal.isVisible() and not ide.designer.isVisible()


def test_a_console_shown_while_the_designer_is_shown_appears_at_the_bottom(ide, qapp):
    ide.console_right_action.trigger()
    ide.toggle_terminal_action.setChecked(False)
    ide.toggle_designer_action.setChecked(True)
    qapp.processEvents()
    assert not ide.terminal.isVisible()

    ide.toggle_terminal_action.setChecked(True)
    qapp.processEvents()
    assert ide.terminal.isVisible() and console_is_below(ide)


def test_the_console_cannot_be_put_on_the_right_while_the_designer_is_shown(ide, qapp):
    ide.toggle_designer_action.setChecked(True)
    qapp.processEvents()
    ide.console_right_action.trigger()  # disabled: does nothing
    assert console_is_below(ide) and ide.console_below_action.isChecked()
    ide._set_console_position("right")  # even asked for directly, it waits for the designer to go
    assert console_is_below(ide)
    ide.toggle_designer_action.setChecked(False)
    qapp.processEvents()
    assert not console_is_below(ide)


def test_a_console_already_below_stays_put_when_the_designer_comes_and_goes(ide, qapp):
    splitter = ide.content_splitter
    ide.toggle_designer_action.setChecked(True)
    ide.toggle_designer_action.setChecked(False)
    qapp.processEvents()
    assert ide.content_splitter is splitter and console_is_below(ide)  # nothing was rebuilt


# ---------------------------------------------------------------------------
# Front and back
# ---------------------------------------------------------------------------

STACKED = '''window "Form", 400, 300:
    button "OK" as okButton at 30, 40, 80, 25
    label "Far" as farLabel at 300, 200, 50, 20
    timer as clock
    groupbox "Who" as whoBox at 5, 5, 200, 100
'''


def stack_actions(panel) -> dict:
    panel.stack_menu.aboutToShow.emit()
    return {action.text(): action for action in panel.stack_menu.actions()}


def test_send_to_back_from_the_menu_is_one_undo_step_and_uncovers_what_was_hidden(designer):
    panel, editor = designer(STACKED)
    spot = centre(panel, "okButton")
    assert panel.canvas.control_at(spot) == "whoBox"  # the groupbox is over the button
    panel.canvas.select(["whoBox"])
    stack_actions(panel)["Send to back"].trigger()
    assert [c.name for c in panel.layout_now().controls] == ["whoBox", "okButton", "farLabel", "clock"]
    assert panel.canvas.control_at(spot) == "okButton"
    assert panel.canvas.selection() == ["whoBox"]
    editor.undo()
    assert editor.toPlainText() == STACKED


def test_the_front_back_menu_offers_only_what_the_selection_allows(designer):
    panel, _ = designer(STACKED)
    assert not panel.stack_button.isEnabled()  # nothing selected
    panel.canvas.select(["clock"])
    assert not panel.stack_button.isEnabled()  # a timer is not on the window

    panel.canvas.select(["okButton"])
    assert panel.stack_button.isEnabled()
    assert all(action.isEnabled() for action in stack_actions(panel).values())

    panel.canvas.select(["okButton", "farLabel"])
    enabled = {text for text, action in stack_actions(panel).items() if action.isEnabled()}
    assert enabled == {"Bring to front", "Send to back"}


def test_every_stacking_is_on_the_menu():
    from leopard_ide.app.designer.panel import STACK_MENU
    from leopard_lang.layout import STACKINGS

    assert [entry[0] for entry in STACK_MENU] == list(STACKINGS)


def test_a_step_with_nothing_to_step_past_says_so_and_changes_nothing(designer):
    panel, editor = designer(STACKED)
    panel.canvas.select(["farLabel"])
    assert not panel.restack_selected("forward")
    assert editor.toPlainText() == STACKED
    assert "nothing that overlaps 'farLabel' is in front of it" in panel.banner.text()
