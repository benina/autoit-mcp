#!/usr/bin/env python3
"""
autoit-mcp — Windows GUI automation MCP backed by AutoItX (PyAutoIt).

Deterministic UI driving for runtime verification of patched/cracked apps:
launch a target, wait for windows, drive menus/controls/coords, type keys, read
control/window text, search pixels, and ASSERT results on disk — without relying
on screenshots.

Design notes
------------
* Backed by the official AutoItX3 DLL loaded directly (via the `autoit` pip pkg).
  No COM registration needed (unlike Dispatch("AutoItX3.Control")), and no temp
  .au3 generation for ordinary actions — direct DLL calls are faster + sturdier.
* `au_run_au3` is the escape hatch: for anything AutoItX can't do (UDFs like
  _ScreenCapture/ImageSearch, RegRead/Write, complex macros) it runs a full .au3
  via AutoIt3.exe IF installed (set AUTOIT3_EXE or install AutoIt to enable).
* Every tool returns structured JSON ({ok, ...} or {ok:false, error}) and is
  logged to logs/YYYY-MM-DD.log. Title matching defaults to substring mode.

Tools are prefixed `au_`.
"""
import os, sys, time, ctypes, subprocess, functools, logging, tempfile
import ctypes.wintypes as wt
from datetime import date

try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

import autoit
from mcp.server.fastmcp import FastMCP

