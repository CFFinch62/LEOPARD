import subprocess
import sys

import pytest

pytest.importorskip("PyInstaller")

from leopard_lang.build import compile_file, compile_program  # noqa: E402
from leopard_lang.errors import LeopardError, LeopardSyntaxError  # noqa: E402


# ---------------------------------------------------------------------------
# Fast tests: mock PyInstaller.__main__.run to inspect what compile_program()
# would hand it, without paying for a real multi-second build each time.
# ---------------------------------------------------------------------------


def _capture_launcher(monkeypatch):
    """Patch PyInstaller.__main__.run to record its args and the generated
    launcher's contents (read while the temp dir is still alive), instead of
    actually invoking PyInstaller."""
    calls = []

    def fake_run(args):
        launcher_path = args[-1]
        with open(launcher_path, encoding="utf-8") as f:
            launcher_source = f.read()
        calls.append({"args": args, "launcher_source": launcher_source})

    import PyInstaller.__main__

    monkeypatch.setattr(PyInstaller.__main__, "run", fake_run)
    return calls


def test_bare_script_compiles_without_pyqt6_and_uses_console(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    compile_program("x = 1\n", "myprog", tmp_path)

    (call,) = calls
    assert "--console" in call["args"]
    assert "--windowed" not in call["args"]
    assert "--hidden-import" not in call["args"]  # no GUI hidden-imports for a bare script
    assert "leopard_lang.gui" not in call["launcher_source"]
    assert "SOURCE = 'x = 1\\n'" in call["launcher_source"]


def test_window_program_compiles_windowed_with_gui_hidden_imports(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    compile_program('window "W", 100, 100:\n    x = 1\n', "myprog", tmp_path)

    (call,) = calls
    assert "--windowed" in call["args"]
    assert "--console" not in call["args"]
    assert "PyQt6" in call["args"]
    assert "leopard_lang.gui.app_host" in call["args"]
    assert "from leopard_lang.gui.app_host import run_window" in call["launcher_source"]


def test_window_launcher_points_gstreamer_at_system_plugins(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    compile_program('window "W", 100, 100:\n    x = 1\n', "myprog", tmp_path)

    (call,) = calls
    namespace = {}
    exec(compile(call["launcher_source"], "launcher", "exec"), namespace)  # valid Python, no brace slips
    assert "    use_system_gstreamer_plugins()\n" in call["launcher_source"]

    # A stand-in environ: a wrong GST_PLUGIN_SYSTEM_PATH leaking into the real one
    # would crash every later test that plays sound.
    environ = {}
    monkeypatch.setattr(namespace["os"], "environ", environ)
    monkeypatch.setattr(namespace["os"].path, "isdir", lambda path: path == "/usr/lib64/gstreamer-1.0")
    monkeypatch.setattr(namespace["sys"], "platform", "linux")
    namespace["use_system_gstreamer_plugins"]()
    assert environ == {"GST_PLUGIN_SYSTEM_PATH": "/usr/lib64/gstreamer-1.0"}


def test_window_launcher_leaves_an_existing_gstreamer_path_alone(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    compile_program('window "W", 100, 100:\n    x = 1\n', "myprog", tmp_path)

    namespace = {}
    exec(compile(calls[0]["launcher_source"], "launcher", "exec"), namespace)
    environ = {"GST_PLUGIN_SYSTEM_PATH": "/my/plugins"}
    monkeypatch.setattr(namespace["os"], "environ", environ)
    monkeypatch.setattr(namespace["sys"], "platform", "linux")
    namespace["use_system_gstreamer_plugins"]()
    assert environ == {"GST_PLUGIN_SYSTEM_PATH": "/my/plugins"}


def test_compile_program_uses_correct_name_and_output_dir(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    compile_program("x = 1\n", "custom_name", tmp_path)

    (call,) = calls
    args = call["args"]
    assert args[args.index("--name") + 1] == "custom_name"
    assert args[args.index("--distpath") + 1] == str(tmp_path / "dist")


def test_broken_script_fails_before_invoking_pyinstaller(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    with pytest.raises(LeopardSyntaxError):
        compile_program("if x\n    y = 1\n", "myprog", tmp_path)
    assert calls == []  # PyInstaller should never have been invoked


def test_compile_file_reads_source_and_defaults_name_to_stem(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    script = tmp_path / "greeter.lep"
    script.write_text("x = 1\n")
    compile_file(script, tmp_path)

    (call,) = calls
    assert call["args"][call["args"].index("--name") + 1] == "greeter"



# ---------------------------------------------------------------------------
# Programs that bring in other files with `use` (GRAMMAR.md §18): the used
# files are embedded in the launcher, so the executable needs none of them.
# ---------------------------------------------------------------------------


def _write_two_file_program(folder):
    (folder / "lib").mkdir()
    (folder / "lib" / "shapes.lep").write_text(
        'use "units.lep"\n\nfunction area(w, h):\n    return str(w * h) & units.name()\n', encoding="utf-8"
    )
    (folder / "lib" / "units.lep").write_text('function name():\n    return " m2"\n', encoding="utf-8")
    script = folder / "rooms.lep"
    script.write_text('use "lib/shapes.lep"\n\nprint shapes.area(3, 4)\n', encoding="utf-8")
    return script


def test_used_files_are_embedded_and_the_launcher_runs_without_them(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    source_dir = tmp_path / "src"
    source_dir.mkdir()
    compile_file(_write_two_file_program(source_dir), tmp_path / "out")

    (call,) = calls
    assert "'lib/shapes.lep'" in call["launcher_source"]
    assert "'lib/units.lep'" in call["launcher_source"]

    # Run the generated launcher somewhere the .lep files are not: it must carry them.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    launcher = elsewhere / "launcher.py"
    launcher.write_text(call["launcher_source"], encoding="utf-8")
    result = subprocess.run([sys.executable, str(launcher)], capture_output=True, text=True, cwd=elsewhere, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, "12 m2\n", "")


def test_a_program_with_no_use_lines_embeds_an_empty_table(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    compile_program("x = 1\n", "myprog", tmp_path)
    assert "MODULES = {}" in calls[0]["launcher_source"]


def test_a_missing_used_file_fails_before_invoking_pyinstaller(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    script = tmp_path / "main.lep"
    script.write_text('use "gone.lep"\n', encoding="utf-8")
    with pytest.raises(LeopardError, match="cannot find the file 'gone.lep'"):
        compile_file(script, tmp_path / "out")
    assert calls == []


def test_a_broken_used_file_fails_naming_that_file(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    (tmp_path / "m.lep").write_text("x = = 1\n", encoding="utf-8")
    script = tmp_path / "main.lep"
    script.write_text('use "m.lep"\n', encoding="utf-8")
    with pytest.raises(LeopardSyntaxError) as info:
        compile_file(script, tmp_path / "out")
    assert info.value.file == "m.lep"
    assert calls == []


def test_source_with_a_use_line_but_no_folder_cannot_be_built(tmp_path, monkeypatch):
    calls = _capture_launcher(monkeypatch)
    with pytest.raises(LeopardError, match="saved to a file first"):
        compile_program('use "m.lep"\n', "myprog", tmp_path)
    assert calls == []

# ---------------------------------------------------------------------------
# One real, slow, end-to-end build: proves the mechanism genuinely produces a
# working standalone executable, not just correctly-shaped PyInstaller args.
# ---------------------------------------------------------------------------


@pytest.mark.slow
def test_real_bare_script_compiles_and_runs_standalone(tmp_path):
    output_path = tmp_path / "output.txt"
    source = (
        "function factorial(n):\n"
        "    if n <= 1:\n"
        "        return 1\n"
        "    else:\n"
        "        return n * factorial(n - 1)\n"
        "\n"
        f'write_file("{output_path.as_posix()}", str(factorial(6)))\n'
    )
    exe_path = compile_program(source, "factorial_test", tmp_path)
    assert exe_path.exists()

    result = subprocess.run([str(exe_path)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0
    assert output_path.read_text() == "720"


@pytest.mark.slow
def test_real_two_file_program_compiles_and_runs_standalone(tmp_path):
    source_dir = tmp_path / "src"
    source_dir.mkdir()
    exe_path = compile_file(_write_two_file_program(source_dir), tmp_path / "out")
    assert exe_path.exists()

    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result = subprocess.run([str(exe_path)], capture_output=True, text=True, cwd=elsewhere, timeout=60)
    assert (result.returncode, result.stdout) == (0, "12 m2\n")
