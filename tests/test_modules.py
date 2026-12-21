"""`use "file.lep"` — bringing in another file's functions and values (GRAMMAR.md §18)."""

import os
import pathlib

import pytest

from leopard_lang.cli import main
from leopard_lang.errors import LeopardError, LeopardRuntimeError, LeopardSyntaxError
from leopard_lang.interpreter import Interpreter
from leopard_lang.lexer import tokenize
from leopard_lang.modules import ModuleLoader, collect_modules
from leopard_lang.parser import parse


def run(source: str, files: dict[str, str] | None = None) -> Interpreter:
    interp = Interpreter(module_loader=ModuleLoader.embedded(files or {}))
    interp.run(parse(tokenize(source)))
    return interp


def value_of(source: str, name: str, files: dict[str, str] | None = None):
    return run(source, files).globals.values[name]


def error_of(source: str, files: dict[str, str] | None = None) -> LeopardError:
    with pytest.raises(LeopardError) as info:
        run(source, files)
    return info.value


SHAPES = (
    "sides = 4\n"
    "\n"
    "function area(w, h):\n"
    "    return w * h\n"
    "\n"
    "function square(w):\n"
    "    return area(w, w)\n"
    "\n"
    "function describe():\n"
    '    return "a shape with " & str(sides) & " sides"\n'
)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def test_use_line_takes_its_name_from_the_file():
    program = parse(tokenize('use "shapes.lep"\nx = 1\n'))
    (use,) = program.uses
    assert (use.path, use.name, use.line) == ("shapes.lep", "shapes", 1)


def test_use_line_name_ignores_folders_and_a_missing_extension():
    program = parse(tokenize('use "lib/shapes"\n'))
    assert program.uses[0].name == "shapes"


def test_use_as_gives_another_name():
    program = parse(tokenize('use "my shapes.lep" as shapes\n'))
    assert program.uses[0].name == "shapes"


def test_use_lines_may_come_before_a_window():
    program = parse(tokenize('# helpers\nuse "shapes.lep"\n\nwindow "W", 100, 100:\n    x = 1\n'))
    assert program.window is not None
    assert [u.name for u in program.uses] == ["shapes"]


@pytest.mark.parametrize(
    "source, message",
    [
        ('x = 1\nuse "shapes.lep"\n', "must come first"),
        ('window "W", 100, 100:\n    use "shapes.lep"\n', "must come first"),
        ("use shapes\n", "quoted file name"),
        ('use ""\n', "needs a file name"),
        ('use "my shapes.lep"\n', "give this file one with 'as'"),
        ('use "print.lep"\n', "give this file one with 'as'"),
        ('use "a/shapes.lep"\nuse "b/shapes.lep"\n', "both give the name 'shapes'"),
        ('use "shapes.lep" as print\n', "expected a name after 'as'"),
    ],
)
def test_use_line_syntax_errors(source, message):
    with pytest.raises(LeopardSyntaxError) as info:
        parse(tokenize(source))
    assert message in info.value.message


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


def test_calling_a_modules_function():
    assert value_of('use "shapes.lep"\nx = shapes.area(3, 4)\n', "x", {"shapes.lep": SHAPES}) == 12


def test_reading_a_modules_variable():
    assert value_of('use "shapes.lep"\nx = shapes.sides\n', "x", {"shapes.lep": SHAPES}) == 4


def test_a_modules_function_calls_its_own_functions_and_reads_its_own_variables():
    files = {"shapes.lep": SHAPES}
    assert value_of('use "shapes.lep"\nx = shapes.square(5)\n', "x", files) == 25
    assert value_of('use "shapes.lep"\nx = shapes.describe()\n', "x", files) == "a shape with 4 sides"


def test_a_module_does_not_see_the_main_programs_names():
    files = {"m.lep": "function peek():\n    return secret\n"}
    exc = error_of('use "m.lep"\nsecret = 1\nx = m.peek()\n', files)
    assert "'secret' is not defined" in exc.message
    assert (exc.file, exc.line) == ("m.lep", 2)


def test_same_named_functions_in_two_files_do_not_collide():
    files = {"m.lep": "function name():\n    return helper()\n\nfunction helper():\n    return \"module\"\n"}
    source = 'use "m.lep"\nfunction helper():\n    return "main"\n\na = m.name()\nb = helper()\n'
    interp = run(source, files)
    assert (interp.globals.values["a"], interp.globals.values["b"]) == ("module", "main")


