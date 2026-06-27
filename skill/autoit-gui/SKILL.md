---
name: autoit-gui
description: >
  Self-contained Windows GUI automation + runtime verification using ONLY the
  `autoit` MCP — no other skills required. Launch an app, wait for windows, drive
  menus, click/type into controls or by pixel, take a screenshot (via the bundled
  AutoIt _ScreenCapture UDF) and read it back, and PROVE a result by checking a
  file on disk. Use to run an app and confirm a change works: test that a
  patched/cracked app opens and SAVES a file, click an Activate/OK button, dismiss
  a nag, fill a dialog, or reach a specific state. Triggers: "run the app",
  "launch and verify", "screenshot the app", "test open/save", "drive the app",
  "automate clicking/typing", "did the patch work", "is the nag gone", "chạy app
  và kiểm tra", "chụp màn hình", "kiểm tra mở/lưu", "điều khiển ứng dụng". Ships
  with the portable autoit-mcp package; requires only the `autoit` MCP server.
---

# autoit-gui

Everything you need to **run a Windows app and verify it** through one MCP. This
skill is deliberately standalone — it does NOT depend on `run`, `verify`, or
`screen-capture` skills (a fresh machine won't have them). It covers all three
jobs: **launch**, **see** (screenshot), and **prove** (disk + window state).

Core principle: **make the proof deterministic.** Don't infer "save works" from a
screenshot — infer it because `au_wait_file` saw the file land on disk. Use a
screenshot only when you must read pixels (a label position, a rendered dialog).

## Defaults you can rely on
- Window titles match as a **substring** (`au_win_wait("Save")` ⇒ "Save As").
- Coordinates are **physical pixels**; anchor clicks to the window via
  `au_win_get_pos`, or locate by color with `au_pixel_search`.
- Every tool returns `{ok, …}` and never throws — branch on `ok`/`exists`.

## LAUNCH + verify OPEN/SAVE  (the core workflow)
Avoid fragile welcome/home screens by launching **with a document argument**.
```
au_process_close("App.exe")
au_run("C:\\path\\App.exe", "C:\\path\\writable_copy.ext")
au_win_wait("<doc stem>", 60)            # OPEN proven by the window title
au_win_activate("<doc stem>")
# --- Save As (menu, then dialog) ---
au_win_get_text("<doc stem>")            # optional: assert state via text
→ au_wait_file("C:\\path\\_out.ext", 40) # SAVE proven on disk
au_process_close("App.exe")
```
Always open a **copy** of a sample/template so you never overwrite originals.

## Drive a MENU
- Native Win32/MFC: `au_win_menu_select(title, "&File", "Save &As...")`.
- **Qt / WPF / Electron / CEF (most modern apps):**
  `au_win_menu_select` no-ops (owner-drawn menus). Use accelerators:
  `au_win_activate(title)` → `au_send("{ALTDOWN}{ALTUP}")` → `au_send("f")` → `au_send("a")`.

## Type a path into the Win11 "Save As" dialog
Modern dialog ignores classic `Edit1`/`Button1`:
```
au_win_wait("Save As", 15) ; au_win_activate("Save As")
au_send("^a")
au_send("C:\\path\\_out.ext", raw=True)
au_send("{ENTER}")
```

## SCREENSHOT (no screen-capture skill needed)
Use the bundled `_ScreenCapture` UDF through `au_run_au3`, then Read the PNG.
```
au_run_au3('''#include <ScreenCapture.au3>
_ScreenCapture_Capture("C:\\path\\shot.png")
ConsoleWrite("SHOT_OK" & @CRLF)''')
```
Then Read `C:\path\shot.png`. For one window only, get its rect first with
`au_win_get_pos`, then pass `_ScreenCapture_Capture("…png", $left,$top,$right,$bottom)`
(right/bottom = left+width, top+height). Requires full AutoIt — verify once with
`au_autoit_info` (the package bundles it under `autoit3\`).

## Click a button / dismiss a nag
- Native control: `au_control_click(title, "Button1")` (read labels with
  `au_control_get_text`).
- No native control (CEF/Qt): screenshot, read the label's pixel position, convert to
  physical px (×DPI scale, offset by `au_win_get_pos`), `au_mouse_click(x,y)`; or
  `au_pixel_search(l,t,r,b,color)` for a uniquely colored button.

## Read state without pixels
`au_win_get_text(title)` (dialog/About/error wording), `au_statusbar_get_text(title)`,
`au_list_windows()` (find the exact title of a popup that appeared).

## Failure triage
- Window never appears → wrong title fragment / different window → `au_list_windows()`.
- Menu accelerator did nothing → not foreground (`au_win_activate` + wait), or you used
  `au_win_menu_select` on a Qt/CEF app (use accelerators).
- Dialog opened but no file written → use `^a` + raw-type path + `{ENTER}` (not
  `au_control_set_text`).
- Clicks miss → DPI mismatch; re-anchor with `au_win_get_pos` (physical px).
- `au_run_au3` says AutoIt not found → keep `autoit3\` next to `server.py`, or set
  `AUTOIT3_EXE`.
