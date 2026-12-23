"""Checks global hotkeys on a real Windows or Mac machine (run by GitHub Actions on test branches).

Opens the tracker, turns hotkeys on, puts another app in front, presses the hotkeys as
keyboard input, and checks that the tracker flipped turns while the other app stayed in front.
Writes test-results/hotkeys-<platform>.txt.
"""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.getcwd())
os.makedirs("test-results", exist_ok=True)
PLAT = "windows" if sys.platform == "win32" else "mac"
OUT = open(f"test-results/hotkeys-{os.environ.get('RT_TEST_TAG') or PLAT}.txt", "w", encoding="utf-8")


def log(*a):
    line = " ".join(str(x) for x in a)
    print(line, flush=True)
    OUT.write(line + "\n")
    OUT.flush()


import rotation_tracker as r  # noqa: E402

tmp = tempfile.mkdtemp()
r.CONFIG_PATH = os.path.join(tmp, "cfg.json")
os.environ["RT_LIBRARY_DIR"] = os.path.join(tmp, "lib")
r.App.check_updates = lambda self, manual=False: None

app = r.App("examples/puppet_arcto.txt")
for w in app.winfo_children():
    if w.winfo_class() == "Toplevel":
        w.destroy()
app.update()
app.cfg["hotkeys"] = {"enabled": True, "next": "Ctrl+Alt+Right", "prev": "Ctrl+Alt+Left", "restart": ""}
errors = app.apply_hotkeys()
log("backend:", type(app.hotkeys.backend).__name__, "| unavailable:", app.hotkeys.unavailable or "-")
log("register errors:", errors or "none")
log("start turn index:", app.idx)

if PLAT == "windows":
    user32 = ctypes.WinDLL("user32")
    subprocess.Popen(["notepad.exe"])

    def front():
        hwnd = user32.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        return buf.value

    def press(mods, key):
        vk = {"Ctrl": 0x11, "Alt": 0x12, "Shift": 0x10}
        code = r.HOTKEY_KEYS[key][0]
        ext = 1 if key in ("Left", "Right", "Up", "Down") else 0
        for m in mods:
            user32.keybd_event(vk[m], 0, 0, 0)
        user32.keybd_event(code, 0, ext, 0)
        user32.keybd_event(code, 0, ext | 2, 0)
        for m in reversed(mods):
            user32.keybd_event(vk[m], 0, 2, 0)
else:
    cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
    cg.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
    cg.CGEventCreateKeyboardEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_bool]
    cg.CGEventSetFlags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    cg.CFRelease.argtypes = [ctypes.c_void_p]
    for fn in ("CGPreflightPostEventAccess", "AXIsProcessTrusted", "CGPreflightListenEventAccess"):
        try:
            f = getattr(cg, fn)
            f.restype = ctypes.c_bool
            log(f"{fn}:", f())
        except AttributeError:
            log(f"{fn}: not available")
    TAP = [0]

    def front():
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
        return subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True,
                              text=True).stdout.strip()

    def press(mods, key):
        flags = {"Ctrl": 0x40000, "Alt": 0x80000, "Shift": 0x20000, "Cmd": 0x100000}
        f = 0
        for m in mods:
            f |= flags[m]
        code = r.HOTKEY_KEYS[key][1]
        for down in (True, False):
            ev = cg.CGEventCreateKeyboardEvent(None, code, down)
            cg.CGEventSetFlags(ev, f)
            cg.CGEventPost(TAP[0], ev)
            cg.CFRelease(ev)

steps = [("Ctrl", "Alt", "Right")] * 3 + [("Ctrl", "Alt", "Left")]


def mac_checks(then):
    """Does macOS deliver simulated keys at all? Press a plain Right with the tracker in front."""
    app.lift()
    app.attributes("-topmost", True)
    app.focus_force()
    subprocess.run(["osascript", "-e", f'tell application "System Events" to set frontmost of '
                    f'(first process whose unix id is {os.getpid()}) to true'], capture_output=True)

    def go():
        log("app in front for the plain-key check:", front())
        before = app.idx
        press([], "Right")
        app.after(800, lambda: after(before))

    def after(before):
        log(f"plain Right with the tracker in front: turn index {before} -> {app.idx}",
            "(simulated keys DO reach apps)" if app.idx != before else "(simulated keys are NOT delivered)")
        app.attributes("-topmost", False)
        app.go(0)
        subprocess.run(["open", "-a", "TextEdit"])
        app.after(4000, then)

    app.after(1500, go)


def mac_second_pass():
    """Same hotkeys again, posted at the session level instead of the hardware level."""
    TAP[0] = 1
    app.go(0)
    log("--- again, posting at the session tap ---")
    for i, st in enumerate(steps):
        app.after(700 * i, lambda st=st: (press(list(st[:-1]), st[-1]), log(f"pressed {'+'.join(st)} -> turn index {app.idx}")))
    app.after(700 * len(steps) + 800, lambda: log("session tap result: turn index", app.idx))


def run(i=0):
    if i == 0:
        log("app in front while pressing keys:", front())
    if i < len(steps):
        *mods, key = steps[i]
        press(mods, key)
        log(f"pressed {'+'.join(steps[i])} -> turn index {app.idx}")
        app.after(700, lambda: run(i + 1))
        return
    log("app in front at the end:", front())
    ok = app.idx == 2
    log("RESULT:", "PASS" if ok else "FAIL", f"(turn index {app.idx}, expected 2)")
    front_check(ok)


def front_check(ok):
    """With the tracker itself in front, one hotkey press must move exactly one turn."""
    app.go(0)
    app.lift()
    app.attributes("-topmost", True)
    app.focus_force()
    if PLAT == "mac":
        subprocess.run(["osascript", "-e", f'tell application "System Events" to set frontmost of '
                        f'(first process whose unix id is {os.getpid()}) to true'], capture_output=True)

    def go():
        log("in front for the tracker-in-front check:", front())
        press(["Ctrl", "Alt"], "Right")
        app.after(900, done)

    def done():
        log(f"one hotkey press with the tracker in front -> turn index {app.idx} (expected 1)")
        finish(ok and app.idx == 1)

    app.after(1500, go)


def finish(ok):
    log("FINAL:", "PASS" if ok else "FAIL")
    OUT.close()
    app.hotkeys.stop()
    app.destroy()
    sys.exit(0 if ok else 1)


def give_up():
    log("RESULT: FAIL (the test didn't finish in 90 seconds)")
    OUT.close()
    os._exit(1)


app.after(90000, give_up)
if PLAT == "mac":
    mac_checks(run)
else:
    app.after(5000, run)      # give the other app time to open and take focus
app.mainloop()
