# Leopard example programs

Twenty-four complete, runnable programs, ordered as a curriculum — each one
introduces a specific part of the language, building on the ones before it.
Open any of them in the Leopard IDE and click Run, or from a terminal:

```bash
cd examples
leopard run 01_variables_and_types.lep
```

Run bare (no-window) scripts from inside this `examples/` folder — they
print straight to the console (see lesson 01); lesson 6 also creates and
cleans up a small scratch file/directory to demonstrate file I/O. GUI
examples that reference a relative file path (`controls_showcase.lep`'s icon
button, `sound_demo.lep`'s chime) also expect to be run from this folder.

## Part 1 — The language itself (no window)

| # | File | Covers |
|---|---|---|
| 1 | [`01_variables_and_types.lep`](01_variables_and_types.lep) | Assignment, the four value types, `str()`/`num()`, `.length`, 1-based list indexing (strings support the same `[ ]`/`.length`, plus `split()`/`join()` — see `../user-docs/LANGUAGE_GUIDE.md`'s "Strings" section and lesson 18) |
| 2 | [`02_operators_and_expressions.lep`](02_operators_and_expressions.lep) | Every operator (`+ - * / % ^`, `&`, comparisons, `and`/`or`/`not`), why `+`/`&` are picky on purpose, and `eq` as a word alternative to `=` for equality only |
| 3 | [`03_control_flow.lep`](03_control_flow.lep) | `if`/`elseif`/`else`, `while`, `for..to..step` (including counting down), `break`, `continue` |
| 4 | [`04_functions.lep`](04_functions.lep) | Functions with and without `return`, recursion, and why a function can't mutate an outer variable by assigning to it |
| 5 | [`05_lists.lep`](05_lists.lep) | Building, growing (`.add()`), iterating, replacing an item in place (`list[i] = value`), and rebuilding lists (there's still no in-place remove — see below) |
| 6 | [`06_file_io.lep`](06_file_io.lep) | `write_file`/`append_file`/`read_file`/`delete_file`/`make_dir`/`remove_dir`/`file_exists` |
| 6b | [`modules_demo.lep`](modules_demo.lep) | A program made of two files: `use "modules_shapes.lep" as shapes`, calling the other file's functions and reading its variables through its name and a dot ([`modules_shapes.lep`](modules_shapes.lep) is the file it uses, not a program to run on its own) |

## Part 2 — Windows and controls

| # | File | Covers |
|---|---|---|
| 7 | [`greeter.lep`](greeter.lep) | The smallest complete window: a label, a textbox, a button, one event handler |
| 8 | [`controls_showcase.lep`](controls_showcase.lep) | Every control kind (textbox, textedit, label, button, bmpbutton, listbox, combobox, radiobutton, checkbox, groupbox) and most properties/events at once |
| 9 | [`dialogs.lep`](dialogs.lep) | `notice`/`confirm`/`ask`, plus the file/color/font picker dialogs |
| 10 | [`menus.lep`](menus.lep) | Full menu support: submenus, separators, a checkable item |
| 10b | [`price-calc.lep`](price-calc.lep) | A form laid out in the visual designer, with its work split across modules: fill in any two of price, margin, profit, markup and cost and the rest are worked out. The window file holds only controls and short event handlers; [`price_calc/`](price_calc/) holds the helpers it `use`s — `pricing.lep` (pure arithmetic), `money.lep` (checking typed text, formatting numbers) and `form_tools.lep` (shows how a module acts on controls: the window passes them in as a list) |
| 10c | [`gradebook.lep`](gradebook.lep) | The next step after the price calculator: names and scores in a listbox, with class statistics, saved to and opened from a text file. [`gradebook/`](gradebook/) holds a module that keeps state between clicks (`roster.lep`, which keeps the class inside a one-item list because a function can't reassign a top-level variable), a pure module two other modules use (`grades.lep`), and file saving and loading (`storage.lep`). It also reuses `price_calc/form_tools.lep` unchanged, to fill labels as well as textboxes; `gradebook/sample_class.txt` is a class to open |

## Part 3 — Graphics and text controls

| # | File | Covers |
|---|---|---|
| 11 | [`turtle_demo.lep`](turtle_demo.lep) | A short first turtle-graphics program: a `graphics` control, pen state, movement, one filled shape |
| 12 | [`turtle_full.lep`](turtle_full.lep) | Every turtle command as a dotted method call on a `graphics` control: `go`/`turn`/`goto`/`place`/`home`/`north`, every shape (plain and filled, including `polygon`/`polygonfilled`), text, fonts, background |
| 13 | [`notes.lep`](notes.lep) | A fully-editable text area: just an ordinary `textedit` control placed alongside a label |
| 14 | [`paint_demo.lep`](paint_demo.lep) | A `graphics` control, a `textedit` control, and ordinary buttons together in one window — the payoff of both being controls instead of exclusive window kinds |
| 15 | [`sound_demo.lep`](sound_demo.lep) | `play_sound`/`stop_sound` and `play_music`/`pause_music`/`stop_music` (a small bundled WAV under `assets/` makes this runnable out of the box) |

## Part 4 — Putting it together

| # | File | Covers |
|---|---|---|
| 16 | [`fizzbuzz.lep`](fizzbuzz.lep) | Loops, conditionals, a function, string joining, and a list-backed control, all in one window |
| 17 | [`todo_capstone.lep`](todo_capstone.lep) | A small todo-list app: controls, events, functions, parallel lists standing in for "records," and saving state to a file on close |
| 18 | [`leopard-paint.lep`](leopard-paint.lep) | A small paint program split across modules, the largest of the modular examples (after `price-calc.lep` and `gradebook.lep`). The window file holds the controls, the Log menu and short handlers; [`paint/`](paint/) holds the picture and its undo/redo as a module with state (`picture.lep`), drawing on the canvas the window hands over (`draw.lep`), the dialog questions that build a shape (`questions.lep`), and saving and loading the picture as plain text with `split()`/`join()` (`picture_file.lep`). The only example demonstrating `on mousemove`/`.mouse_x`/`.mouse_y` (a live mouse-position readout) — see `turtle_full.lep` (12) for every other turtle/graphics command |

## Part 5 — Serial ports and networking

| # | File | Covers |
|---|---|---|
| 19 | [`serial_terminal.lep`](serial_terminal.lep) | Two-way serial: a `serialport` component, `list_serial_ports()`, `.write_line()`, `on receive`/`on disconnect`, building NMEA sentences with `nmea_checksum()`, and a `timer` repeating a send every second |
| 20 | [`nmea_monitor.lep`](nmea_monitor.lep) | Receiving NMEA 0183 from a serial port, a `tcpclient` or a `udplistener` with the same handler code; checking each sentence with `nmea_valid()`; decoding position, speed and course from RMC sentences; a `timer` as a "no data" watchdog |
| 21 | [`leopard_instruments.lep`](leopard_instruments.lep) | Capstone: a full marine instrument display, Leopard's counterpart to BEAM's, PLAIN's and FORGE's. It decodes 20 NMEA 0183 sentence types (position, heading, wind, depth, satellites, waypoint navigation) and AIS messages types 1/2/3/5/18/24, including the bit-level 6-bit payload and two-sentence reassembly. It draws the instruments (compass card, wind dial, sky plot, SNR bars, cross-track indicator, AIS plot) on `graphics` controls, redrawing only what changed on a `timer`. The built-in simulator makes real checksummed sentences and AIS payloads and feeds them through the same decoders. Also shows: state kept in window-level lists indexed by named constants (functions can change list items but not reassign variables), an `atan2` built from a polynomial (Leopard has no inverse trig), `sort()` on packed numeric keys to order parallel lists, tabs built from lists of controls, night mode, and menus |

Lessons 19 and 20 need a real device or network feed to show anything; lesson 21
starts in its simulator and needs neither. On Linux, opening a serial port
needs membership in the `dialout` group. Lesson 21's Port list has a
"Type a port..." entry for a port the scan can't see, such as a virtual
port like `/tmp/ttyV0` made by a bridge program or socat.

Lessons 5 and 17 both demonstrate the same real language limit worth knowing
up front: lists can replace an item in place (`list[i] = value`) and append
one (`.add()`), but there's no built-in way to remove one — both lessons show
the standard workaround for removal: build a fresh list with `.add()` and
reassign the whole variable to it.

See `LANGUAGES/Leopard/user-docs/LANGUAGE_GUIDE.md` for a prose walkthrough of the same
material, and `LANGUAGES/Leopard/user-docs/LANGUAGE_SPEC.md` for the complete, precise spec.
