<!-- title: The Leopard IDE Guide -->

# The Leopard IDE Guide

A tour of the Leopard IDE — the editor, file browser, console, and the
handful of things that aren't obvious from just poking around. If you want
to learn the *language*, see `LANGUAGE_GUIDE.md` instead; this is about the
tool you write it in.

---

## Getting started

```bash
pip install -e ".[gui]"
leopard-ide
```

The IDE opens with a single untitled tab, a file browser on the left, and a
console at the bottom. Open a `.lep` file (**File → Open...**, or double-click
one in the file browser) and click **Run** on the toolbar.

A program is saved as a `.lep` file. Type a name without an extension, such as
`price-calc`, and it is saved as `price-calc.lep`. A name you type with an
extension of its own (`notes.txt`) is kept as it is, and choosing **All Files**
in the Save dialog saves the name exactly as typed.

---

## Layout

- **File browser** (left) — navigate the filesystem, bookmark folders you
  come back to, and open files by double-clicking.
- **Editor** (center) — tabbed, one tab per open file. Tabs are closable and
  reorderable by dragging.
- **Console** (bottom, by default) — output from **Run**, plus an input line
  for anything the running program reads from stdin.
- **Designer** (hidden by default) — draw a program's window instead of
  typing its controls. Toggle it with the **Designer** toolbar button,
  **View → Designer**, or `F7`. See [The Designer](#the-designer) below.
- **Documentation panel** (hidden by default) — renders `LANGUAGE_GUIDE.md`,
  `LANGUAGE_SPEC.md`, or this guide right inside the IDE. Toggle it with
  **View → Toggle Documentation**, or open a specific doc from the **Help**
  menu.

**View → Console on Right** moves the console from below the editor to
beside it — the documentation panel follows along next to whichever one is
on the right. **View → Toggle File Browser** and **Toggle Console** hide
either panel entirely if you want the editor full-width.

---

## Editing

- **Syntax highlighting** for Leopard: keywords, builtins/turtle commands,
  strings, numbers, comments, operators, and `.property` access each get
  their own color, following whichever theme is active.
- **Line numbers** and **current-line highlight**, both toggleable in
  Preferences.
- **Auto-indent**: pressing Enter after a line ending in `:` (the start of a
  block — `if`, `while`, `function`, `window`, ...) indents the new line one
  level further, matching Leopard's indentation-delimited blocks. Also
  toggleable in Preferences.
- **Indent / Dedent Selection** (`Ctrl+]` / `Ctrl+[`) — shift the selected
  lines a tab stop in either direction.
- **Comment / Uncomment Selection** (`Ctrl+/`) — toggles a `# ` prefix on
  each selected line.
- **Find / Replace** (`Ctrl+F`) — a dialog for search, replace, and
  replace-all within the current tab.

## Running and building

- **Run** (toolbar, or `leopard run` equivalent) — executes the current
  tab's program. A bare script (no `window`/`text window`/`graphics window`
  header) runs straight through to completion; a windowed program opens its
  window using the IDE's own Qt event loop. Errors — syntax or runtime —
  print to the console with a line number, the same format `leopard run`
  itself uses on the command line.
- **Build** (toolbar) — compiles the current program into a standalone,
  double-clickable executable via PyInstaller, the same thing
  `leopard build script.lep` does from the command line. No Python
  installation is required on the machine that runs the result. Progress and
  any errors print to the console.
- **Clear Console** — empties the console pane without affecting anything
  else.

---

## The Designer

Press **Designer** on the toolbar (or `F7`) and a picture of your program's
window opens beside the code. The two are the same program seen two ways:
whatever you do in the designer is written into the code as you do it, and
whatever you type in the code appears in the designer a moment later.
There is no separate design file. Save, Run and Build work exactly as before.

While the designer is shown, the console sits below the editor, so that code
and design have the full width. If you keep the console on the right, it
moves down when the designer opens and goes back when you close it, and
**View → Console on Right** is unavailable in between.

**Starting a window.** In a new, empty program the designer shows an
**Add a window** button, which writes an empty window for you to build on:
nothing is placed on it for you. A program that is a plain script with code
in it has no window to design.

**Adding controls.** The toolbox lists every kind of control.

- Double-click a kind to put one in the middle of the window, as in Visual
  Basic. Then drag it where you want it.
- Or drag a kind from the toolbox and let go where it should be.
- Or click a kind, then click on the window to drop one at its usual size,
  or drag on the window to draw one that size. A line above the window
  reminds you what you are holding.