def test_a_module_function_named_add_is_not_taken_for_list_add():
    files = {"m.lep": "function add(a, b):\n    return a + b\n"}
    assert value_of('use "m.lep"\nx = m.add(2, 3)\n', "x", files) == 5


def test_a_module_has_the_builtin_constants():
    files = {"m.lep": "function half_turn():\n    return pi\n"}
    assert value_of('use "m.lep"\nx = m.half_turn()\n', "x", files) == pytest.approx(3.14159265)


def test_a_modules_top_level_statements_run_once(capsys):
    files = {
        "startup.lep": 'print "loading startup"\n',
        "a.lep": 'use "startup.lep"\nfunction f():\n    return 1\n',
    }
    run('use "startup.lep"\nuse "a.lep"\nprint "main"\n', files)
    assert capsys.readouterr().out == "loading startup\nmain\n"


def test_a_module_can_use_another_relative_to_its_own_folder():
    files = {
        "lib/geometry.lep": 'use "angles.lep"\nfunction half_circle():\n    return angles.quarter() * 2\n',
        "lib/angles.lep": "function quarter():\n    return 90\n",
    }
    assert value_of('use "lib/geometry.lep"\nx = geometry.half_circle()\n', "x", files) == 180


def test_a_module_keeps_its_own_state_between_calls():
    files = {"counter.lep": "counts = [0]\n\nfunction bump():\n    counts[1] = counts[1] + 1\n    return counts[1]\n"}
    source = 'use "counter.lep"\na = counter.bump()\nb = counter.bump()\n'
    assert value_of(source, "b", files) == 2


def test_use_inside_a_window_program():
    QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
    from leopard_lang.gui.app_host import run_window

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    source = (
        'use "shapes.lep"\n'
        'window "W", 200, 100:\n'
        '    label "" as outLabel at 0, 0, 100, 20\n'
        '    button "Go" as goButton at 0, 30, 100, 20\n'
        "    on click goButton:\n"
        "        outLabel.text = str(shapes.area(6, 7))\n"
    )
    window = run_window(
        parse(tokenize(source)), existing_app=app, module_loader=ModuleLoader.embedded({"shapes.lep": SHAPES})
    )
    try:
        window.findChild(QtWidgets.QPushButton).click()
        assert window.findChild(QtWidgets.QLabel).text() == "42"
    finally:
        window.close()


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


def test_main_program_errors_keep_their_plain_form():
    exc = error_of("x = nope\n")
    assert exc.file is None
    assert str(exc) == "Line 1: 'nope' is not defined"


def test_an_error_inside_a_module_names_the_file():
    files = {"m.lep": "function bad():\n    return 1 / 0\n"}
    exc = error_of('use "m.lep"\nx = m.bad()\n', files)
    assert str(exc) == "In m.lep, line 2: division by zero"


def test_an_error_two_modules_deep_names_the_innermost_file():
    files = {
        "a.lep": 'use "b.lep"\nfunction f():\n    return b.g()\n',
        "b.lep": "function g():\n\n    return nope\n",
    }
    exc = error_of('use "a.lep"\nx = a.f()\n', files)
    assert (exc.file, exc.line) == ("b.lep", 3)


def test_an_error_in_a_modules_top_level_code_names_the_file():
    exc = error_of('use "m.lep"\n', {"m.lep": "x = 1\ny = x & 2\n"})
    assert (exc.file, exc.line) == ("m.lep", 2)


def test_a_syntax_error_in_a_module_names_the_file():
    exc = error_of('use "m.lep"\n', {"m.lep": "x = = 1\n"})
    assert isinstance(exc, LeopardSyntaxError)
    assert (exc.file, exc.line) == ("m.lep", 1)


def test_a_missing_file_is_reported_on_the_use_line():
    exc = error_of('\nuse "gone.lep"\n')
    assert (exc.file, exc.line) == (None, 2)
    assert "cannot find the file 'gone.lep'" in exc.message


def test_a_missing_file_used_by_a_module_is_reported_in_that_module():
    exc = error_of('use "a.lep"\n', {"a.lep": 'use "gone.lep"\n'})
    assert (exc.file, exc.line) == ("a.lep", 1)


def test_a_module_cannot_have_a_window():
    exc = error_of('use "w.lep"\n', {"w.lep": 'window "W", 10, 10:\n    x = 1\n'})
    assert exc.file == "w.lep"
    assert "cannot have a window" in exc.message


