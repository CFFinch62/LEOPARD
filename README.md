<img src="leopard-banner.svg" alt="Leopard" width="100%"/>

# Leopard

Leopard is a small, beginner-friendly programming language for writing desktop
GUI programs: windows, controls, menus, turtle graphics, editable text
windows, sound, and serial-port and network communication (two-way serial,
receive-only TCP and UDP, with helpers for NMEA 0183). It's a from-scratch, modernized resurrection of
[leopard.bas](original%20-source/leopard.bas), a 2013 Liberty BASIC
application by **Brandon Watts** — this time a real language, with variables,
expressions, control flow, functions, and lists, rather than a
fixed-vocabulary state machine.

**New in 0.8.0:** a window may be empty, so a window made in the
[visual designer](#draw-your-window-the-designer) starts with nothing on it;
controls can be dragged from the toolbox; and colours, fonts, pictures and
list items are chosen with pickers instead of typed. The 0.7 releases brought
the designer itself and [modules](#programs-in-more-than-one-file-modules),
which let a program be split across files.
The [v0.8.4 release](https://github.com/CFFinch62/LEOPARD/releases/tag/v0.8.4)
has the latest `.deb` and Windows and macOS builds of the IDE (it adds `.bold`, `.italic` and `.underline`, which the
designer offers under `fontsize`); the
[v0.8.3 release](https://github.com/CFFinch62/LEOPARD/releases/tag/v0.8.3)
saves a program typed without an extension as a `.lep` file; the
[v0.8.2 release](https://github.com/CFFinch62/LEOPARD/releases/tag/v0.8.2)
added `.fontsize`, the size of a control's text; the
[v0.8.0 release](https://github.com/CFFinch62/LEOPARD/releases/tag/v0.8.0)
describes what is new in 0.8, and the
[v0.7.0 release](https://github.com/CFFinch62/LEOPARD/releases/tag/v0.7.0)
describes the designer and modules.

```
window "Hello", 300, 100:
    label "Hello, world!" as greeting at 10, 10, 200, 24
```

```bash
pip install -e ".[gui]"
leopard run hello.lep
```

## See what it can do: Leopard Instruments

<img src="screenshots/instruments_ais.png" alt="Leopard Instruments showing position, speed, a compass card, a wind dial, depth, and a table and plot of nearby AIS targets" width="100%"/>

[`examples/leopard_instruments.lep`](examples/leopard_instruments.lep) is a
complete marine instrument display, written entirely in Leopard. It reads
NMEA 0183 from a serial port (a GPS or an instrument bus on a USB adapter), a
TCP server or a UDP broadcast (a Wi-Fi NMEA multiplexer), and shows:

- **Position, speed and course**, and a **compass card** that turns with the heading
- **Wind**, apparent and true: the true wind is worked out from the apparent wind and the boat's speed
- **Depth**, with a history and a shallow-water alarm, and water temperature
- **Satellites**: a sky plot and signal-strength bars for GPS, GLONASS, Galileo and BeiDou
- **Waypoint navigation**: cross-track error, range, bearing, closing speed and time to go
- **AIS targets**: a list sorted by range and a plot around your own boat, from
  AIS messages decoded bit by bit

It also has a checksum-verified sentence log, recording to a file, and a red
night mode. It starts in its **built-in simulator**, so you don't need any
hardware. A boat motors round Elliott Bay in Seattle with five AIS vessels
nearby. Every sentence it generates is a real, checksummed NMEA or AIS
sentence, and it goes through the same decoding code a serial port's data does.

```bash
pip install -e ".[gui]"
leopard run examples/leopard_instruments.lep
```

| Satellites | Navigation | Night mode |
|---|---|---|
| <img src="screenshots/instruments_satellites.png" alt="Sky plot and satellite signal-strength bars"/> | <img src="screenshots/instruments_navigation.png" alt="Cross-track error indicator and waypoint data"/> | <img src="screenshots/instruments_night.png" alt="The display in red night mode"/> |

It's about 2,200 lines of readable, heavily commented Leopard. It's a good
program to open once you've worked through a few lessons, to see the language
used for serious work.

## Draw your window: the designer

<img src="screenshots/designer.png" alt="The Leopard IDE with the Greeter program's code on the left and the designer on the right: a toolbox of controls, the properties of the selected Greet button, and a picture of the window with the button selected" width="100%"/>

The Leopard IDE has a visual designer. Press **Designer** on the toolbar (or
`F7`) and a picture of your program's window opens beside the code.

- **Start from an empty window** and build everything on it.
- **Place controls.** Double-click a kind in the toolbox, drag it onto the
  window, or click it and draw it on the window. Move and resize with the
  mouse or the arrow keys, on a 5-pixel grid.
- **Set properties.** Name, caption, place, size, colours, font and more, in
  a table under the toolbox, with a colour dialog, a font list and other
  pickers where there is something to choose. Renaming a control renames it
  everywhere the program uses it.
- **Go to the code.** Double-click a button and the editor jumps to its
  `on click` handler, writing an empty one first if there is none.
- **Build menus** in a menu editor.

There is no separate design file. The designer writes ordinary Leopard into
your `.lep` file as you work, and follows along when you type in the code
instead:

```
button "Greet" as btnGreet at 120, 44, 80, 24
```

It changes only the lines a change needs; your comments, spacing and other
code stay as they were. (One exception: the menu editor rewrites `menu` blocks
whole, so a comment inside one is lost.) Controls can be copied, cut and
pasted, within a window or from one program to another, and an **Align**
menu lines them up, sizes them alike and spaces them evenly. A tab-order
editor sets the order the Tab key visits them in, and **Front / back** sets
which of two overlapping controls is on top. See
[The Designer](user-docs/IDE_GUIDE.md#the-designer) in the IDE guide.

## Programs in more than one file: modules

A `use` line at the top of a file brings in another `.lep` file's functions
and values. You reach them through the file's name and a dot:

```
use "shapes.lep"

print shapes.area(4, 2.5)
print shapes.perimeter(4, 2.5)
```

`shapes.lep` is an ordinary Leopard script:

```
function area(w, h):
    return w * h

function perimeter(w, h):
    return 2 * (w + h)
```

- Each file's functions belong to that file, so two files can both have a
  function called `area` without colliding.
- `use "shapes.lep" as s` gives the module a shorter name.
- A mistake inside a module is reported with its file:
  `In shapes.lep, line 4: ...`
- `leopard check` checks the files a program uses, and `leopard build` packs
  them into the executable.

A module holds code only: functions and values, never a window. A Leopard
program still has one window. See
[examples/modules_demo.lep](examples/modules_demo.lep) and section 18 of the
[language reference](user-docs/LANGUAGE_SPEC.md).

## Installing

### Debian, Ubuntu or Linux Mint

The quickest way is the `.deb` from the
[v0.8.4 release](https://github.com/CFFinch62/LEOPARD/releases/tag/v0.8.4),
which installs the `leopard` command and the IDE:

```bash
sudo dpkg -i leopard-lang_0.8.4-1_all.deb
sudo apt-get install -f
```

### Fedora or openSUSE Tumbleweed

The `.rpm` from the same release installs the same things:

```bash
sudo dnf install ./leopard-lang-0.8.4-1.noarch.rpm       # Fedora
sudo zypper install ./leopard-lang-0.8.4-1.noarch.rpm    # openSUSE (it is not signed: zypper asks first)
```

### Any other Linux

`LeopardIDE-0.8.4-x86_64.AppImage`, also in that release, is the
[IDE](#the-leopard-ide) as a single file with its own Python and Qt — nothing
to install:

```bash
chmod +x LeopardIDE-0.8.4-x86_64.AppImage
./LeopardIDE-0.8.4-x86_64.AppImage
```

It needs glibc 2.35 or later (Ubuntu 22.04, Debian 12, Fedora 36 and newer).
Like the Windows and macOS builds it is the IDE only: for the `leopard` command, or to
compile a program, use a package above or install from source.

### Windows

The quickest way is `LeopardIDE-0.8.4-windows-x64.zip` from the
[v0.8.4 release](https://github.com/CFFinch62/LEOPARD/releases/tag/v0.8.4).
Unzip it anywhere and run `LeopardIDE.exe` in the `LeopardIDE` folder — no
Python needed. Keep the folder together: the program needs the `_internal`
folder beside it.

- It is the [IDE](#the-leopard-ide): it writes and runs Leopard programs, with
  the designer and the built-in guides. For the `leopard` command, or to
  compile a program to an `.exe` (`leopard build`, the IDE's **Build**
  button), install from source instead, as below.
- The program is not code-signed, so Windows SmartScreen may warn the first
  time: choose **More info**, then **Run anyway**.
- In a Leopard program, write a file path with `/`
  (`"C:/Users/me/notes.txt"`) or doubled backslashes
  (`"C:\\Users\\me\\notes.txt"`): a single `\` starts an escape.

### macOS

The quickest way is a zip from the
[v0.8.4 release](https://github.com/CFFinch62/LEOPARD/releases/tag/v0.8.4):
`LeopardIDE-0.8.4-macos-arm64.zip` for a Mac with Apple silicon (M1 and
later), or `LeopardIDE-0.8.4-macos-x64.zip` for an Intel Mac. Unzip it and move `LeopardIDE.app` to your Applications folder — no Python
needed.

- It is the [IDE](#the-leopard-ide): it writes and runs Leopard programs, with
  the designer and the built-in guides. For the `leopard` command, or to
  compile a program to an app (`leopard build`, the IDE's **Build** button),
  install from source instead, as below.
- The app is not signed with an Apple developer ID or notarized, so macOS
  refuses to open it the first time. Choose **Done**, then open **System
  Settings > Privacy & Security**, scroll to the message about LeopardIDE, and
  choose **Open Anyway**. This is needed once.
- Both need macOS 14.4 or later. **About This Mac** in the Apple menu says
  which processor a Mac has. The Intel build also runs on Apple silicon, with
  Rosetta 2.

### From source (Linux, macOS or Windows)

On any system with Python 3.12 or later, you can install from source:

```bash
git clone https://github.com/CFFinch62/LEOPARD.git
cd LEOPARD
```

Leopard is a standard pip package (`leopard-lang`), split into optional
extras so you only install what you need:

```bash
pip install -e .              # the language core only — no GUI dependency at all
pip install -e ".[gui]"       # + PyQt6, needed for window/menu/turtle/sound/serial/network programs
pip install -e ".[build]"     # + PyInstaller, needed for `leopard build`
pip install -e ".[dev]"       # + pytest, for running this project's own test suite
```

A bare (no-window) script never needs PyQt6 installed at all — the language
core has zero GUI dependency.

To make your own standalone build of the IDE on Linux, macOS or Windows, see
[Build a standalone binary](src/leopard_ide/README.md#build-a-standalone-binary).

## Using the CLI

```bash
leopard run script.lep              # run a program
leopard check script.lep            # report syntax errors without running it
leopard build script.lep            # compile it into a standalone executable
leopard build script.lep -o dist -n myapp
```

`leopard build` bundles your script's source, the Leopard runtime, and a
small generated launcher into one `--onefile` PyInstaller executable — no
Python installation required on the machine that runs it.

`leopard check` lexes and parses without executing anything. That distinction
matters: a Leopard program can open dialogs, write files and play sound, so
"does this parse?" should not be answered by running it. Errors are printed as
`<path>:<line>: <message>` — with the file path, unlike the bare
`Line N: message` that `run` reports — so an editor or build tool can attribute
them. It exits 0 when the file is clean and 1 when it is not.

```console
$ leopard check greeter.lep
greeter.lep: no syntax errors

$ leopard check broken.lep
broken.lep:12: expected an expression, found 'NEWLINE'
```

## Editor support

[editors/vscode](editors/vscode) is a VS Code extension for `.lep` files:
syntax highlighting for all 163 reserved words split by role, control-name and
turtle-method awareness, snippets for windows, controls, events and turtle
drawing, and Run / Check / Build commands wired to the Problems panel. An
error inside a file brought in with `use` is marked in that file.

## Learning Leopard

- **[user-docs/LANGUAGE_GUIDE.md](user-docs/LANGUAGE_GUIDE.md)** — start here. A tutorial that
  walks through every part of the language with runnable examples.
- **[user-docs/LANGUAGE_SPEC.md](user-docs/LANGUAGE_SPEC.md)** — the complete, flat reference:
  every operator, statement form, and builtin function in one catalog, kept
  verified against source.
- **[dev-docs/GRAMMAR.md](dev-docs/GRAMMAR.md)** — the incremental design/decision log (why
  things are the way they are), rather than a flat reference.
- **[user-docs/IDE_GUIDE.md](user-docs/IDE_GUIDE.md)** — a tour of the Leopard
  IDE itself (below), for when you're ready to move past a plain text editor.
- **[examples/](examples/)** — twenty-four sample programs, from bare-script
  fundamentals and modules through every window kind, graphics, sound, and serial ports and
  networking, ending with the Leopard Instruments display above. See that
  folder's own README for the full, ordered list.

## The Leopard IDE

Leopard is fully usable from the command line with any text editor, but a
dedicated IDE also lives in this repo, at `src/leopard_ide/` — syntax
highlighting, a run/build toolbar, the
[visual designer](#draw-your-window-the-designer), a file browser, an in-app
documentation viewer (the three files linked above, under Learning Leopard), and the
example curriculum above.

```bash
pip install -e ".[gui]"
leopard-ide
```

## Project layout

```
LANGUAGES/Leopard/
  original -source/leopard.bas   <- original 2013 source, read-only reference
  user-docs/
    LANGUAGE_SPEC.md           <- complete, flat language reference
    LANGUAGE_GUIDE.md          <- beginner tutorial
    IDE_GUIDE.md               <- tour of the Leopard IDE
  dev-docs/
    GRAMMAR.md                 <- design/decision log
    IMPLEMENTATION_PLAN.md     <- project tracker / build history
    FEATURE_PARITY_REVIEW.md   <- gap review vs. the original leopard.bas
    LANGUAGE_ROADMAP.md        <- stdlib/control-flow gap review vs. mainstream languages
  examples/                    <- the example curriculum, ending with leopard_instruments.lep
  screenshots/                 <- images used in this README
  pyproject.toml
  src/leopard_lang/
    tokens.py, lexer.py, ast_nodes.py, parser.py    <- lexer/parser
    modules.py                                       <- `use`: finding and loading other files
    layout.py                                        <- reads and edits a window's layout in source text (for the designer)
    errors.py, environment.py, interpreter.py        <- runtime core
    builtins_core.py, builtins_files.py              <- non-GUI builtins
    cli.py                                           <- `leopard` command
    build.py                                         <- `leopard build` / PyInstaller packaging
    gui/                                              <- windows, menus, turtle, text window, sound
  src/leopard_ide/                                    <- the Leopard IDE (`leopard-ide` command)
    main.py, app/                                     <- editor, file browser, doc viewer, etc.
    app/designer/                                     <- the visual designer
  tests/
  build_ide.py                                        <- standalone PyInstaller build of the IDE
  packaging/                                          <- .deb, .rpm and AppImage builds (see packaging/README.md)
```

## Development

```bash
pip install -e ".[dev,gui,build]"
pytest
```

995 tests, headless (`QT_QPA_PLATFORM=offscreen` set automatically in
`tests/conftest.py`), a few seconds to run. See `dev-docs/IMPLEMENTATION_PLAN.md` for
the full build history and design decisions behind the language.

## Acknowledgments

Leopard's vocabulary and spirit — window/text-window/graphics-window programs,
named GUI controls, turtle graphics — come from **Brandon Watts**'s original
2013 Liberty BASIC application, `leopard.bas`
(`original -source/leopard.bas`, and originally distributed via
leopardprogramming.com). This project is a ground-up reimplementation as a
real programming language, but the idea and design it draws inspiration from
are his.

## License

MIT — see [LICENSE](LICENSE).
