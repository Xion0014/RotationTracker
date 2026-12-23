"""Mac only: which way of catching global hotkeys works inside a Tk app?

1. Carbon RegisterEventHotKey on the application event target   (Ctrl+Option+Right)
2. Carbon RegisterEventHotKey on the event dispatcher target     (Ctrl+Option+Up)
3. Quartz listen-only event tap                                  (Ctrl+Option+Down)
TextEdit is put in front, then each combo is pressed. Writes test-results/mac-hotkey-diag-<tag>.txt.
"""
import ctypes
import os
import subprocess
import tkinter as tk

os.makedirs("test-results", exist_ok=True)
OUT = open(f"test-results/mac-hotkey-diag-{os.environ.get('RT_TEST_TAG', 'mac')}.txt", "w")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    OUT.write(s + "\n")
    OUT.flush()


root = tk.Tk()
root.title("diag")
hits = []

carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
for fn in ("GetApplicationEventTarget", "GetEventDispatcherTarget"):
    getattr(carbon, fn).restype = ctypes.c_void_p


class HKID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class Spec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


def fourcc(s):
    return int.from_bytes(s.encode(), "big")


HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, HANDLER, ctypes.c_ulong, ctypes.POINTER(Spec),
                                       ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, HKID, ctypes.c_void_p, ctypes.c_uint32,
                                       ctypes.POINTER(ctypes.c_void_p)]
carbon.GetEventParameter.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                     ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]


def make_handler(name):
    def h(call_ref, event, data):
        hk = HKID()
        carbon.GetEventParameter(event, fourcc("----"), fourcc("hkid"), None, ctypes.sizeof(hk), None,
                                 ctypes.byref(hk))
        hits.append(f"{name} (id {hk.id})")
        return 0
    return HANDLER(h)


keep = []
CTRL_OPT = 0x1000 | 0x800
for name, target_fn, key, hid in (("1 app target", "GetApplicationEventTarget", 0x7C, 1),
                                  ("2 dispatcher target", "GetEventDispatcherTarget", 0x7E, 2)):
    target = getattr(carbon, target_fn)()
    h = make_handler(name)
    keep.append(h)
    ref = ctypes.c_void_p()
    st1 = carbon.InstallEventHandler(target, h, 1, ctypes.byref(Spec(fourcc("keyb"), 5)), None, ctypes.byref(ref))
    hk = ctypes.c_void_p()
    st2 = carbon.RegisterEventHotKey(key, CTRL_OPT, HKID(fourcc("RTd" + str(hid)), hid), target, 0, ctypes.byref(hk))
    log(f"method {name}: install={st1} register={st2}")

# 3. Quartz listen-only event tap for key-down events
TAPCB = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)
cg.CGEventTapCreate.restype = ctypes.c_void_p
cg.CGEventTapCreate.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint64, TAPCB,
                                ctypes.c_void_p]
cg.CGEventGetIntegerValueField.restype = ctypes.c_int64
cg.CGEventGetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
cg.CGEventGetFlags.restype = ctypes.c_uint64
cg.CGEventGetFlags.argtypes = [ctypes.c_void_p]
cf.CFMachPortCreateRunLoopSource.restype = ctypes.c_void_p
cf.CFMachPortCreateRunLoopSource.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long]
cf.CFRunLoopGetMain.restype = ctypes.c_void_p
cf.CFRunLoopAddSource.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
kCFRunLoopCommonModes = ctypes.c_void_p.in_dll(cf, "kCFRunLoopCommonModes")


def tap_cb(proxy, etype, event, data):
    if etype == 10:  # key down
        code = cg.CGEventGetIntegerValueField(event, 9)   # kCGKeyboardEventKeycode
        flags = cg.CGEventGetFlags(event)
        if code == 0x7D and flags & 0x40000 and flags & 0x80000:
            hits.append("3 event tap")
    return event


tapcb = TAPCB(tap_cb)
tap = cg.CGEventTapCreate(1, 0, 1, 1 << 10, tapcb, None)   # session tap, head, listen-only, key down
log("method 3 event tap: created =", bool(tap))
if tap:
    src = cf.CFMachPortCreateRunLoopSource(None, tap, 0)
    cf.CFRunLoopAddSource(cf.CFRunLoopGetMain(), src, kCFRunLoopCommonModes)

cg.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
cg.CGEventCreateKeyboardEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_bool]
cg.CGEventSetFlags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]


def press(code):
    for down in (True, False):
        ev = cg.CGEventCreateKeyboardEvent(None, code, down)
        cg.CGEventSetFlags(ev, 0x40000 | 0x80000)
        cg.CGEventPost(0, ev)


def front():
    asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
    return subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True).stdout.strip()


subprocess.run(["open", "-a", "TextEdit"])
seq = [("Ctrl+Option+Right (method 1)", 0x7C), ("Ctrl+Option+Up (method 2)", 0x7E),
       ("Ctrl+Option+Down (method 3)", 0x7D)]


def step(i=0):
    if i == 0:
        log("in front:", front())
    if i < len(seq):
        n = len(hits)
        press(seq[i][1])
        root.after(900, lambda: (log(f"pressed {seq[i][0]} -> got: {hits[n:] or 'nothing'}"), step(i + 1)))
        return
    log("in front at the end:", front())
    log("WORKING METHODS:", sorted(set(h.split(" (")[0] for h in hits)) or "none")
    OUT.close()
    root.destroy()


root.after(90000, lambda: (log("timed out"), OUT.close(), os._exit(1)))
root.after(5000, step)
root.mainloop()