# ------------------------------------------------------------------ logging --
_HERE = os.path.dirname(os.path.abspath(__file__))
_LOGDIR = os.path.join(_HERE, "logs")
os.makedirs(_LOGDIR, exist_ok=True)
logging.basicConfig(
    filename=os.path.join(_LOGDIR, f"{date.today().isoformat()}.log"),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("autoit-mcp")

# ------------------------------------------------------------ global options --
autoit.auto_it_set_option("WinTitleMatchMode", 2)   # substring match anywhere
autoit.auto_it_set_option("SendKeyDelay", 25)

mcp = FastMCP("autoit")


def tool(fn):
    """Register an MCP tool that always returns structured JSON and never lets
    an exception escape (Claude gets {ok:false,error} instead of a crash)."""
    @functools.wraps(fn)
    def wrapper(*a, **k):
        log.info("CALL %s args=%s kwargs=%s", fn.__name__, a, k)
        try:
            r = fn(*a, **k)
            if not isinstance(r, dict):
                r = {"result": r}
            r.setdefault("ok", True)
            log.info("OK   %s -> %s", fn.__name__, {x: r[x] for x in list(r)[:6]})
            return r
        except Exception as e:                       # noqa: BLE001
            log.exception("FAIL %s", fn.__name__)
            return {"ok": False, "error": str(e), "tool": fn.__name__}
    return mcp.tool()(wrapper)


# ============================================================ process / launch
@tool
def au_run(program: str, args: str = "", workdir: str = "") -> dict:
    """Launch a program (optionally one argument string + working dir). Returns
    the OS pid. Does not wait."""
    cmd = [program] + ([args] if args else [])
    p = subprocess.Popen(cmd, cwd=workdir or None)
    return {"pid": p.pid, "cmd": cmd}


@tool
def au_process_close(image_name: str) -> dict:
    """Force-kill all processes by image name (e.g. 'crackme_patched.exe')."""
    r = subprocess.run(["taskkill", "/F", "/IM", image_name],
                       capture_output=True, text=True)
    return {"returncode": r.returncode, "stdout": r.stdout.strip(),
            "stderr": r.stderr.strip()}


@tool
def au_process_exists(image_name: str) -> dict:
    """True if a process with this image name is running (returns its pid)."""
    pid = autoit.process_exists(image_name)
    return {"running": bool(pid), "pid": int(pid)}


@tool
def au_process_wait_close(image_name: str, timeout: int = 30) -> dict:
    """Wait up to `timeout` s for the named process to exit."""
    rc = autoit.process_wait_close(image_name, timeout)
    return {"closed": bool(rc)}


# ============================================================ window queries
@tool
def au_win_wait(title: str, timeout: int = 30, text: str = "") -> dict:
    """Wait up to `timeout` s for a window whose title contains `title`.
    Returns exists=True/False (never raises on timeout)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if autoit.win_exists(title, text):
            return {"exists": True, "title": title}
        time.sleep(0.5)
    return {"exists": False, "title": title}


@tool
def au_win_exists(title: str, text: str = "") -> dict:
    """True if a window whose title contains `title` currently exists."""
    return {"exists": bool(autoit.win_exists(title, text))}


@tool
def au_win_activate(title: str) -> dict:
    """Bring the matching window to the foreground."""
    autoit.win_activate(title)
    time.sleep(0.3)
    return {"active": bool(autoit.win_active(title))}


@tool
def au_win_get_pos(title: str) -> dict:
    """Window position/size in physical pixels (left, top, width, height)."""
    p = autoit.win_get_pos(title)
    return {"left": p[0], "top": p[1], "width": p[2], "height": p[3]}


@tool
def au_win_get_text(title: str) -> dict:
    """Read the visible text harvested from a window (labels, static text in
    dialogs) — handy to verify a nag/About/error dialog's content."""
    return {"text": autoit.win_get_text(title)}


@tool
def au_win_get_state(title: str) -> dict:
    """Bitmask state of a window (1=exists,2=visible,4=enabled,8=active,
    16=minimized,32=maximized)."""
    return {"state": int(autoit.win_get_state(title))}


@tool
def au_win_set_state(title: str, action: str) -> dict:
    """Show/hide/min/max/restore/activate a window. action in:
    show,hide,minimize,maximize,restore."""
    flags = {"hide": 0, "show": 5, "minimize": 6, "maximize": 3, "restore": 9}
    if action not in flags:
        raise ValueError(f"action must be one of {list(flags)}")
    autoit.win_set_state(title, flags[action])
    return {"action": action}


@tool
def au_win_close(title: str) -> dict:
    """Send WM_CLOSE to the matching window."""
    autoit.win_close(title)
    return {}


@tool
def au_list_windows() -> dict:
    """Enumerate all visible top-level window titles (find dialog names)."""
    user32 = ctypes.windll.user32
    titles = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(h, l):
        if user32.IsWindowVisible(h):
            n = user32.GetWindowTextLengthW(h)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(h, buf, n + 1)
                if buf.value.strip():
                    titles.append(buf.value)
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return {"count": len(titles), "titles": titles}


# ============================================================ input: keys/mouse
@tool
def au_send(keys: str, raw: bool = False) -> dict:
    """Send keystrokes to the active window. AutoIt key syntax unless raw=True
    (raw types every character literally, e.g. full file paths)."""
    autoit.send(keys, mode=1 if raw else 0)
    return {}


@tool
def au_mouse_click(x: int, y: int, button: str = "left", clicks: int = 1) -> dict:
    """Click at absolute physical screen coordinates."""
    autoit.mouse_click(button, x, y, clicks=clicks, speed=5)
    return {"x": x, "y": y, "button": button, "clicks": clicks}


@tool
def au_mouse_move(x: int, y: int) -> dict:
    """Move the cursor to absolute physical screen coordinates."""
    autoit.mouse_move(x, y, speed=5)
    return {"x": x, "y": y}


# ============================================================ controls / menus
@tool
def au_win_menu_select(title: str, item: str, sub1: str = "", sub2: str = "",
                       sub3: str = "") -> dict:
    """Select a native menu item by TEXT (e.g. '&File','Save &As...'). The most
    reliable way to drive an app's menu bar — no focus stealing, no accelerators.
    Use the visible menu text including the '&' mnemonics if present."""
    parts = [p for p in (item, sub1, sub2, sub3) if p]
    autoit.win_menu_select_item(title, *parts)
    return {"selected": parts}


@tool
def au_control_click(title: str, control: str, button: str = "left") -> dict:
    """Click a control by AutoIt control id/text (e.g. 'Button1', '[CLASS:Edit;INSTANCE:1]')."""
    autoit.control_click(title, control, button=button)
    return {}


@tool
def au_control_send(title: str, control: str, keys: str, raw: bool = False) -> dict:
    """Send keys straight to a control WITHOUT activating the window (sturdier
    than au_send for background windows / no focus theft)."""
    autoit.control_send(title, control, keys, mode=1 if raw else 0)
    return {}


@tool
def au_control_set_text(title: str, control: str, text: str) -> dict:
    """Set a control's text directly (e.g. classic dialog 'Edit1')."""
    autoit.control_set_text(title, control, text)
    return {}


@tool
def au_control_get_text(title: str, control: str) -> dict:
    """Read a control's text (verify dialog/label state)."""
    return {"text": autoit.control_get_text(title, control)}


@tool
def au_statusbar_get_text(title: str, part: int = 1) -> dict:
    """Read a window's status-bar text part (e.g. tool hints / cursor coords)."""
    return {"text": autoit.statusbar_get_text(title, part)}


@tool
def au_set_option(option: str, value: int) -> dict:
    """Set an AutoIt option, e.g. ('WinTitleMatchMode',2) or ('SendKeyDelay',25)."""
    autoit.auto_it_set_option(option, value)
    return {"option": option, "value": value}


# ============================================================ clipboard
@tool
def au_clip_get() -> dict:
    """Read the Windows clipboard text."""
    return {"text": autoit.clip_get()}


@tool
def au_clip_put(text: str) -> dict:
    """Write text to the Windows clipboard."""
    autoit.clip_put(text)
    return {}


# ============================================================ pixels (control-less UIs)
@tool
def au_pixel_get_color(x: int, y: int) -> dict:
    """Get the decimal RGB color at a physical screen pixel (CEF/Qt UIs that
    expose no native controls)."""
    return {"color": int(autoit.pixel_get_color(x, y))}


@tool
def au_pixel_search(left: int, top: int, right: int, bottom: int, color: int,
                    shade: int = 0) -> dict:
    """Search a screen rectangle for a pixel of `color` (decimal RGB). Returns
    the found (x,y) or found=False. Useful to locate buttons in chromeless UIs."""
    try:
        x, y = autoit.pixel_search(left, top, right, bottom, color, shade=shade)
        return {"found": True, "x": int(x), "y": int(y)}
    except Exception:
        return {"found": False}


# ============================================================ disk assertions
@tool
def au_file_exists(path: str, min_size: int = 1) -> dict:
    """Deterministic proof of a successful save/export: returns exists+size,
    requiring at least `min_size` bytes."""
    e = os.path.exists(path)
    sz = os.path.getsize(path) if e else 0
    return {"exists": bool(e and sz >= min_size), "size": sz, "path": path}


@tool
def au_wait_file(path: str, timeout: int = 30, min_size: int = 1) -> dict:
    """Wait up to `timeout` s for a file of >= `min_size` bytes to appear
    (proof that a save/export completed)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if os.path.exists(path) and os.path.getsize(path) >= min_size:
            return {"exists": True, "size": os.path.getsize(path), "path": path}
        time.sleep(0.5)
    return {"exists": False, "size": 0, "path": path}


# ============================================================ full-AutoIt escape hatch
_AUTOIT_DIRS = (
    os.path.join(_HERE, "autoit3"),               # bundled with this package (portable)
    r"D:\AI\neo-reverse-lab\autoit-v3\install",   # this lab's install
    r"C:\Program Files\AutoIt3",
    r"C:\Program Files (x86)\AutoIt3",
)


def _find_autoit3():
    """Locate AutoIt3_x64.exe. Order: AUTOIT3_EXE env -> AUTOIT3_DIR env ->
    known install dirs. Robust even if the env var didn't propagate."""
    cand = [os.environ.get("AUTOIT3_EXE", "")]
    dirs = [os.environ.get("AUTOIT3_DIR", "")] + list(_AUTOIT_DIRS)
    for base in dirs:
        if base:
            cand += [os.path.join(base, "AutoIt3_x64.exe"),
                     os.path.join(base, "AutoIt3.exe")]
    for c in cand:
        if c and os.path.exists(c):
            return c
    return None


def _find_aut2exe():
    for base in (os.path.dirname(os.environ.get("AUTOIT3_EXE", "")),) + _AUTOIT_DIRS:
        if not base:
            continue
        for name in (os.path.join(base, "Aut2Exe", "Aut2exe_x64.exe"),
                     os.path.join(base, "Aut2Exe", "Aut2exe.exe"),
                     os.path.join(base, "Aut2exe_x64.exe")):
            if os.path.exists(name):
                return name
    return None


@tool
def au_run_au3(script: str, timeout: int = 120) -> dict:
    """Run an arbitrary AutoIt v3 script (full language: UDFs like _ScreenCapture
    / ImageSearch, RegRead/Write, GUI, complex macros) via AutoIt3.exe. Use this
    only for things AutoItX can't do — ordinary clicks/keys/menus should use the
    dedicated au_* tools (faster, no temp file).

    Requires AutoIt3.exe: install AutoIt or set env AUTOIT3_EXE. To return data,
    have the script `ConsoleWrite(...)`; stdout is captured below."""
    exe = _find_autoit3()
    if not exe:
        return {"ok": False,
                "error": "AutoIt3.exe not found. Install AutoIt (full) or set "
                         "AUTOIT3_EXE. AutoItX (DLL) tools still work without it."}
    fd, path = tempfile.mkstemp(suffix=".au3", dir=os.path.join(_HERE))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(script)
        r = subprocess.run([exe, "/ErrorStdOut", path],
                           capture_output=True, text=True, timeout=timeout)
        return {"exitcode": r.returncode, "stdout": r.stdout, "stderr": r.stderr}
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


@tool
def au_compile_au3(script_path: str, out_exe: str = "", x64: bool = True,
                   timeout: int = 180) -> dict:
    """Compile a .au3 file to a standalone .exe with Aut2Exe (build a portable
    automation tool). Returns the output exe path on success."""
    aut2 = _find_aut2exe()
    if not aut2:
        return {"ok": False, "error": "Aut2Exe not found (install AutoIt full)."}
    if not os.path.exists(script_path):
        return {"ok": False, "error": f"script not found: {script_path}"}
    if not out_exe:
        out_exe = os.path.splitext(script_path)[0] + ".exe"
    cmd = [aut2, "/in", script_path, "/out", out_exe,
           "/x64" if x64 else "/x86"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return {"ok": os.path.exists(out_exe), "out_exe": out_exe,
            "exitcode": r.returncode, "stdout": r.stdout, "stderr": r.stderr}


@tool
def au_autoit_info() -> dict:
    """Report whether full AutoIt (AutoIt3.exe / Aut2Exe) is available and where,
    so you know if au_run_au3 / au_compile_au3 are usable."""
    a3 = _find_autoit3()
    return {"autoit3_exe": a3, "aut2exe": _find_aut2exe(),
            "run_au3_available": bool(a3),
            "env_AUTOIT3_EXE": os.environ.get("AUTOIT3_EXE", "")}


if __name__ == "__main__":
    mcp.run()