- `timer`, `serialport`, `tcpclient` and `udplistener` have no place on the
  window. Clicking one adds it at once, and it appears in the tray under
  the window.
- `Esc` puts the tool down without adding anything.

**Selecting, moving and sizing.**

| To | Do this |
|---|---|
| Select a control | Click it |
| Select several | Drag a box around them, or `Ctrl`-click each one |
| Move | Drag. Everything selected moves together |
| Resize | Drag one of the small squares on a selected control |
| Resize the window | Drag a square on its right or bottom edge, or its corner |
| Move by one pixel | Arrow keys (`Ctrl` + arrow: one grid step) |
| Size by one pixel | `Shift` + arrow keys |
| Place off the grid | Hold `Alt` while dragging (the grid is 5 pixels) |
| Delete | `Delete` |
| Copy, cut, paste | `Ctrl+C`, `Ctrl+X`, `Ctrl+V`, or right-click |
| Undo, redo | `Ctrl+Z`, `Ctrl+Y` — the same undo as the code editor's |

**Choosing colours and fonts.** A colour row (`foreground`, `background`) shows
a swatch of the colour and a **...** button: press it to pick a colour from
the colour dialog. You can also type a colour's name (`lightblue`, `navy`)
or a `#rrggbb` value. A `font` row is a list of the fonts on your computer,
and the `fontsize` row under it is the size of the text in points: choose one
from the list or type any other. Under that, `bold`, `italic` and `underline`
are each `true` or `false`; leave one blank and the text is as the window's.
Clear the box, or choose the blank entry at the top of the font list, to go
back to the usual colour, font or size. The row called **foreground** is the
colour of the text; in the code it is the property `color`, as in
`window.color = "navy"` or `nameLabel.color = "red"`.

**Other things you choose rather than type.**

| Row | On | How it is chosen |
|---|---|---|
| `picture` | a bmpbutton | **...** opens a file dialog. A picture in the program's own folder is written by its short path from there |
| `items` | a listbox or combobox | **...** opens a list to edit, one item on each line. You can still type them with commas between |
| `selected` | a listbox or combobox | a list of the control's own items (when its items are set in the designer) |
| `parity`, `flowcontrol`, `databits`, `stopbits` | a serialport | a list of the values a serial port accepts |
| `baud` | a serialport | a list of the usual speeds; another can be typed |
| `device` | a serialport | a list of the serial ports found on this computer; another can be typed |

**Copying controls.** Select one or more controls and copy them, then paste.
The copies appear a little down and to the right of the originals, already
selected, so you can drag them into place. Each copy gets a new name
(`button1`, `button2`, ...) and keeps its caption, size and settings. Its
event handlers are not copied: double-click the copy to write its own. You
can paste into another program's window too, and pasting into the code
instead gives the controls' lines as text. Cut asks about a control's code
the same way Delete does. While you are working in the picture these keys
mean controls; click in the code and they mean text again.

**Lining controls up.** Select the controls, then press **Align** under the
toolbox (or right-click and choose **Align**):

| Choose | And the selected controls |
|---|---|
| Line up left, right, top or bottom edges | move so that edge matches the one furthest out |
| Centre in a column | sit one above another, centred |
| Centre in a row | sit side by side, centred |
| Make the same width, height or size | grow to match the largest |
| Space evenly across, or down | keep the outer two where they are and even out the gaps between (needs three or more) |
| Centre in the window, across or down | move together, keeping their arrangement, to the middle of the window (works on one control too) |

Each is one step to undo. A control whose place is worked out by the
program is left where it is, and the others line up without it.

**Tab order.** When a program runs, the Tab key moves from control to
control in the order they are written in the code. Press **Tab order...**
under the toolbox (or right-click the window) to change it. The list shows
the controls Tab stops at, first at the top: drag one, or select it and
press **Move up** or **Move down**. **Top to bottom** puts them in reading
order, row by row and left to right.

The designer changes the order by exchanging those controls' lines in the
code; labels, groupboxes and everything else stay where they are. It will
not move a control below a line that already uses it (such as
`nameBox.text = "?"`), and says so if you ask for that. Labels, groupboxes
and graphics are not in the list because Tab does not stop at them. Inside a
textedit, Tab types a tab instead of moving on.

**Front and back.** Where two controls overlap, the one written later in
the code is drawn in front and gets the mouse. Select a control and press
**Front / back** under the toolbox (or right-click and choose
**Front / back**):

| Choose | And the control |
|---|---|
| Bring to front | goes in front of every other control |
| Bring forward one | steps in front of the nearest control covering it |
| Send backward one | steps behind the nearest control it covers |
| Send to back | goes behind every other control |