def test_two_files_that_use_each_other():
    files = {"a.lep": 'use "b.lep"\n', "b.lep": 'use "a.lep"\n'}
    exc = error_of('use "a.lep"\n', files)
    assert "a.lep -> b.lep -> a.lep" in exc.message
    assert exc.file == "b.lep"


def test_a_file_that_uses_itself():
    exc = error_of('use "a.lep"\n', {"a.lep": 'use "a.lep"\n'})
    assert "a.lep -> a.lep" in exc.message


@pytest.mark.parametrize(
    "statement, message",
    [
        ("x = shapes.volume(1)", "'shapes.lep' has no function named 'volume'"),
        ("x = shapes.sides()", "'sides' in 'shapes.lep' is a variable, not a function"),
        ("x = shapes.area", "'area' in 'shapes.lep' is a function"),
        ("x = shapes.colour", "'shapes.lep' has nothing named 'colour'"),
        ("x = shapes.area(1)", "'area' expects 2 arguments, got 1"),
        ("shapes.sides = 3", "cannot change 'sides' in 'shapes.lep' from another file"),
        ('x = "" & shapes', "cannot '&' a module"),
    ],
)
def test_misusing_a_module_is_an_error_on_the_callers_line(statement, message):
    exc = error_of(f'use "shapes.lep"\n{statement}\n', {"shapes.lep": SHAPES})
    assert message in exc.message
    assert (exc.file, exc.line) == (None, 2)


def test_use_without_a_place_to_look_says_to_save_first():
    interp = Interpreter()
    with pytest.raises(LeopardRuntimeError) as info:
        interp.run(parse(tokenize('use "shapes.lep"\n')))
    assert "saved to a file first" in info.value.message


# ---------------------------------------------------------------------------
# Collecting (leopard check, leopard build) and the command line
# ---------------------------------------------------------------------------


def test_collect_modules_finds_every_file_once():
    files = {
        "a.lep": 'use "lib/c.lep"\n',
        "b.lep": 'use "lib/c.lep"\n',
        "lib/c.lep": "x = 1\n",
        "unused.lep": "x = 1\n",
    }
    program = parse(tokenize('use "a.lep"\nuse "b.lep"\n'))
    found = collect_modules(program, ModuleLoader.embedded(files))
    assert found == {key: files[key] for key in ("a.lep", "b.lep", "lib/c.lep")}


def test_collect_modules_reports_a_circle_without_running_anything():
    files = {"a.lep": 'use "b.lep"\nprint "ran"\n', "b.lep": 'use "a.lep"\n'}
    with pytest.raises(LeopardError) as info:
        collect_modules(parse(tokenize('use "a.lep"\n')), ModuleLoader.embedded(files))
    assert "a.lep -> b.lep -> a.lep" in info.value.message


@pytest.fixture
def _restore_cwd():
    original = os.getcwd()
    yield
    os.chdir(original)


def test_leopard_run_finds_modules_beside_the_script(programs_dir: pathlib.Path, capsys, _restore_cwd, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # not the script's folder: the path must not depend on it
    exit_code = main(["run", str(programs_dir / "modules" / "main.lep")])
    assert exit_code == 0
    assert capsys.readouterr().out == "12\n180\n"


def test_leopard_run_reports_a_module_error_with_its_file(tmp_path, capsys, _restore_cwd):
    (tmp_path / "m.lep").write_text("function bad():\n    return 1 / 0\n", encoding="utf-8")
    (tmp_path / "main.lep").write_text('use "m.lep"\nprint m.bad()\n', encoding="utf-8")
    assert main(["run", str(tmp_path / "main.lep")]) == 1
    assert capsys.readouterr().err == "In m.lep, line 2: division by zero\n"


def test_leopard_check_checks_used_files_too(tmp_path, capsys):
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "m.lep").write_text("x = = 1\n", encoding="utf-8")
    script = tmp_path / "main.lep"
    script.write_text('use "lib/m.lep"\n', encoding="utf-8")
    assert main(["check", str(script)]) == 1
    assert capsys.readouterr().err.startswith(f"{tmp_path / 'lib' / 'm.lep'}:1: ")


def test_leopard_check_passes_a_program_with_good_modules(programs_dir: pathlib.Path, capsys):
    assert main(["check", str(programs_dir / "modules" / "main.lep")]) == 0