The usual need is a groupbox that hides the controls placed on it: select
the groupbox and choose **Send to back**. The designer does this by moving
that one control's line in the code, so the other controls keep their tab
order; a control you bring to the front becomes the last one Tab reaches.
As with tab order, a line is not moved below a line that uses the control.

**Properties.** Under the toolbox are the properties of what is selected:
its name, caption, place and size, and settings such as `foreground`,
`enabled` or a listbox's `items` (typed with commas between them). With
nothing selected they are the window's own: its title and size, and its
`background`, `foreground` (the colour of the text on it), `font`, `fontsize`, `bold`, `italic` and `underline`, which become lines
such as `window.background = "lightblue"` at the top of the window. A
window's colours also show through on the controls placed on it, as they
will when the program runs. Type a new
value and press Enter. A setting becomes a line such as
`btnGreet.enabled = false` in the window's code; clearing the value
removes the line again. Changing a control's **name** changes it everywhere
the program uses it.

**Writing the code for a control.** Double-click a control and the editor
jumps to its event handler (`on click btnGreet:` for a button), writing an
empty one first if there is none. A new handler holds a single `print`
line, because a block may not be empty; replace it with your own code.
A label, textbox or groupbox has no events, so a double-click shows where
it is declared.

**Menus.** The **Menus...** button (or a double-click on the window's menu
bar) opens the menu editor: a tree of menus, items, check items, submenus
and separators, with buttons to add, move and delete them. Double-click a
title or name to change it. An `&` in a title marks its shortcut letter.

**Deleting safely.** If a control has event handlers or property lines, the
designer asks whether to delete that code with it or leave it. It also
tells you the lines elsewhere that still use the control, which it leaves
for you to change.

**What the designer will not touch.**

- A control whose place is worked out by the program, for example
  `at margin, 10, width / 2, 24`. It is drawn where the sums put it and can
  be selected, renamed and deleted, but not dragged. If the place depends
  on something only known when the program runs, the control is listed in
  the tray instead.
- A property set from a calculation rather than a plain value. It is shown
  greyed out.
- Everything else in your file. Comments, spacing and code you wrote stay
  exactly as they were; only the lines the change needs are altered. The one
  exception is the menu editor, which writes the `menu` blocks afresh, so a
  comment *inside* a menu block is lost when you change the menus.

**When the code has a mistake.** If the program stops parsing while you
type, a yellow bar names the line, and the designer keeps showing the last
good picture without letting you change it. It follows again as soon as
the mistake is fixed.

---

## File browser

- Double-click a file to open it in a new (or existing) editor tab.
- The **★** button bookmarks the currently browsed folder; bookmarks appear
  in the list above the tree and persist across restarts. Right-click a
  bookmark to remove it.
- Right-click inside the tree for **New File...**, **New Folder...**,
  **Rename...** (files/folders you created), **Delete**, and **Refresh**.

---

## Preferences (Ctrl+,)

Four tabs:

- **Editor** — font size, tab width, word wrap, line numbers, current-line
  highlight, auto-indent.
- **Console** — font size.
- **Theme** — pick the active color theme (see below); the same list as
  the **Theme** menu.
- **Shortcuts** — a reference list of the current keyboard shortcuts (not
  yet editable from here — see the **Edit** and **Help** menus for the live
  actions).

Window size, splitter positions, and the active theme are all remembered
between sessions automatically — nothing to save by hand.

## Themes

Six built in, switchable from the **Theme** menu or the Preferences dialog:
`dark`, `light`, `grey`, `solarized_light`, `solarized_dark`, and
`high_contrast`. Themes affect the whole IDE chrome as well as the editor
and console color scheme — not just syntax colors.

---

## Documentation panel

**Help → Language Guide**, **Help → Language Spec**, and **Help → IDE
Guide** each open the corresponding file from this project's `user-docs/`
folder in the panel on the right (or left, if the console is on the right).
Internal links between the three documents resolve in place; an external
`http(s)` link opens in your system browser instead.

---

## Where to go next

- `LANGUAGE_GUIDE.md` — a tutorial through the Leopard language itself, with
  every example runnable straight from this IDE.
- `LANGUAGE_SPEC.md` — the complete, flat language reference.
- **[examples/](../examples/)** — twenty-three sample programs, from bare-script
  fundamentals and modules through every window kind, graphics, sound, and
  serial ports and networking, to the capstone projects. Open any of them
  here and click Run.
