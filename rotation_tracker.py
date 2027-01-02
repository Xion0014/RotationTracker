#!/usr/bin/env python3
"""
Rotation Tracker - step through guild boss rotations turn by turn.

Open a rotation (.json or .txt), see every action for the current turn,
and press Next (or Space / Right arrow) to move on.

You can also drag a rotation file onto the .exe to open it directly.
"""
import os
import subprocess
import sys


# ----------------------------------------------------------------------------
# Clean start for the packaged exe. This runs before anything else.
#
# A PyInstaller exe unpacks itself into a temporary _MEIxxxx folder. If one copy
# of the exe starts another copy at the same path (which the updater does), the
# new copy inherits the old one's settings and reuses its temp folder, which
# Windows deletes as soon as the old copy closes. Tcl/Tk then fails with
# "couldn't read file .../_tcl_data/auto.tcl".
# ----------------------------------------------------------------------------
def clean_child_env():
    """Environment for starting a fresh, independent copy of the app."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("_PYI_") and k not in ("_MEIPASS2", "TCL_LIBRARY", "TK_LIBRARY")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _restart_clean_if_needed():
    # Only the single-file exe unpacks to a temp folder (the Mac .app doesn't)
    if not hasattr(sys, "_MEIPASS") or os.environ.get("RT_CLEAN_START") or sys.platform == "darwin":
        return                   # only PyInstaller's single-file exe unpacks to a temp folder
    home = getattr(sys, "_MEIPASS", "")
    marker = os.path.join(home, ".rt_owner")
    reused = False
    try:
        # Our own fresh temp folder never has another process's marker in it
        with open(marker, encoding="ascii") as f:
            reused = f.read().strip() != str(os.getpid())
    except OSError:
        pass
    for var, probe in (("TCL_LIBRARY", "init.tcl"), ("TK_LIBRARY", "tk.tcl")):
        d = os.environ.get(var)
        if d and not os.path.isfile(os.path.join(d, probe)):
            reused = True        # the temp folder we were handed is already being deleted
    if reused:
        env = clean_child_env()
        env["RT_CLEAN_START"] = "1"
        try:
            subprocess.Popen([sys.executable] + sys.argv[1:], env=env,
                             cwd=os.path.dirname(sys.executable))
            os._exit(0)
        except OSError:
            pass
    try:
        with open(marker, "w", encoding="ascii") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass


_restart_clean_if_needed()

import json  # noqa: E402
import re  # noqa: E402
import threading  # noqa: E402
import urllib.request
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from datetime import datetime

APP_NAME = "Rotation Tracker"

# Bump this and push to main: GitHub Actions builds the exe and publishes a release,
# and everyone's app offers the update.
APP_VERSION = "1.9.0"
GITHUB_REPO = "Xion0014/RotationTracker"
EXE_ASSET = "RotationTracker.exe"          # Windows single-file release (older installs)
WIN_ZIP_ASSET = "RotationTracker-windows.zip"  # Windows folder release (zipped RotationTracker folder)
MAC_ASSET = "RotationTracker-mac.zip"      # macOS release file (zipped RotationTracker.app)
IS_MAC = sys.platform == "darwin"
UI_FONT = "Helvetica Neue" if IS_MAC else "Segoe UI"
MOD = "Command" if IS_MAC else "Control"   # ⌘ on Mac, Ctrl elsewhere
FONT_BASE = 1.33 if IS_MAC else 1.0        # Tk on macOS draws the same point size smaller
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".rotation_tracker.json")

# ----------------------------------------------------------------------------
# Colors
# ----------------------------------------------------------------------------
BG = "#16181d"
PANEL = "#1f2229"
CARD = "#272b34"
CARD_ALT = "#2a2533"
FG = "#e8eaed"
MUTED = "#9aa0aa"
ACCENT = "#e5484d"
NOTE_FG = "#f5c86b"
PERSONA_BG = "#2a1f33"     # Wonder's persona tag
PERSONA_FG = "#f0abfc"

BTN_COLORS = {
    "S1": "#3b82f6",
    "S2": "#22c55e",
    "S3": "#a855f7",
    "HL": "#f59e0b",
    "GD": "#6b7280",
    "GUARD": "#6b7280",
    "AST": "#14b8a6",
    "ATK": "#ef4444",
    "ATTACK": "#ef4444",
    "ITEM": "#ec4899",
    "HP": "#e5484d",
    "SKIP": "#4b5563",
}
DEFAULT_BTN_COLOR = "#64748b"

CHAR_PALETTE = [
    "#7dd3fc", "#fca5a5", "#86efac", "#fcd34d",
    "#c4b5fd", "#f9a8d4", "#5eead4", "#fdba74",
]

KNOWN_BTNS = set(BTN_COLORS.keys())

# Character-specific button names: (CHARACTER, BUTTON) -> text shown on the badge.
# Rotation files can add their own with "buttonNames" (JSON) or "button:" lines (text).
CHAR_BTN_NAMES = {
    ("KOTONE", "AST"): "Go for Broke",
}

# Button names used for every character (unless a character-specific name above applies).
BTN_NAMES = {
    "GD": "Guard",
}


# ----------------------------------------------------------------------------
# Parsing
# ----------------------------------------------------------------------------
def clean(s):
    """Strip markdown bold markers and whitespace."""
    return re.sub(r"\*\*|__", "", str(s if s is not None else "")).strip()


def is_json_source(raw):
    s = raw.lstrip("\ufeff \t\r\n")
    return s.startswith("{") or s.startswith("[")


def parse_source(raw, json_expected=False):
    """Read a rotation from text: rotation JSON, or any of the text formats."""
    raw = raw.lstrip("\ufeff")
    if is_json_source(raw):
        try:
            return tag_personas(normalize_chars(parse_json(json.loads(raw))))
        except json.JSONDecodeError as e:
            if json_expected:
                raise ValueError(f"This JSON has a formatting error:\n{e}")
    return tag_personas(normalize_chars(parse_text(raw)))


def load_rotation(path):
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read()
    return parse_source(raw, json_expected=path.lower().endswith(".json"))


def _unit_line(u, prefix=""):
    if not isinstance(u, dict) or not u.get("name"):
        return None
    head = " ".join(x for x in [clean(u.get("name")), clean(u.get("awareness")),
                                clean(u.get("rev"))] if x)
    extras = []
    if u.get("gear"):
        extras.append(clean(u["gear"]))
    cards = " / ".join(x for x in [clean(u.get("space")), clean(u.get("sunsky"))] if x)
    if cards:
        extras.append(cards)
    if u.get("role"):
        extras.append(clean(u["role"]))
    if u.get("companion"):
        extras.append("Companion: " + clean(u["companion"]))
    line = prefix + head
    if extras:
        line += "  |  " + "  |  ".join(extras)
    if u.get("note"):
        line += "\n      - " + clean(u["note"])
    return line


def _unit(u, tag=""):
    """Structured unit info for the Team window."""
    if not isinstance(u, dict) or not clean(u.get("name")):
        return None
    return {
        "name": clean(u.get("name")),
        "tag": tag,
        "awareness": clean(u.get("awareness")),
        "rev": clean(u.get("rev")),
        "weapon": clean(u.get("gear") or u.get("weapon")),
        "cards": [c for c in (clean(u.get("space")), clean(u.get("sunsky"))) if c],
        "role": clean(u.get("role")),
        "companion": clean(u.get("companion")),
        "note": clean(u.get("note")),
    }


def _persona(name, skills, note=""):
    return {"name": clean(name), "skills": [clean(s) for s in skills if clean(s)], "note": clean(note)}


def _btn_names(raw):
    """Turn {"KOTONE Ast": "Go for Broke"} into {("KOTONE","AST"): "Go for Broke"}."""
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            parts = str(k).split()
            if len(parts) >= 2 and clean(v):
                out[(" ".join(parts[:-1]).upper(), parts[-1].upper())] = clean(v)
    return out


def norm_action(a):
    """Turn one raw action into {char, btn, detail, alt, kind}. Returns None if empty."""
    if isinstance(a, str):
        a = a.strip()
        return {"char": "", "btn": "", "detail": a, "alt": False, "kind": "note"} if a else None
    if not isinstance(a, dict):
        return None

    char = clean(a.get("char"))
    btn = clean(a.get("btn"))
    persona = clean(a.get("persona"))
    skill = clean(a.get("skill"))
    song = clean(a.get("song"))
    text = clean(a.get("text"))
    alt = bool(a.get("alt"))

    # HP display toggle row
    hp = clean(a.get("hp"))
    if hp:
        return {"char": "", "btn": "HP", "detail": f"HP LOCK {hp.upper()}",
                "alt": alt, "kind": "toggle"}

    if a.get("hl") and not btn:
        btn = "HL"

    bits = []
    if skill:
        bits.append(skill)
    if song:
        bits.append("\u266a " + song)
    if text and text.lower() not in " ".join(bits).lower():
        bits.append(text)
    detail = "   ".join(bits)

    if persona and not char:
        char = "WONDER"
    if not char and not btn:
        if not detail:
            return None
        return {"char": "", "btn": "", "detail": detail, "alt": alt, "kind": "note"}

    return {"char": char, "btn": btn, "detail": detail, "alt": alt, "kind": "action",
            "persona": persona}


def parse_json(data):
    if isinstance(data, list):
        data = {"turns": data}
    setup = data.get("setup") or {}

    title = clean(setup.get("rotationName") or data.get("name") or data.get("title") or "Rotation")
    meta = []
    for key, label in [("boss", "Boss"), ("type", "Mode"), ("patch", "Patch"),
                       ("score", "Score"), ("breaks", "Breaks"), ("side", "Side"),
                       ("credits", "By")]:
        v = clean(setup.get(key))
        if v:
            meta.append(f"{label}: {v}")

    notes = clean(setup.get("notes") or data.get("notes"))
    if data.get("teamNotes"):
        notes = (notes + "\n\n" + clean(data["teamNotes"])).strip()

    units = [x for x in (_unit(u) for u in data.get("units") or []) if x]
    for extra, tag in ((data.get("elucidator"), "Elucidator"), (data.get("backup"), "Backup")):
        x = _unit(extra, tag)
        if x:
            units.append(x)
    personas = [_persona(p.get("name"), p.get("skills") or [], p.get("note"))
                for p in data.get("personas") or [] if isinstance(p, dict) and p.get("name")]

    team = []
    for u in data.get("units") or []:
        line = _unit_line(u)
        if line:
            team.append(line)
    line = _unit_line(data.get("elucidator"), prefix="(Elucidator) ")
    if line:
        team.append(line)
    line = _unit_line(data.get("backup"), prefix="(Backup) ")
    if line:
        team.append(line)
    for p in data.get("personas") or []:
        if isinstance(p, dict) and p.get("name"):
            skills = ", ".join(clean(s) for s in p.get("skills", []) if clean(s))
            pl = f"Persona {clean(p['name'])}" + (f": {skills}" if skills else "")
            if p.get("note"):
                pl += f"  ({clean(p['note'])})"
            team.append(pl)

    turns = []
    for i, t in enumerate(data.get("turns") or []):
        if not isinstance(t, dict):
            continue
        actions = [x for x in (norm_action(a) for a in t.get("actions") or []) if x]
        turns.append({
            "name": clean(t.get("name")) or f"Turn {i + 1}",
            "note": clean(t.get("note")),
            "actions": actions,
        })

    if not turns:
        raise ValueError("No turns were found in this file.")
    return {"title": title, "meta": meta, "notes": notes, "team": team, "turns": turns,
            "units": units, "personas": personas,
            "btn_names": _btn_names(data.get("buttonNames"))}


HEADER_RE = re.compile(
    r"^\s*(?:\[(?P<b>[^\]]+)\]"
    r"|#+\s*(?P<h>.+?)"
    r"|(?P<t>(?:turn|break|phase|wave|round)\s*[\w.\-]*)\s*:?)\s*$",
    re.I,
)
META_RE = re.compile(r"^\s*(title|name|boss|mode|type|patch|score|credits?|by|team|unit|persona|button|notes?)"
                     r"\s*[:=]\s*(.*)$", re.I)


def _text_unit(val):
    """unit: WONDER DGR R3 | weapon: Cursed Ties | cards: A / B | role: X | note: Y | elucidator"""
    segs = [s.strip() for s in val.split("|") if s.strip()]
    if not segs:
        return None
    head = segs[0].split()
    u = {"name": head[0], "tag": "", "awareness": "", "rev": "", "weapon": "", "cards": [],
         "role": "", "companion": "", "note": ""}
    for tok in head[1:]:
        if re.fullmatch(r"R\d+", tok, re.I):
            u["rev"] = tok.upper()
        else:
            u["awareness"] = (u["awareness"] + " " + tok).strip()
    for seg in segs[1:]:
        if ":" in seg:
            k, v = [x.strip() for x in seg.split(":", 1)]
            k = k.lower()
            if k in ("weapon", "gear", "knife"):
                u["weapon"] = v
            elif k in ("cards", "card", "revelation", "revelations"):
                u["cards"] = [c.strip() for c in re.split(r"[/,]", v) if c.strip()]
            elif k in ("role", "companion", "note"):
                u[k] = v
        elif seg.lower() in ("elucidator", "backup"):
            u["tag"] = seg.capitalize()
        else:
            u["note"] = (u["note"] + " " + seg).strip()
    return u


def _text_persona(val):
    """persona: Vasuki - Mediarama, Matarukaja (healing passives)"""
    note = ""
    m = re.search(r"\(([^)]*)\)\s*$", val)
    if m:
        note, val = m.group(1), val[:m.start()]
    val = val.strip()
    name, _, rest = val.partition(" - ") if " - " in val else val.partition(":")
    return _persona(name, re.split(r"\s*,\s*", rest) if rest.strip() else [], note)


# ---- Shorthand format:  "T5 (21) Miku S1, Guard, Vasuki Heal, Berry S3"  /  "B2 ..." ----
COMPACT_RE = re.compile(
    r"^\s*(?:action\s*(?P<act2>\d+)\s*[-:–]?\s*)?"               # optional "Action 19 - " prefix
    r"(?P<kind>turn|t|break|b)\s*(?P<nums>\d+(?:\s*[-–]\s*\d+)*)\s*"
    r"(?:\((?P<act>\d+)\))?\s*[:.\-]?\s*(?P<rest>.*?)\s*$",
    re.I,
)
# "Berry - Perseverance/Sorrow"  or  "Twins - Trust + Power - F/I + P/N"
SHORT_UNIT_RE = re.compile(r"^\s*([A-Za-z][\w.']*(?:\s[A-Za-z][\w.']*){0,2})\s+-\s+(\S.*\S)\s*$")
SHORT_PERSONAS_RE = re.compile(r"^\s*(?:wonder(?:'s)?\s+personas?|personas)\s*:\s*(.+)$", re.I)
BORROW_RE = re.compile(r"^\s*borrow(?:ed)?\s+(?:(\S+?)'s\s+)?([A-Za-z][\w.]*)\s*(.*)$", re.I)
DIVIDER_RE = re.compile(r"^\s*[-=*~_#\s]*\s*(break|breaks|phase\s*2|overdrive)\s*[-=*~_#\s]*$", re.I)
BTN_TOKEN_RE = re.compile(r"^(S[123]|HL|GUARD|GD|AST|GFB|BUTTON)(?:X(\d+))?$")
BTN_CANON = {"GUARD": "Gd", "GD": "Gd", "AST": "Ast", "GFB": "Ast", "BUTTON": "Button"}
SKILL_BTNS = {"S1", "S2", "S3", "HL", "Ast", "Button"}
EVERYONE = {"EVERYONE", "EVERYBODY", "ALL", "TEAM", "OTHERS"}

# Miku's songs: "Heaven 2" / "Miku Fire S1" -> MIKU, S2/S1, ♪ song
MIKU_SONGS = {"HEAVEN": "Heaven", "SPRING": "Spring Storm", "FIRE": "Play-With-Fire",
              "PLAYWITHFIRE": "Play-With-Fire"}
# Twins' highlight elements: "F/I HL" / "P/N HL" -> TWINS
TWINS_ELEMENTS = {"F/I", "P/N", "FIRE/ICE", "PSY/NUKE"}
# Wonder's personas, so "Janosik Taru" is read as Wonder even if the rotation never lists them.
# Personas a rotation lists itself are matched first.
WONDER_PERSONAS = [
    # P5X Normal Personas (the ones Wonder uses), from the Samurai Gamers compendium
    "Agathion", "Andras", "Bicorn", "Hua Po", "Jack-o'-Lantern", "Kelpie", "Koropokkuru", "Mandrake",
    "Mokoi", "Pixie", "Saki Mitama", "Slime", "Apsaras", "High Pixie", "Inugami", "Ippon-Datara",
    "Kodama", "Koppa Tengu", "Kushi Mitama", "Makami", "Nekomata", "Nigi Mitama", "Onmoraki",
    "Orobas", "Shiisaa", "Sudama", "Suzaku", "Black Ooze", "Clotho", "Flauros", "Isis", "Fuu-Ki",
    "Naga", "Rakshasa", "Sandman", "Sui-Ki", "Ara Mitama", "Decarabia", "Jatayu", "Kaiwan",
    "Mithras", "Mitra", "Mothman", "Thoth", "Kikuri-Hime", "Zouchouten", "Girimekhala",
    "Hecatoncheires", "Power", "Rangda", "Red Rider", "Scathach", "Valkyrie", "Yurlungur", "Barong",
    "Garuda", "Raja Naga", "Surt", "Yatagarasu", "Quetzalcoatl", "Berith", "Incubus", "Obariyon",
    "Silky", "Succubus", "Angel", "Jack Frost", "Matador", "Nue", "Oni", "Yaksini", "Anzu",
    "Jikokuten", "Kin-Ki", "Orthrus", "Phoenix", "Arahabaki", "Atropos", "Lachesis", "Belphegor",
    "Hariti", "Lilim", "Bugbear", "Dakini", "Horus", "Koumokuten", "Kumbhanda", "Kushinada",
    "Ose", "Pazuzu", "Queen Mab", "Black Rider", "Cerberus", "Ganesha", "Moloch", "Pale Rider",
    "Parvati", "Skadi", "Dionysus", "Nebiros", "Oberon", "Seiryu", "Genbu", "Janosik", "Archangel",
    "Eligor", "Leanan Sidhe", "Ame-no-Uzume", "Lamia", "Neko Shogun", "Principality", "Setanta",
    "Shiki-Ouji", "Anubis", "Hell Biker", "Unicorn", "White Rider", "Byakko", "Daisoujou",
    "Narcissus", "Okuninushi", "Sarasvati", "Baphomet", "Melchizedek", "Norn", "Seth", "Titania",
    "Belial", "Bishamonten", "Chernobog", "Dominion", "King Frost", "Lakshmi", "Lilith", "Thor",
    "Yamata-no-Orochi", "Alice", "Kohryu", "Yoshitsune", "Black Frost", "Cu Chulainn", "Gabriel",
    "Kurama Tengu", "Mada", "Mara", "Michael", "Nidhoggr", "Sandalphon", "Vishnu", "Yatsufusa",
    # Newer than that list, or seen in rotations
    "Nian", "Vasuki", "Satanael", "Lucifer", "Messiah", "Cybele", "Odin", "Loki", "Mot", "Shiva",
    "Ishtar", "Mother Harlot", "Siegfried", "Attis", "Uriel", "Raphael", "Metatron", "Abaddon",
    "Futsunushi", "Take-Minakata", "Ongyo-Ki", "Hanuman", "Kali", "Forneus", "Kikuri",
    "Arsene",
]
# Other names for the same personas, and short forms people write
PERSONA_ALIASES = {
    "DIO": "Dionysus", "DION": "Dionysus", "JIKO": "Jikokuten", "JIKOUTEN": "Jikokuten",
    "KOUMO": "Koumokuten", "ZOUCHO": "Zouchouten", "BISHA": "Bishamonten", "YOSHI": "Yoshitsune",
    "JANO": "Janosik", "JACKFROST": "Jack Frost", "PALE": "Pale Rider", "LEANAN": "Leanan Sidhe",
    "PYROJACK": "Jack-o'-Lantern", "JACKOLANTERN": "Jack-o'-Lantern", "ZHUQUE": "Suzaku",
    "QINGLONG": "Seiryu", "XUANWU": "Genbu", "BAIHU": "Byakko", "HUANGLONG": "Kohryu",
    "FENGHUANG": "Phoenix", "HOUOU": "Phoenix", "KUSIMITAMA": "Kushi Mitama", "QUEENMEBD": "Queen Mab",
    "YAKSHINI": "Yaksini", "NAGARAJA": "Raja Naga", "BUGS": "Bugbear", "KUSHINADAHIME": "Kushinada",
    "CHERNO": "Chernobog", "SANDAL": "Sandalphon", "MELCHI": "Melchizedek", "QUETZ": "Quetzalcoatl",
    "HECA": "Hecatoncheires", "SARAS": "Sarasvati", "YAMATA": "Yamata-no-Orochi", "OROCHI": "Yamata-no-Orochi",
}
# The other characters' codenames, so they're never taken for a persona
KNOWN_CHARS = {"WONDER", "MIKU", "JOKER", "SKULL", "MONA", "PANTHER", "FOX", "QUEEN", "ORACLE", "NOIR",
               "CROW", "VIOLET", "MARIAN", "KEY", "CHORD", "MESSA", "MOKO", "RIN", "PHOEBE", "CATTLE",
               "PUPPET", "BERRY", "KOTONE", "TWINS", "ELIZABETH", "MITSURU", "YUI"}
# Short names people write for a character -> the name shown in the tracker
CHAR_ALIASES = {"LIZ": "ELIZABETH", "LIZZ": "ELIZABETH", "LIZZY": "ELIZABETH", "LIZZIE": "ELIZABETH",
                "ELIZ": "ELIZABETH", "ELIZA": "ELIZABETH", "BETH": "ELIZABETH"}
# Characters with a color of their own (everyone else gets one from CHAR_PALETTE)
FIXED_CHAR_COLORS = {"ELIZABETH": "#818cf8"}
# palette colors too close to a fixed color, skipped for others when that character is in the rotation
FIXED_COLOR_CLASHES = {"ELIZABETH": {"#c4b5fd"}}


def canonical_char(name):
    k = re.sub(r"[^A-Z]", "", str(name).upper())
    return CHAR_ALIASES.get(k, name)
# Capitalised words at the start of an action that are not a persona (for unknown-persona guessing)
NOT_PERSONA = {"DOUBLE", "TRIPLE", "THEN", "AND", "OR", "ALL", "BOTH", "AUTO", "SKIP", "WAIT", "SWAP",
               "SWITCH", "HEAL", "ITEM", "ITEMS", "USE", "HP", "SP", "BOSS", "ADD", "ADDS", "NOTE", "IF",
               "ALT", "EXTRA", "AGAIN", "SELF", "SICK", "DOWN", "BREAK", "TURN", "ACTION", "ONE", "TWO",
               "NO", "DONT", "DO", "MOVE", "ARCANA", "LINK", "RESO", "RESOUP", "ATTACK", "ATK", "GUARD"}
ITEM_PREFIXES = ("RECOV", "TAKEMEDIC", "MEDIC", "REVIV", "SOMA", "BEAD", "SNUFF", "CHEWING", "BALM",
                 "LIFESTONE", "AMRITA", "VANISH", "GOHO", "TAKE")


def _pkey(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()   # Jánošík -> Janosik
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def split_persona(words, declared=()):
    """If words start with one of Wonder's personas, return (name, number of words it used)."""
    if not words:
        return "", 0
    # Personas the rotation lists: exact or a short form ("Dio" for "Dion"), at least 3 letters
    w0 = _pkey(words[0])
    for p in declared:
        if w0 and len(w0) >= 3 and _pkey(p).startswith(w0) and len(p.split()) == 1:
            return p, 1
    for n in (3, 2):                                   # "Jack Frost", "Yamata no Orochi", "Pyro Jack"
        if len(words) >= n:
            k = _pkey("".join(words[:n]))
            for p in list(declared) + WONDER_PERSONAS:
                if _pkey(p) == k:
                    return p, n
            if k in PERSONA_ALIASES:
                return PERSONA_ALIASES[k], n
    if w0 in PERSONA_ALIASES:
        return PERSONA_ALIASES[w0], 1
    for p in WONDER_PERSONAS:
        pk = _pkey(p)
        # exact, or a short form of 4+ letters ("Jiko", "Dion"); multi-word names need the full name
        if pk == w0 or (len(w0) >= 4 and " " not in p and pk.startswith(w0)):
            return p, 1
    return "", 0


# Moves only one character has: a line that's just "VoA" is Yui's
EXCLUSIVE_MOVES = {"VOA": "YUI"}

# Elements, shown as colored tags for the characters who pick one (Elizabeth, the Twins)
ELEMENT_CHARS = {"ELIZABETH", "TWINS"}
ELEMENTS = {  # name: (tag color, text color)
    "Phys": ("#a3a3a3", "#111"), "Gun": ("#78716c", "white"), "Fire": ("#ef4444", "white"),
    "Ice": ("#38bdf8", "#082f49"), "Elec": ("#facc15", "#422006"), "Wind": ("#22c55e", "white"),
    "Psy": ("#ec4899", "white"), "Nuke": ("#14b8a6", "white"), "Bless": ("#fde68a", "#422006"),
    "Curse": ("#7e22ce", "white"), "Almighty": ("#e5e7eb", "#111"),
}
_ELEMENT_WORDS = {"PHYS": "Phys", "PHYSICAL": "Phys", "GUN": "Gun", "FIRE": "Fire", "AGI": "Fire",
                  "ICE": "Ice", "BUFU": "Ice", "ELEC": "Elec", "ELECTRIC": "Elec", "ZIO": "Elec",
                  "WIND": "Wind", "GARU": "Wind", "PSY": "Psy", "PSI": "Psy", "PSIO": "Psy",
                  "NUKE": "Nuke", "FREI": "Nuke", "BLESS": "Bless", "KOU": "Bless", "HAMA": "Bless",
                  "CURSE": "Curse", "EIHA": "Curse", "MUDO": "Curse", "ALMIGHTY": "Almighty"}
# one-letter forms used in pairs like B/C, F/I, P/N
_ELEMENT_LETTERS = {"F": "Fire", "I": "Ice", "E": "Elec", "W": "Wind", "P": "Psy", "N": "Nuke",
                    "B": "Bless", "C": "Curse"}


def split_elements(detail):
    """'B/C Wind (boss)' -> ([['Bless', 'Curse'], ['Wind']], '(boss)'): element tags first, then the rest."""
    groups, words = [], detail.split()
    while words:
        parts = words[0].strip(",;").split("/")
        names = []
        for part in parts:
            k = re.sub(r"[^A-Za-z]", "", part).upper()
            name = _ELEMENT_WORDS.get(k) or (_ELEMENT_LETTERS.get(k) if len(parts) > 1 else None)
            if not name:
                break
            names.append(name)
        if not names or len(names) != len(parts):
            break
        groups.append(names)
        words.pop(0)
    return groups, " ".join(words)


def normalize_chars(rot):
    """'LIZ: S1', units named 'Liz', JSON 'char': 'Liz' -> ELIZABETH."""
    for t in rot["turns"]:
        for a in t["actions"]:
            if a.get("char"):
                c = canonical_char(a["char"])
                if c != a["char"]:
                    a["char"] = c
            elif not a.get("btn") and a["kind"] in ("action", "note"):
                first = re.sub(r"[^A-Z]", "", a["detail"].split()[0].upper()) if a["detail"].split() else ""
                if first in EXCLUSIVE_MOVES:                 # "VoA" -> YUI  VoA
                    a.update(char=EXCLUSIVE_MOVES[first], kind="action")
    for u in rot.get("units") or []:
        c = canonical_char(u["name"])
        if c != u["name"]:
            u["name"] = c.title()
    return rot


def tag_personas(rot):
    """Give Wonder's actions their persona, from 'Janosik Taru', 'Vasuki - Mediarama' and so on."""
    declared = [p["name"] for p in rot.get("personas") or []]
    for t in rot["turns"]:
        for a in t["actions"]:
            if a.get("persona") or a["kind"] == "toggle" or a["char"].upper() not in ("", "WONDER"):
                continue
            words = a["detail"].replace("\u2192", " ").split()
            name, used = split_persona(words, declared)
            if not name:
                continue
            rest = " ".join(words[used:])
            rest = re.sub(r"^\s*[-:]\s*", "", rest)        # "Vasuki - Mediarama"
            a.update(char="WONDER", persona=name, detail=rest, kind="action")
    return rot


# Words that never start a character name when guessing characters from the turn lines
NOT_CHARS = {"HP", "GUARD", "GD", "OR", "AND", "THEN", "SKIP", "AUTO"}


def split_top(s, sep):
    """Split on sep, ignoring separators inside parentheses."""
    out, depth, buf = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            out.append(buf)
            buf = ""
        else:
            buf += ch
    out.append(buf)
    return [x.strip() for x in out if x.strip()]


def _short_personas(val):
    """'Vasuki (Media, Sukukaja), Dion (UT + Cohesion), Shark (damage passives)'"""
    out = []
    for part in split_top(val, ","):
        m = re.match(r"^\s*([^(]+?)\s*(?:\((.*)\))?\s*$", part)
        if not m:
            continue
        inner = (m.group(2) or "").strip()
        skills = [s.strip() for s in re.split(r"\s*[,+]\s*", inner) if s.strip()]
        note = ""
        # "(damage passives)" is a description, not a list of skills
        if len(skills) == 1 and " " in skills[0] and skills[0][:1].islower():
            note, skills = skills[0], []
        out.append(_persona(m.group(1), skills, note))
    return out


def _looks_like_persona_list(val):
    parts = split_top(val, ",")
    return len(parts) >= 2 and all(re.match(r"^[A-Za-z][\w.\- ]*\(.*\)$", p) for p in parts)


def _blank_unit(name):
    return {"name": name, "tag": "", "awareness": "", "rev": "", "weapon": "", "cards": [],
            "role": "", "companion": "", "note": ""}


def _turn_numbers(nums):
    ns = [int(x) for x in re.split(r"\s*[-–]\s*", nums)]
    if len(ns) == 2 and ns[1] > ns[0] + 1:
        return list(range(ns[0], ns[1] + 1))
    return ns


def parse_compact_actions(text, chars, personas):
    """Turn 'Miku S1, Guard, Vasuki Heal, Berry HL + Guard' into action dicts."""
    actions = []
    prev = ""
    for part in split_top(text, ","):
        group_char, group_persona = "", ""
        for i, sub in enumerate(split_top(part, "+")):
            act = _compact_one(sub, chars, personas, allow_guess=(i == 0))
            if act is None:
                continue
            if not act["char"] and act["kind"] == "action":
                if i > 0 and group_char:              # "Twins Button + Guard" -> Twins guards
                    act["char"] = group_char
                    if group_persona and not act.get("persona"):   # "Vasuki Sig + HL"
                        act["persona"] = group_persona
                elif act["btn"] in SKILL_BTNS and prev:   # "Dio HL, S2, S2" -> Dio's S2
                    act["char"] = prev
            if act["char"]:
                group_char = act["char"]
                group_persona = act.get("persona", "")
                # Wonder's HL is an interrupt: a bare "S2" after "Dio HL" belongs to whoever acted before
                if not (act["char"] == "WONDER" and act["btn"] == "HL") or not prev:
                    prev = act["char"]
            actions.append(act)
    return actions


CHAR_BTNS = {"S1", "S2", "S3", "AST", "GFB", "BUTTON"}   # moves only the other characters have


def _looks_like_new_persona(words):
    """'Nian Sig', 'Nian HL': a capitalised name nobody listed, then HL or a move (not S1/S2/S3)."""
    w0 = words[0]
    k = _pkey(w0)
    if not re.fullmatch(r"[A-Z][A-Za-z'\-]{2,}", w0) or k in NOT_PERSONA or k in EVERYONE \
            or k.startswith(ITEM_PREFIXES) or BTN_TOKEN_RE.match(k):
        return False
    nxt = next((x for x in words[1:] if not x.startswith("(")), "")
    m = BTN_TOKEN_RE.match(re.sub(r"[(),.]", "", nxt).upper()) if nxt else None
    if m and m.group(1) in CHAR_BTNS | {"GUARD", "GD"}:
        return False                     # "Double S3" is the previous character's S3
    return bool(nxt)                     # a lone word is too little to go on


def _compact_one(t, chars, personas, allow_guess=False):
    t = t.strip()
    if not t:
        return None
    hp = re.match(r"^hp\s*lock\s*(on|off)?\s*$", t, re.I)
    if hp:
        return {"char": "", "btn": "HP", "detail": f"HP LOCK {(hp.group(1) or 'ON').upper()}",
                "alt": False, "kind": "toggle"}

    words = t.split()
    char, persona, song = "", "", ""
    w0 = re.sub(r"[^\w]", "", words[0]).upper()
    two = split_persona(words[:3], personas) if len(words) >= 2 else ("", 0)
    if two[1] >= 2:                                  # "Queen Mab Sig" before the character Queen
        char, persona = "WONDER", two[0]
        words = [words[0]] + words[two[1]:]
    elif w0 in EVERYONE:
        char = "EVERYONE"
    elif w0 in CHAR_ALIASES:                         # "Liz B/C" -> Elizabeth
        char = CHAR_ALIASES[w0]
    elif w0 in chars:
        char = w0
    elif w0 in MIKU_SONGS:
        char, song = "MIKU", MIKU_SONGS[w0]
    elif words[0].upper() in TWINS_ELEMENTS:
        char = "TWINS"
    else:
        persona, used = split_persona(words, personas)
        if persona:
            char = "WONDER"
            words = [words[0]] + words[used:]     # drop the rest of a multi-word persona name
        elif allow_guess and _looks_like_new_persona(words):
            char, persona = "WONDER", words[0]    # a persona this app doesn't know yet
    rest = words[1:] if char else words
    if song or (char == "TWINS" and words[0].upper() in TWINS_ELEMENTS):
        rest = [words[0]] + rest       # keep the song / element word

    # Miku: "Heaven 2", "Miku Spring 1", "Fire S1"
    if char == "MIKU" and rest:
        r0 = re.sub(r"[^\w]", "", rest[0]).upper()
        if r0 in MIKU_SONGS:
            song = MIKU_SONGS[r0]
            rest = rest[1:]
            if rest and re.fullmatch(r"[123]", rest[0]):
                rest = ["S" + rest[0]] + rest[1:]

    btn = ""
    if not re.search(r"\bor\b", t, re.I):          # "Guard or Heal" stays as plain text
        depth = 0
        for j, tok in enumerate(rest):
            inside = depth > 0 or tok.startswith("(")
            depth += tok.count("(") - tok.count(")")
            if inside:
                continue                       # ignore words inside (...) comments
            m = BTN_TOKEN_RE.match(re.sub(r"[(),.]", "", tok).upper())
            if m:
                btn = BTN_CANON.get(m.group(1), m.group(1))
                rest = rest[:j] + rest[j + 1:]
                if m.group(2):
                    rest = rest + [f"×{m.group(2)}"]
                break
    detail = " ".join(rest)
    detail = re.sub(r"^\s*[xX×]\s*(\d+)\b", r"×\1", detail)    # "GFB x 2" -> "×2"
    detail = re.sub(r"^\s*-\s+", "", detail)                     # "S3 - (4)" -> "(4)"
    if char == "MIKU" and not song and detail:        # "Miku S2 Fire": the song after the button
        first, _, more = detail.partition(" ")
        if re.sub(r"[^\w]", "", first).upper() in MIKU_SONGS:
            song, detail = MIKU_SONGS[re.sub(r"[^\w]", "", first).upper()], more.strip()
    if song:
        detail = ("♪ " + song + ("   " + detail if detail else "")).strip()
    return {"char": char, "btn": btn, "detail": detail, "alt": False, "kind": "action",
            "persona": persona}


NOTE_RE = re.compile(r"^\s*(?:note\s*[:=]|>)\s*(.*)$", re.I)
ACTION_RE = re.compile(r"^\s*(?P<char>[^:]{1,30}?)\s*:\s*(?P<rest>.*)$")
ALT_RE = re.compile(r"^\s*(?:\(alt\)|alt\s*[:\-])\s*", re.I)


def _guess_chars(raw):
    """Names that start actions followed by a button (e.g. 'Puppet S3') in 2+ places."""
    counts = {}
    for line in raw.splitlines():
        cm = COMPACT_RE.match(line)
        if not cm:
            continue
        for part in split_top(cm.group("rest"), ","):
            for sub in split_top(part, "+"):
                w = sub.split()
                m = BTN_TOKEN_RE.match(re.sub(r"[(),.]", "", w[1]).upper()) if len(w) >= 2 else None
                # S1/S2/S3/Guard... mark a character; an HL alone could be Wonder's persona
                if m and m.group(1) != "HL" and re.fullmatch(r"[A-Za-z][A-Za-z.']+", w[0]) \
                        and not split_persona([w[0]])[0]:
                    k = w[0].upper()
                    if k not in MIKU_SONGS and k not in NOT_CHARS:
                        counts[k] = counts.get(k, 0) + 1
    return {k for k, c in counts.items() if c >= 2}


def parse_text(raw):
    title = "Rotation"
    meta, notes, team, turns, units, personas = [], [], [], [], [], []
    btn_names = {}
    cur = None
    first = True
    title_set = False
    order_chars = set()
    after_divider = False
    break_no = 0
    guessed = _guess_chars(raw)

    def known_chars():
        pnames = [p["name"].upper() for p in personas] + [_pkey(p) for p in WONDER_PERSONAS] \
            + list(PERSONA_ALIASES)
        guesses = {g for g in guessed if not any(len(g) >= 3 and pn.startswith(g) for pn in pnames)}
        return ({u["name"].upper() for u in units} | order_chars | guesses | KNOWN_CHARS) - NOT_CHARS

    def unit_named(name):
        u = next((x for x in units if x["name"].upper() == name.upper()), None)
        if u is None:
            u = _blank_unit(name)
            units.append(u)
        return u

    for line in raw.splitlines():
        if not line.strip() or line.strip().startswith("//"):
            continue
        is_meta_line = bool(META_RE.match(line))
        is_first = first and not is_meta_line          # "Boss:"/"Type:" lines above the title don't count
        if not is_meta_line:
            first = False

        # "-Break-", "--- Break ---", a bare "Break": divider before the break turns
        if DIVIDER_RE.match(line):
            after_divider = True
            continue

        # Shorthand turn lines: T1 ..., B2 ..., T7-8-9 ..., Turn 3 (11) ..., Action 19 - T4: ...
        cm = COMPACT_RE.match(line)
        if cm:
            is_break = cm.group("kind").lower().startswith("b")
            label = "Break" if is_break else "TURN"
            ns = _turn_numbers(cm.group("nums"))
            group = (("B" if is_break else "T") + "-".join(str(n) for n in ns)) if len(ns) > 1 else ""
            rest = cm.group("rest")
            lead = ""
            lm = re.match(r"^\s*\(([^()]*)\)\s*(.*)$", rest)    # "(Twins Auto S3 must hit an add) ..."
            if lm:
                lead, rest = lm.group(1).strip(), lm.group(2)
            acts = parse_compact_actions(rest, known_chars(), [p["name"] for p in personas]) if rest else []
            act_no = cm.group("act") or cm.group("act2")
            for k, n in enumerate(ns):
                note = []
                if act_no and k == 0:
                    note.append(f"Action {act_no}")
                if lead and k == 0:
                    note.append(lead)
                if group:
                    note.append(f"({group} are the same)")
                name = f"{label} {n}"
                if after_divider and not is_break:          # T8 after "-Break-" -> "Break 1 (T8)"
                    break_no += 1
                    name = f"Break {break_no} (T{n})"
                cur = {"name": name, "note": "  ·  ".join(note),
                       "actions": [dict(a) for a in acts]}
                turns.append(cur)
            continue

        m = HEADER_RE.match(line)
        if m:
            name = (m.group("b") or m.group("h") or m.group("t")).strip()
            if m.group("t") and not re.search(r"\d", name):
                continue          # a bare "Break" line is just a divider
            cur = {"name": name, "note": "", "actions": []}
            turns.append(cur)
            continue

        if cur is None:
            if is_first:
                # "Puppet a6 brr v2 - Credit: ARCTO"
                cr = re.match(r"^(.*?)\s*[-|(]?\s*\b(?:credits?|by)\s*[:\-]\s*([^)]*)\)?\s*$", line, re.I)
                if cr and cr.group(1).strip():
                    title = cr.group(1).strip().rstrip(":-").strip()
                    title_set = True
                    meta.append("By: " + cr.group(2).strip())
                    continue
            pm = SHORT_PERSONAS_RE.match(line)
            if pm:
                personas.extend(_short_personas(pm.group(1)))
                continue
            # "Twins > Wonder > Kotone > Puppet"  (turn order)
            if line.count(">") >= 2:
                names = [x.strip() for x in line.split(">") if x.strip()]
                order_chars.update(re.sub(r"[^\w]", "", x).upper() for x in names)
                meta.append("Order: " + "  >  ".join(names))
                continue
            # "Borrow Xion's Puppet"
            bm = BORROW_RE.match(line)
            if bm:
                u = unit_named(bm.group(2))
                u["tag"] = "Borrow"
                if bm.group(1):
                    u["note"] = (f"Borrow from {bm.group(1)}  " + u["note"]).strip()
                if bm.group(3):
                    u["note"] = (u["note"] + " " + bm.group(3)).strip()
                continue
            um = SHORT_UNIT_RE.match(line)
            if um and not META_RE.match(line) and not is_first:
                head, val = um.group(1).strip(), um.group(2)
                if _looks_like_persona_list(val):
                    # "Ice Age - Shark (passives), Dion (UT + Cohesion), Jiko (Taru + Mataru)"
                    personas.extend(_short_personas(val))
                    w = unit_named("Wonder")
                    if head.upper() != "WONDER":
                        w["weapon"] = w["weapon"] or head
                    continue
                parts = [p.strip() for p in re.split(r"\s+-\s+", val) if p.strip()]
                if " " not in head and parts and ("/" in parts[0] or "+" in parts[0] or len(parts[0].split()) <= 3):
                    u = unit_named(head)
                    u["cards"] = [c.strip() for c in re.split(r"\s*[/+]\s*", parts[0]) if c.strip()]
                    extra = "  ·  ".join(parts[1:])
                    if extra:
                        u["note"] = (u["note"] + "  " + extra).strip()
                    continue
            if re.match(r"^\s*[\d.,]+(?:\s*[-–~]\s*[\d.,]+)?\s*(?:billion|bil|b|million|mil|m)\s*$",
                        line, re.I) and not is_first:
                meta.append("Score: " + line.strip())
                continue
            wm = re.match(r"^\s*(R\d+)\s+([A-Za-z].*?)\s*$", line)
            if wm and not is_first:
                wonder = unit_named("Wonder")
                wonder["rev"], wonder["weapon"] = wm.group(1).upper(), wm.group(2)
                continue
            mm = META_RE.match(line)
            if is_first and not mm:
                title = line.strip().rstrip(":").strip()
                title_set = True
                continue
            if mm:
                key, val = mm.group(1).lower(), mm.group(2).strip()
                if key in ("title", "name") and not (title_set and key == "name"):
                    title = val
                elif key.startswith("note"):
                    notes.append(val)
                elif key == "team":
                    team.append(val)
                elif key == "unit":
                    u = _text_unit(val)
                    if u:
                        units.append(u)
                elif key == "persona":
                    personas.append(_text_persona(val))
                elif key == "button":
                    # button: KOTONE Ast = Go for Broke
                    k, _, v = val.partition("=")
                    btn_names.update(_btn_names({k.strip(): v.strip()}))
                else:
                    meta.append(f"{key.capitalize()}: {val}")
            else:
                notes.append(line.strip())
            continue

        nm = NOTE_RE.match(line)
        if nm:
            cur["note"] = (cur["note"] + " " + nm.group(1).strip()).strip()
            continue

        alt = False
        if ALT_RE.match(line):
            alt = True
            line = ALT_RE.sub("", line, count=1)

        am = ACTION_RE.match(line)
        if am:
            char = am.group("char").strip()
            rest = am.group("rest").strip()
            if char.upper() == "HP":
                cur["actions"].append({"char": "", "btn": "HP", "detail": f"HP LOCK {rest.upper()}",
                                       "alt": alt, "kind": "toggle"})
                continue
            parts = rest.split(None, 1)
            btn, detail = "", rest
            if parts and parts[0].upper() in KNOWN_BTNS:
                btn = parts[0]
                detail = parts[1] if len(parts) > 1 else ""
            kind = "toggle" if btn.upper() == "HP" else "action"
            cur["actions"].append({"char": char, "btn": btn, "detail": detail,
                                   "alt": alt, "kind": kind})
        else:
            cur["actions"].append({"char": "", "btn": "", "detail": line.strip(),
                                   "alt": alt, "kind": "note"})

    if not turns:
        raise ValueError(
            "No turns were found.\nStart each turn on its own line with T1, B1, TURN 1 or Break 2."
        )
    return {"title": title, "meta": meta, "notes": "\n".join(notes), "team": team, "turns": turns,
            "units": units, "personas": personas, "btn_names": btn_names}


# ----------------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------------
# ----------------------------------------------------------------------------
# Saved rotations (a folder of the original .txt / .json files)
# ----------------------------------------------------------------------------
def data_dir():
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or home
    elif IS_MAC:
        base = os.path.join(home, "Library", "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return os.path.join(base, "RotationTracker")


def library_dir():
    d = os.environ.get("RT_LIBRARY_DIR") or os.path.join(data_dir(), "Saved rotations")
    os.makedirs(d, exist_ok=True)
    return d


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(name)).strip(" .")
    return re.sub(r"\s+", " ", name)[:80] or "Rotation"


def library_path(name, raw):
    return os.path.join(library_dir(), safe_name(name) + (".json" if is_json_source(raw) else ".txt"))


GUILD_TYPES = ("MLD", "DOD", "NOD", "SOS")


def rot_meta(rot, *labels):
    """First 'Label: value' from a rotation's details, e.g. rot_meta(rot, "Boss")."""
    for m in rot.get("meta") or []:
        k, _, v = m.partition(":")
        if k.strip().lower() in [l.lower() for l in labels] and v.strip():
            return v.strip()
    return ""


def guess_guild_type(rot):
    t = rot_meta(rot, "Type", "Mode").upper()
    if t in GUILD_TYPES:
        return t
    m = re.search(r"\b(MLD|DOD|NOD|SOS)\b", rot.get("title", ""), re.I)
    return m.group(1).upper() if m else ""


def set_rotation_details(raw, boss, gtype):
    """Write the boss and guild boss type into the rotation itself, so they travel with the file."""
    raw = raw.lstrip("\ufeff")
    if is_json_source(raw):
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if data is not None:
            if isinstance(data, list):
                data = {"turns": data}
            setup = data.setdefault("setup", {})
            setup["boss"], setup["type"] = boss, gtype
            return json.dumps(data, indent=2, ensure_ascii=False)
    lines = raw.splitlines()
    first_turn = next((i for i, l in enumerate(lines) if COMPACT_RE.match(l) or HEADER_RE.match(l)), len(lines))
    keep = [l for i, l in enumerate(lines)
            if not (i < first_turn and re.match(r"^\s*(boss|type|mode)\s*[:=]", l, re.I))]
    head = ([f"Boss: {boss}"] if boss else []) + ([f"Type: {gtype}"] if gtype else [])
    return "\n".join(head + keep)


def library_save(raw, name, replace=None):
    """Save rotation text under name. replace: an existing saved file this one takes over from."""
    path = library_path(name, raw)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(raw.lstrip("\ufeff").rstrip() + "\n")
    if replace and os.path.abspath(replace) != os.path.abspath(path) and os.path.exists(replace):
        os.remove(replace)
    return path


def library_entries():
    """Every saved rotation, newest first."""
    out = []
    d = library_dir()
    for n in os.listdir(d):
        p = os.path.join(d, n)
        if not os.path.isfile(p) or os.path.splitext(n)[1].lower() not in (".txt", ".json"):
            continue
        e = {"path": p, "name": os.path.splitext(n)[0], "mtime": os.path.getmtime(p),
             "title": "", "turns": 0, "boss": "", "type": "", "error": ""}
        try:
            rot = load_rotation(p)
            e["title"], e["turns"] = rot["title"], len(rot["turns"])
            e["boss"], e["type"] = rot_meta(rot, "Boss"), guess_guild_type(rot)
        except Exception as ex:
            e["error"] = str(ex).splitlines()[0]
        out.append(e)
    out.sort(key=lambda e: e["mtime"], reverse=True)
    return out


def reveal_in_file_manager(path):
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif IS_MAC:
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def load_cfg():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


# ----------------------------------------------------------------------------
# Updates (GitHub Releases)
# ----------------------------------------------------------------------------
def _ver_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


_SSL_CONTEXT = None


def _ssl_context():
    """Trusted certificates for secure downloads. The packaged app carries its own list (certifi):
    python.org's Python on a Mac doesn't use the system's, which breaks every https request."""
    global _SSL_CONTEXT
    if _SSL_CONTEXT is None:
        import ssl
        try:
            import certifi
            _SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            _SSL_CONTEXT = ssl.create_default_context()
    return _SSL_CONTEXT


def _http_get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": f"RotationTracker/{APP_VERSION}",
                                               "Accept": "application/vnd.github+json"})
    if url.startswith("https:"):
        return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_latest_release():
    """Returns {version, tag, notes, exe_url, page} for the newest release."""
    with _http_get(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest") as r:
        data = json.loads(r.read().decode("utf-8"))
    assets = {a.get("name", "").lower(): a["browser_download_url"] for a in data.get("assets", [])}
    kind = install_kind()
    want = {"mac-app": MAC_ASSET, "windows-folder": WIN_ZIP_ASSET}.get(kind, EXE_ASSET)
    tag = data.get("tag_name", "")
    return {"version": tag.lstrip("vV"), "tag": tag, "notes": (data.get("body") or "").strip(),
            "exe_url": assets.get(want.lower()), "zip_url": assets.get(WIN_ZIP_ASSET.lower()),
            "page": data.get("html_url", "")}


def is_frozen():
    """Running as the packaged app (PyInstaller or Nuitka), not as a .py script."""
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def install_kind():
    """How this copy is installed: 'mac-app', 'windows-folder' (the exe and its files in a folder),
    'windows-single' (one self-unpacking exe) or 'script' (running the .py)."""
    if not is_frozen():
        return "script"
    if IS_MAC:
        return "mac-app"
    if "__compiled__" in globals() and not hasattr(sys, "_MEIPASS"):
        return "windows-folder"
    return "windows-single"


def app_executable():
    """The app's own exe. Nuitka's sys.executable isn't the exe the user started (and for its
    single-file build it's a temporary copy), but sys.argv[0] is."""
    if "__compiled__" in globals():
        return os.path.abspath(sys.argv[0])
    return sys.executable


def mac_app_bundle():
    """Path of the running RotationTracker.app (…/X.app/Contents/MacOS/X), or None."""
    if not (IS_MAC and is_frozen()):
        return None
    p = os.path.abspath(sys.executable)
    for _ in range(3):
        p = os.path.dirname(p)
    return p if p.endswith(".app") else None


def _download(url, dest, progress=None):
    with _http_get(url, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)


def install_update_mac(release, progress=None):
    """Replace the whole RotationTracker.app with the one from the release zip."""
    import shutil
    import tempfile
    app = mac_app_bundle()
    if "/AppTranslocation/" in app:
        raise RuntimeError("macOS is running the app from a temporary location, so it can't update "
                           "itself.\n\nMove RotationTracker.app into your Applications folder, open it "
                           "from there, and try again.")
    if not release["exe_url"]:
        raise RuntimeError("This release has no Mac version attached yet.")
    parent = os.path.dirname(app)
    if not os.access(parent, os.W_OK):
        raise RuntimeError(f"The app doesn't have permission to replace itself in:\n{parent}")

    work = tempfile.mkdtemp(prefix=".rt-update-", dir=parent)   # same disk, so the swap is a rename
    try:
        zpath = os.path.join(work, MAC_ASSET)
        _download(release["exe_url"], zpath, progress)
        # ditto keeps the bundle's symlinks, permissions and code signature intact
        subprocess.run(["/usr/bin/ditto", "-x", "-k", zpath, work], check=True,
                       capture_output=True)
        new_app = next((os.path.join(work, n) for n in os.listdir(work) if n.endswith(".app")), None)
        if not new_app or not os.path.isfile(os.path.join(new_app, "Contents", "Info.plist")):
            raise RuntimeError("The downloaded file doesn't contain the app.")
        subprocess.run(["/usr/bin/xattr", "-dr", "com.apple.quarantine", new_app], capture_output=True)

        old = app + ".old"
        if os.path.exists(old):
            shutil.rmtree(old, ignore_errors=True)
        os.rename(app, old)          # the running app keeps working from its new name
        try:
            os.rename(new_app, app)
        except OSError:
            os.rename(old, app)      # put the original back
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return ["/usr/bin/open", "-n", app, "--args"]


def _extract_folder_release(url, work, progress=None):
    """Download the Windows zip into work and return the folder that holds RotationTracker.exe."""
    import zipfile
    zpath = os.path.join(work, WIN_ZIP_ASSET)
    _download(url, zpath, progress)
    out = os.path.join(work, "files")
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():                     # never write outside the folder
            target = os.path.normpath(os.path.join(out, name))
            if not target.startswith(os.path.normpath(out) + os.sep) and target != os.path.normpath(out):
                raise RuntimeError("The download has an unexpected layout.")
        z.extractall(out)
    os.remove(zpath)
    for root, _dirs, files in os.walk(out):
        if "RotationTracker.exe" in files:
            exe = os.path.join(root, "RotationTracker.exe")
            with open(exe, "rb") as f:
                if f.read(2) != b"MZ":
                    raise RuntimeError("The downloaded file doesn't look like a valid exe.")
            return root
    raise RuntimeError("The download doesn't contain RotationTracker.exe.")


def install_update_folder(release, progress=None):
    """Update a folder install in place. Windows lets running files be renamed (not overwritten), so
    each old file is renamed to *.rtold and the new one moved in; anything that fails is put back."""
    import shutil
    import tempfile
    if not release["exe_url"]:
        raise RuntimeError("This release has no Windows folder version attached yet.")
    app_dir = os.path.dirname(app_executable())
    work = tempfile.mkdtemp(prefix=".rt-update-", dir=app_dir)
    moved = []                                          # (dest, backup or None)
    try:
        new_root = _extract_folder_release(release["exe_url"], work, progress)
        for root, _dirs, files in os.walk(new_root):
            for name in files:
                src = os.path.join(root, name)
                dest = os.path.join(app_dir, os.path.relpath(src, new_root))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                backup = None
                if os.path.exists(dest):
                    backup = dest + ".rtold"
                    if os.path.exists(backup):
                        os.remove(backup)
                    os.replace(dest, backup)
                moved.append((dest, backup))
                os.replace(src, dest)
    except Exception:
        for dest, backup in reversed(moved):            # put everything back
            try:
                if backup:
                    os.replace(backup, dest)              # the old file over the new one
                elif os.path.exists(dest):
                    os.remove(dest)                       # a file the old version didn't have
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return [app_executable()]


def migrate_to_folder(release, progress=None):
    """One-time move from the single-file exe to the folder version, next to the current exe.
    Returns (command to start the new version, folder it's in)."""
    import shutil
    import tempfile
    if not release.get("zip_url"):
        raise RuntimeError("This release has no Windows folder version attached yet.")
    here = os.path.dirname(app_executable())
    target = os.path.join(here, "RotationTracker")
    n = 2
    while os.path.exists(target) and not os.path.isfile(os.path.join(target, "RotationTracker.exe")):
        target = os.path.join(here, f"RotationTracker {n}")
        n += 1
    work = tempfile.mkdtemp(prefix=".rt-update-", dir=here)
    try:
        new_root = _extract_folder_release(release["zip_url"], work, progress)
        if os.path.exists(target):
            shutil.rmtree(target)                       # an earlier move that didn't finish
        shutil.move(new_root, target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    old = app_executable()
    try:                                                # the running exe can be renamed, then removed later
        if os.path.exists(old + ".old"):
            os.remove(old + ".old")
        os.replace(old, old + ".old")
    except OSError:
        pass
    return [os.path.join(target, "RotationTracker.exe")], target


def install_update(release, progress=None):
    """Download the new version next to the current one and swap it in.
    Returns the command that starts the new version."""
    if mac_app_bundle():
        return install_update_mac(release, progress)
    if install_kind() == "windows-folder":
        return install_update_folder(release, progress)
    if is_frozen():
        target = app_executable()
        url = release["exe_url"]
        if not url:
            raise RuntimeError("This release has no RotationTracker.exe attached yet.")
    else:
        target = os.path.abspath(__file__)
        url = f"https://raw.githubusercontent.com/{GITHUB_REPO}/{release['tag']}/rotation_tracker.py"

    tmp = target + ".new"
    try:
        _download(url, tmp, progress)
    except Exception:
        try:
            os.remove(tmp)          # don't leave half a download behind
        except OSError:
            pass
        raise

    # Sanity-check the download before replacing anything
    with open(tmp, "rb") as f:
        head = f.read()
    if is_frozen():
        if not head.startswith(b"MZ") or len(head) < 1_000_000:
            os.remove(tmp)
            raise RuntimeError("The downloaded file doesn't look like a valid exe.")
    else:
        compile(head.decode("utf-8"), target, "exec")

    # A running exe can't be overwritten on Windows, but it can be renamed.
    old = target + ".old"
    try:
        if os.path.exists(old):
            os.remove(old)
    except OSError:
        pass
    os.replace(target, old)
    os.replace(tmp, target)
    return [target] if is_frozen() else [sys.executable, target]


def blocked_by_antivirus(err):
    """Windows Security quarantining the download shows up as these errors."""
    if not isinstance(err, OSError):
        return False
    text = str(err).lower()
    return (getattr(err, "winerror", None) in (225, 226) or "virus" in text
            or (sys.platform == "win32" and err.errno in (2, 13, 22)
                and any(k in text for k in (".new", ".rtold", ".rt-update-"))))


def cleanup_old_version():
    app = mac_app_bundle()
    if app:
        import shutil
        if os.path.isdir(app + ".old"):
            shutil.rmtree(app + ".old", ignore_errors=True)
        return
    if install_kind() == "windows-folder":
        import shutil
        app_dir = os.path.dirname(app_executable())
        for root, dirs, files in os.walk(app_dir):
            for d in [d for d in dirs if d.startswith(".rt-update-")]:
                shutil.rmtree(os.path.join(root, d), ignore_errors=True)
            for f in files:
                if f.endswith(".rtold"):
                    try:
                        os.remove(os.path.join(root, f))
                    except OSError:
                        pass
        # the single-file exe this folder was moved from
        try:
            old = os.path.join(os.path.dirname(app_dir), "RotationTracker.exe.old")
            if os.path.isfile(old):
                os.remove(old)
        except OSError:
            pass
        return
    path = (app_executable() if is_frozen() else os.path.abspath(__file__)) + ".old"
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


# ----------------------------------------------------------------------------
# Global hotkeys: flip turns while another window (the game) is active.
# A hotkey is stored as text like "Ctrl+Alt+Right" (Alt is Option on a Mac).
# ----------------------------------------------------------------------------
HOTKEY_ACTIONS = (("next", "Next turn"), ("prev", "Previous turn"), ("restart", "Restart (first turn)"))
HOTKEY_DEFAULTS = {"enabled": False, "next": "Ctrl+Alt+Right", "prev": "Ctrl+Alt+Left", "restart": ""}
MOD_ORDER = ("Ctrl", "Alt", "Shift", "Cmd")

# key name -> (Windows virtual-key code, Mac virtual keycode)
HOTKEY_KEYS = {}
for _i, _c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    HOTKEY_KEYS[_c] = (0x41 + _i, None)
for _c, _mac in zip("ASDFHGZXCVBQWERYTOUIPLJKNM",
                    (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0B, 0x0C, 0x0D, 0x0E,
                     0x0F, 0x10, 0x11, 0x1F, 0x20, 0x22, 0x23, 0x25, 0x26, 0x28, 0x2D, 0x2E)):
    HOTKEY_KEYS[_c] = (HOTKEY_KEYS[_c][0], _mac)
for _d, _mac in zip("0123456789", (0x1D, 0x12, 0x13, 0x14, 0x15, 0x17, 0x16, 0x1A, 0x1C, 0x19)):
    HOTKEY_KEYS[_d] = (0x30 + int(_d), _mac)
_MAC_F = {1: 0x7A, 2: 0x78, 3: 0x63, 4: 0x76, 5: 0x60, 6: 0x61, 7: 0x62, 8: 0x64, 9: 0x65, 10: 0x6D,
          11: 0x67, 12: 0x6F, 13: 0x69, 14: 0x6B, 15: 0x71, 16: 0x6A, 17: 0x40, 18: 0x4F, 19: 0x50, 20: 0x5A}
for _n in range(1, 25):
    HOTKEY_KEYS[f"F{_n}"] = (0x6F + _n, _MAC_F.get(_n))
HOTKEY_KEYS.update({
    "Left": (0x25, 0x7B), "Up": (0x26, 0x7E), "Right": (0x27, 0x7C), "Down": (0x28, 0x7D),
    "PageUp": (0x21, 0x74), "PageDown": (0x22, 0x79), "Home": (0x24, 0x73), "End": (0x23, 0x77),
    "Insert": (0x2D, 0x72), "Delete": (0x2E, 0x75), "Space": (0x20, 0x31), "Pause": (0x13, None),
    "NumPlus": (0x6B, 0x45), "NumMinus": (0x6D, 0x4E), "NumMultiply": (0x6A, 0x43), "NumDivide": (0x6F, 0x4B),
})
for _i, _mac in enumerate((0x52, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5B, 0x5C)):
    HOTKEY_KEYS[f"Num{_i}"] = (0x60 + _i, _mac)
_KEY_PRETTY = {"Left": "\u2190", "Right": "\u2192", "Up": "\u2191", "Down": "\u2193", "PageUp": "Page Up",
               "PageDown": "Page Down", "NumPlus": "Num +", "NumMinus": "Num \u2212", "NumMultiply": "Num *",
               "NumDivide": "Num /"}
# Tk key names -> our key names
_TK_KEYS = {"Prior": "PageUp", "Next": "PageDown", "space": "Space", "KP_Add": "NumPlus",
            "KP_Subtract": "NumMinus", "KP_Multiply": "NumMultiply", "KP_Divide": "NumDivide"}
_TK_MODS = {"Control_L": "Ctrl", "Control_R": "Ctrl", "Alt_L": "Alt", "Alt_R": "Alt", "Option_L": "Alt",
            "Option_R": "Alt", "Shift_L": "Shift", "Shift_R": "Shift", "Meta_L": "Cmd", "Meta_R": "Cmd",
            "Command_L": "Cmd", "Command_R": "Cmd", "Super_L": "Win", "Super_R": "Win", "Win_L": "Win",
            "Win_R": "Win", "ISO_Level3_Shift": "Alt"}


def parse_hotkey(text):
    """'Ctrl+Alt+Right' -> ({'Ctrl','Alt'}, 'Right'), or (set(), '') if empty/invalid."""
    parts = [p.strip() for p in str(text or "").split("+") if p.strip()]
    if not parts:
        return set(), ""
    mods = {p for p in parts[:-1] if p in MOD_ORDER}
    key = parts[-1]
    return (mods, key) if key in HOTKEY_KEYS else (set(), "")


def format_hotkey(mods, key):
    return "+".join([m for m in MOD_ORDER if m in mods] + [key]) if key else ""


def pretty_hotkey(text):
    mods, key = parse_hotkey(text)
    if not key:
        return "Not set"
    names = {"Ctrl": "Control", "Alt": "Option", "Cmd": "\u2318"} if IS_MAC else {}
    return " + ".join([names.get(m, m) for m in MOD_ORDER if m in mods] + [_KEY_PRETTY.get(key, key)])


def hotkey_from_tk(keysym, keycode, mods):
    """Turn a key pressed in the app into a hotkey name, or (None, reason)."""
    if sys.platform == "win32" and 0x60 <= keycode <= 0x6F:      # numpad on Windows
        num = {0x6A: "NumMultiply", 0x6B: "NumPlus", 0x6D: "NumMinus", 0x6F: "NumDivide"}
        key = num.get(keycode) or (f"Num{keycode - 0x60}" if keycode <= 0x69 else None)
    elif keysym.startswith("KP_") and keysym[3:].isdigit():
        key = "Num" + keysym[3:]
    elif len(keysym) == 1 and keysym.isalnum():
        key = keysym.upper()
    else:
        key = _TK_KEYS.get(keysym, keysym)
    if key not in HOTKEY_KEYS:
        return None, "That key can't be used as a hotkey. Try a letter, number, F-key or arrow."
    if "Win" in mods:
        return None, "The Windows key is reserved by Windows. Use Ctrl, Alt or Shift."
    if not (mods - {"Shift"}) and (len(key) == 1 or key in ("Space",)):
        return None, "Add Ctrl or Alt, so you can still type that key in the game and other apps."
    return format_hotkey(mods, key), ""


class _WindowsHotkeys:
    """RegisterHotKey on a background thread with its own message loop."""
    WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
    MODS = {"Alt": 0x1, "Ctrl": 0x2, "Shift": 0x4}
    MOD_NOREPEAT = 0x4000

    def __init__(self, fire):
        import ctypes
        from ctypes import wintypes
        self.ctypes, self.wintypes = ctypes, wintypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.fire = fire
        self.thread = None
        self.thread_id = None

    def start(self, keys):
        """keys: {action: 'Ctrl+Alt+Right'} -> {action: error message} for keys that failed."""
        self.stop()
        errors, ready = {}, threading.Event()
        actions = list(keys)

        def run():
            ctypes, wintypes, user32 = self.ctypes, self.wintypes, self.user32
            self.thread_id = self.kernel32.GetCurrentThreadId()
            ok = []
            for i, action in enumerate(actions, start=1):
                mods, key = parse_hotkey(keys[action])
                flags = sum(self.MODS[m] for m in mods if m in self.MODS) | self.MOD_NOREPEAT
                if user32.RegisterHotKey(None, i, flags, HOTKEY_KEYS[key][0]):
                    ok.append(i)
                else:
                    err = ctypes.get_last_error()
                    errors[action] = ("another app is already using this key" if err == 1409
                                      else f"Windows wouldn't register it (error {err})")
            ready.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == self.WM_HOTKEY and 1 <= msg.wParam <= len(actions):
                    self.fire(actions[msg.wParam - 1])
            for i in ok:
                user32.UnregisterHotKey(None, i)

        self.thread = threading.Thread(target=run, daemon=True, name="hotkeys")
        self.thread.start()
        ready.wait(2)
        return errors

    def stop(self):
        if self.thread and self.thread.is_alive() and self.thread_id:
            self.user32.PostThreadMessageW(self.thread_id, self.WM_QUIT, 0, 0)
            self.thread.join(1)
        self.thread = self.thread_id = None


class _MacHotkeys:
    """A listen-only Quartz event tap. It needs the Input Monitoring permission; the key still
    reaches the active app. (Carbon RegisterEventHotKey doesn't fire inside a Tk app.)"""
    MODS = {"Ctrl": 0x40000, "Alt": 0x80000, "Shift": 0x20000, "Cmd": 0x100000}
    MOD_MASK = 0x40000 | 0x80000 | 0x20000 | 0x100000
    SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"

    def __init__(self, fire):
        import ctypes
        self.ctypes, self.fire = ctypes, fire
        cg = self.cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        cf = self.cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        self.TAPCB = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                                      ctypes.c_void_p)
        cg.CGEventTapCreate.restype = ctypes.c_void_p
        cg.CGEventTapCreate.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint64,
                                        self.TAPCB, ctypes.c_void_p]
        cg.CGEventTapEnable.argtypes = [ctypes.c_void_p, ctypes.c_bool]
        cg.CGEventGetIntegerValueField.restype = ctypes.c_int64
        cg.CGEventGetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        cg.CGEventGetFlags.restype = ctypes.c_uint64
        cg.CGEventGetFlags.argtypes = [ctypes.c_void_p]
        for fn in ("CGPreflightListenEventAccess", "CGRequestListenEventAccess"):
            if hasattr(cg, fn):
                getattr(cg, fn).restype = ctypes.c_bool
        cf.CFMachPortCreateRunLoopSource.restype = ctypes.c_void_p
        cf.CFMachPortCreateRunLoopSource.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long]
        cf.CFRunLoopGetMain.restype = ctypes.c_void_p
        cf.CFRunLoopAddSource.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        self.common_modes = ctypes.c_void_p.in_dll(cf, "kCFRunLoopCommonModes")
        self._cb = self.TAPCB(self._on_event)       # keep a reference so it isn't freed
        self.tap = None
        self.keys = {}                              # (keycode, modifier flags) -> action
        self.asked = False

    def _on_event(self, proxy, etype, event, data):
        try:
            if etype in (0xFFFFFFFE, 0xFFFFFFFF):   # macOS paused the tap (timeout): turn it back on
                if self.tap:
                    self.cg.CGEventTapEnable(self.tap, True)
            elif etype == 10 and self.keys:         # key down
                if not self.cg.CGEventGetIntegerValueField(event, 8):        # not a key repeat
                    code = self.cg.CGEventGetIntegerValueField(event, 9)
                    flags = self.cg.CGEventGetFlags(event) & self.MOD_MASK
                    action = self.keys.get((code, flags))
                    if action:
                        self.fire(action)
        except Exception:
            pass
        return event

    def start(self, keys):
        self.keys = {}
        errors = {}
        for action, text in keys.items():
            mods, key = parse_hotkey(text)
            code = HOTKEY_KEYS[key][1]
            if code is None:
                errors[action] = "this key isn't available on a Mac"
                continue
            self.keys[(code, sum(self.MODS[m] for m in mods if m in self.MODS))] = action
        if not self.keys:
            return errors
        if not self.tap:
            self.tap = self.cg.CGEventTapCreate(1, 0, 1, 1 << 10, self._cb, None)   # session, listen-only
            if self.tap:
                src = self.cf.CFMachPortCreateRunLoopSource(None, self.tap, 0)
                self.cf.CFRunLoopAddSource(self.cf.CFRunLoopGetMain(), src, self.common_modes)
        if not self.tap:
            if not self.asked and hasattr(self.cg, "CGRequestListenEventAccess"):
                self.asked = True
                self.cg.CGRequestListenEventAccess()                 # shows macOS's permission prompt
            for action in keys:
                errors.setdefault(action, "PERMISSION")
            self.keys = {}
            return errors
        self.cg.CGEventTapEnable(self.tap, True)
        return errors

    def stop(self):
        self.keys = {}
        if self.tap:
            self.cg.CGEventTapEnable(self.tap, False)


class GlobalHotkeys:
    """Hotkeys that work while another app is active. fire(action) may be called from any thread."""

    def __init__(self, fire):
        self.backend, self.unavailable = None, ""
        try:
            if sys.platform == "win32":
                self.backend = _WindowsHotkeys(fire)
            elif IS_MAC:
                self.backend = _MacHotkeys(fire)
            else:
                self.unavailable = "Global hotkeys are available on Windows and Mac."
        except Exception as ex:
            self.unavailable = f"Global hotkeys couldn't start on this computer ({ex})."

    def apply(self, keys):
        """keys: {action: hotkey text}. Returns {action: error}."""
        if not self.backend:
            return {}
        keys = {a: k for a, k in keys.items() if parse_hotkey(k)[1]}
        if not keys:
            self.backend.stop()
            return {}
        return self.backend.start(keys)

    def stop(self):
        if self.backend:
            self.backend.stop()


# ----------------------------------------------------------------------------
# Tools tab: web calculators shown inside the app
# ----------------------------------------------------------------------------
TOOLS = [
    ("defense", "Defense Calculator", "https://lufel.net/en/defense-calc/"),
    ("critical", "Critical Calculator", "https://lufel.net/en/critical-calc/"),
    ("rotmaker", "Rotation Maker", "https://p5x-rotations.com/vfrp/"),
]
TOOL_CREDITS = {"defense": "Calculators by LufelNet (lufel.net)",
                "critical": "Calculators by LufelNet (lufel.net)",
                "rotmaker": "Rotation Maker by Koduck (p5x-rotations.com)"}
TOOLS_CREDIT = TOOL_CREDITS["defense"]
WEBVIEW_EMBEDS = sys.platform == "win32"       # on Windows the page sits inside the tab

# Optional ad blocking for the Tools tab (off by default: the ads pay for LufelNet's free site)
AD_HOSTS = ["doubleclick.net", "googlesyndication.com", "googleadservices.com", "adservice.google.com",
            "adtrafficquality.google", "googletagservices.com", "fundingchoicesmessages.google.com",
            "amazon-adsystem.com", "adnxs.com", "taboola.com", "outbrain.com", "criteo.com", "criteo.net",
            "pubmatic.com", "rubiconproject.com", "openx.net", "casalemedia.com", "3lift.com",
            "sharethrough.com", "smartadserver.com", "yieldmo.com", "moatads.com", "adsrvr.org", "media.net"]
AD_CSS = ("ins.adsbygoogle, .adsbygoogle, iframe[src*='doubleclick'], iframe[src*='googlesyndication'], "
          "iframe[id^='google_ads_iframe'], div[id^='google_ads_iframe'], [id^='div-gpt-ad'], [data-ad-slot], "
          "[data-google-query-id] { display: none !important; }")


def self_command():
    """Command that starts this app again (the exe, or python + this script)."""
    return [app_executable()] if is_frozen() else [sys.executable, os.path.abspath(__file__)]


def run_webview(url, parent, title):
    """Companion mode: show one web page. On Windows, parent is the Tools tab's window handle and the
    page is placed inside it; elsewhere it opens as the app's own window."""
    import webview   # pywebview: Edge WebView2 on Windows, WebKit on a Mac
    parent = int(parent or 0)
    marker = f"RTWEB-{os.getpid()}"
    win = webview.create_window(marker if parent else title, url, width=1000, height=760,
                                frameless=bool(parent), easy_drag=False, background_color="#16181d",
                                on_top=(not parent and os.environ.get("RT_ON_TOP") == "1"))

    def embed():
        if not parent or sys.platform != "win32":
            return
        import ctypes
        import time
        from ctypes import wintypes
        u = ctypes.windll.user32
        u.FindWindowW.restype = wintypes.HWND
        hwnd = None
        for _ in range(200):                    # wait for the page window to exist
            hwnd = u.FindWindowW(None, marker)
            if hwnd:
                break
            time.sleep(0.05)
        if not hwnd:
            return
        GWL_STYLE, WS_CHILD, WS_VISIBLE = -16, 0x40000000, 0x10000000
        WS_POPUP, WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x80000000, 0x00C00000, 0x00040000, 0x00080000
        style = u.GetWindowLongW(hwnd, GWL_STYLE)
        style = (style & ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU)) | WS_CHILD | WS_VISIBLE
        u.SetWindowLongW(hwnd, GWL_STYLE, ctypes.c_long(style & 0xFFFFFFFF).value)
        u.SetParent(hwnd, parent)
        u.SetWindowTextW(hwnd, title)
        rect, last = wintypes.RECT(), None
        while u.IsWindow(parent):               # follow the tab's size; close when the app closes
            u.GetClientRect(parent, ctypes.byref(rect))
            size = (rect.right, rect.bottom)
            if size != last:
                u.MoveWindow(hwnd, 0, 0, size[0], size[1], True)
                last = size
            time.sleep(0.15)
        win.destroy()

    block = os.environ.get("RT_BLOCK_ADS") == "1"
    diag_path = os.environ.get("RT_WEB_DIAG")

    def diag_note(text):
        if diag_path:
            try:
                with open(diag_path, "a", encoding="utf-8") as f:
                    f.write(f"[{os.getpid()} block_ads={block}] {text}\n")
            except OSError:
                pass

    diag_note("started")
    if diag_path and sys.platform == "win32":
        # find out exactly what fails if pywebview can't load its Windows parts
        import traceback
        for mod in ("clr_loader", "pythonnet", "clr", "webview.platforms.winforms"):
            try:
                __import__(mod)
                diag_note(f"import {mod}: ok")
            except BaseException:
                diag_note(f"import {mod}: FAILED\n" + traceback.format_exc())
    if block and sys.platform == "win32":
        diag_note("windows ad blocker: " + _windows_block_ads())

    def after_load():
        diag_note("page loaded")
        if block:
            try:
                win.load_css(AD_CSS)                    # hide the empty ad boxes
            except Exception:
                pass
        diag = os.environ.get("RT_WEB_DIAG")
        if diag:                                        # used by the release tests
            import threading as _t
            import time as _time

            def report():
                _time.sleep(12)
                js = ("(function(){var hosts=" + json.dumps(AD_HOSTS) + ";"
                      "var res=performance.getEntriesByType('resource').map(function(e){return e.name;});"
                      "var ents=performance.getEntriesByType('resource').filter(function(e){return hosts.some(function(h){return e.name.indexOf(h)>=0;});});"
                      "var by={};ents.forEach(function(e){var h=e.name.split('/')[2];var k=h+' status='+(e.responseStatus||0)+(e.transferSize>0?' got-data':' no-data');by[k]=(by[k]||0)+1;});"
                      "var ads=ents.map(function(e){return e.name;});"
                      "var slots=[].slice.call(document.querySelectorAll('ins.adsbygoogle,iframe[id^=google_ads]'));"
                      "var shown=slots.filter(function(e){return e.offsetHeight>0;}).length;"
                      "return JSON.stringify({adScriptLoaded: !!(window.adsbygoogle && window.adsbygoogle.loaded),"
                      "adRequests: ads.length, adSlots: slots.length, adSlotsShown: shown,"
                      "title: document.title, detail: by});})()")
                try:
                    out = win.evaluate_js(js)
                except Exception as ex:
                    out = f"error {type(ex).__name__}: {ex}"
                diag_note(f"result {out}")
            _t.Thread(target=report, daemon=True).start()

    win.events.loaded += after_load

    def start_func():
        if block and IS_MAC:
            _mac_block_ads(win)
        embed()

    webview.start(start_func, private_mode=False,
                  storage_path=os.path.join(data_dir(), "web-noads" if block else "web"))


def _windows_block_ads():
    """Edge WebView2: answer requests to ad networks with an empty 'blocked' reply."""
    try:
        import webview.platforms.winforms  # noqa: F401  (loads Edge WebView2 support)
        from webview.platforms import edgechromium as ec
    except Exception as ex:
        return f"unavailable ({ex})"
    original = ec.EdgeChrome.on_web_resource_request

    def on_request(self, sender, args):
        try:
            host = str(args.Request.Uri).split("/")[2].split(":")[0].lower()
            if any(host == h or host.endswith("." + h) for h in AD_HOSTS):
                args.Response = sender.Environment.CreateWebResourceResponse(None, 403, "Blocked", "")
                return None
        except Exception:
            pass
        return original(self, sender, args)

    ec.EdgeChrome.on_web_resource_request = on_request
    return "on"


def _mac_block_ads(win):
    """Safari-style content blocker on the Mac page view."""
    try:
        from PyObjCTools import AppHelper
        import WebKit
        from webview.platforms.cocoa import BrowserView
    except Exception:
        return
    rules = json.dumps(
        [{"trigger": {"url-filter": r"^https?://([^/]+\.)?" + h.replace(".", r"\.") + r"[:/]"},
            "action": {"type": "block"}} for h in AD_HOSTS]
        + [{"trigger": {"url-filter": ".*"}, "action": {"type": "css-display-none",
                                                         "selector": AD_CSS.split("{")[0].strip()}}])

    def install():
        view = BrowserView.instances.get(win.uid)
        if not view:
            AppHelper.callLater(0.2, install)
            return

        def done(rule_list, error):
            if rule_list is not None:
                view.webview.configuration().userContentController().addContentRuleList_(rule_list)
                view.webview.reload()

        WebKit.WKContentRuleListStore.defaultStore() \
            .compileContentRuleListForIdentifier_encodedContentRuleList_completionHandler_(
                "rotationtracker-ads", rules, done)

    AppHelper.callAfter(install)


class FlatButton(tk.Label):
    """A colored button. macOS ignores colors on regular buttons, so draw our own there."""

    def __init__(self, parent, text, command, bg, fg, activebackground, activeforeground,
                 font, padx, pady):
        super().__init__(parent, text=text, bg=bg, fg=fg, font=font, padx=padx, pady=pady,
                         cursor="pointinghand" if IS_MAC else "hand2",
                         disabledforeground="#6b7280")
        self._command = command
        self._colors = (bg, fg, activebackground, activeforeground)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Leave>", lambda e: self._paint(False))

    def _enabled(self):
        return str(self.cget("state")) != "disabled"

    def _paint(self, down):
        bg, fg, abg, afg = self._colors
        super().configure(bg=abg if down else bg, fg=afg if down else fg)

    def _press(self, e):
        if self._enabled():
            self._paint(True)

    def _release(self, e):
        self._paint(False)
        inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        if self._enabled() and inside and self._command:
            self._command()

    def configure(self, cnf=None, **kw):
        if "command" in kw:
            self._command = kw.pop("command")
        return super().configure(cnf, **kw)

    config = configure


# ----------------------------------------------------------------------------
# GUI
# ----------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self, start_file=None):
        super().__init__()
        self.title(APP_NAME)
        self.configure(bg=BG)
        self.cfg = load_cfg()
        self.geometry(self.cfg.get("geometry", "600x720"))
        self.minsize(420, 420)
        self.scale = float(self.cfg.get("scale", 1.0))
        self.rot = None
        self.path = None
        self.idx = 0
        self.char_colors = {}
        self.wrap_labels = []
        self.on_top = tk.BooleanVar(value=bool(self.cfg.get("on_top", False)))
        self.attributes("-topmost", self.on_top.get())

        self._hotkey_queue = []
        self.hotkeys = GlobalHotkeys(self._hotkey_queue.append)   # list.append is thread-safe
        self._style()
        self._build()
        self._bind_keys()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.apply_hotkeys()
        self._poll_hotkeys()
        target = start_file or self.cfg.get("last_file")
        if target and os.path.exists(target):
            self.open_file(target, resume=True)
        else:
            self.render()

        # Remove the previous version left behind by an update, then look for a new one
        cleanup_old_version()
        self.after(4000, cleanup_old_version)
        if self.cfg.get("auto_update_check", True):
            self.after(1500, lambda: self.check_updates(manual=False))

    # ---- fonts ----
    def f(self, size, weight="normal", slant="roman"):
        return (UI_FONT, max(7, int(round(size * self.scale * FONT_BASE))), weight, slant)

    def _scrollbar(self, parent, command):
        if IS_MAC:   # the native Mac scrollbar ignores colors
            return ttk.Scrollbar(parent, orient="vertical", command=command, style="Dark.Vertical.TScrollbar")
        return tk.Scrollbar(parent, orient="vertical", command=command)

    def _style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("TCombobox", fieldbackground=PANEL, background=PANEL,
                     foreground=FG, arrowcolor=FG)
        st.map("TCombobox", fieldbackground=[("readonly", PANEL)],
               foreground=[("readonly", FG)])
        st.configure("Dark.Vertical.TScrollbar", background=CARD, troughcolor=BG, bordercolor=BG,
                     arrowcolor=MUTED, lightcolor=CARD, darkcolor=CARD)
        st.map("Dark.Vertical.TScrollbar", background=[("active", "#3a3f4b")])
        st.configure("Dark.TNotebook", background=BG, borderwidth=0, tabmargins=(10, 8, 10, 0))
        st.configure("Dark.TNotebook.Tab", background=PANEL, foreground=MUTED, borderwidth=0,
                     padding=(12, 5), font=self.f(10, "bold"), lightcolor=PANEL, bordercolor=BG)
        st.map("Dark.TNotebook.Tab", background=[("selected", CARD), ("active", "#2f3440")],
               foreground=[("selected", FG)], lightcolor=[("selected", ACCENT)])
        st.configure("Dark.Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                     rowheight=int(28 * self.scale * FONT_BASE), borderwidth=0, font=self.f(11))
        st.map("Dark.Treeview", background=[("selected", ACCENT)], foreground=[("selected", "white")])
        st.configure("Dark.Treeview.Heading", background=CARD, foreground=MUTED, borderwidth=0,
                     font=self.f(10, "bold"), relief="flat")
        st.map("Dark.Treeview.Heading", background=[("active", "#3a3f4b")])
        self.option_add("*TCombobox*Listbox.background", PANEL)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

    def _btn(self, parent, text, cmd, bg=PANEL, fg=FG, size=10, bold=False, padx=10, pady=4):
        if IS_MAC or os.environ.get("RT_FLAT_BUTTONS"):
            return FlatButton(parent, text, cmd, bg, fg, ACCENT, "white",
                              self.f(size, "bold" if bold else "normal"), padx, pady)
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                      activebackground=ACCENT, activeforeground="white",
                      relief="flat", bd=0, cursor="hand2",
                      font=self.f(size, "bold" if bold else "normal"),
                      padx=padx, pady=pady)
        return b

    def _build(self):
        # Tabs: Tracker | Paste | Saved
        self.nb = ttk.Notebook(self, style="Dark.TNotebook")
        self.nb.pack(fill="both", expand=True)
        self.tracker = tk.Frame(self.nb, bg=BG)
        self.paste_tab = tk.Frame(self.nb, bg=BG)
        self.saved_tab = tk.Frame(self.nb, bg=BG)
        self.settings_tab = tk.Frame(self.nb, bg=BG)
        self.tools_tab = tk.Frame(self.nb, bg=BG)
        self.nb.add(self.tracker, text="  Tracker  ")
        self.nb.add(self.paste_tab, text="  Paste  ")
        self.nb.add(self.saved_tab, text="  Saved  ")
        self.nb.add(self.tools_tab, text="  Tools  ")
        self.nb.add(self.settings_tab, text="  Settings  ")
        self.nb.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        root = self.tracker

        # Toolbar
        self.toolbar = tk.Frame(root, bg=BG)
        self.toolbar.pack(fill="x", padx=10, pady=(10, 4))
        self._btn(self.toolbar, "Open\u2026", self.choose_file).pack(side="left")
        self._btn(self.toolbar, "Team", self.show_team).pack(side="left", padx=(6, 0))
        self._btn(self.toolbar, "Info", self.show_info).pack(side="left", padx=(6, 0))
        self._btn(self.toolbar, "Restart", self.restart).pack(side="left", padx=(6, 0))
        self._btn(self.toolbar, "Updates", lambda: self.check_updates(manual=True)).pack(
            side="left", padx=(6, 0))
        tk.Checkbutton(self.toolbar, text="On top", variable=self.on_top,
                       command=self.toggle_top, bg=BG, fg=FG, selectcolor=PANEL,
                       activebackground=BG, activeforeground=FG,
                       font=self.f(10)).pack(side="right")
        self._btn(self.toolbar, "A+", lambda: self.zoom(0.1)).pack(side="right", padx=(0, 8))
        self._btn(self.toolbar, "A\u2212", lambda: self.zoom(-0.1)).pack(side="right", padx=(0, 4))

        # Header
        self.header = tk.Frame(root, bg=BG)
        self.header.pack(fill="x", padx=12)
        self.title_lbl = tk.Label(self.header, bg=BG, fg=MUTED, anchor="w", justify="left")
        self.title_lbl.pack(fill="x")

        # Turn row
        self.turn_row = tk.Frame(root, bg=BG)
        self.turn_row.pack(fill="x", padx=12, pady=(6, 0))
        self.turn_lbl = tk.Label(self.turn_row, bg=BG, fg=FG, anchor="w")
        self.turn_lbl.pack(side="left")
        self.progress_lbl = tk.Label(self.turn_row, bg=BG, fg=MUTED)
        self.progress_lbl.pack(side="left", padx=(10, 0), pady=(8, 0))
        self.jump = ttk.Combobox(self.turn_row, state="readonly", width=18)
        self.jump.pack(side="right", pady=(6, 0))
        self.jump.bind("<<ComboboxSelected>>", lambda e: self.go(self.jump.current()))

        self.bar = tk.Canvas(root, height=6, bg=PANEL, highlightthickness=0)
        self.bar.pack(fill="x", padx=12, pady=(6, 4))

        self.note_lbl = tk.Label(root, bg=BG, fg=NOTE_FG, anchor="w", justify="left")
        self.note_lbl.pack(fill="x", padx=12)

        # Bottom nav (packed before the list so it stays visible)
        self.nav = tk.Frame(root, bg=BG)
        self.nav.pack(side="bottom", fill="x", padx=10, pady=10)
        self.prev_btn = self._btn(self.nav, "\u25c0  Prev", self.prev, size=13, pady=10)
        self.prev_btn.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.next_btn = self._btn(self.nav, "Next turn  \u25b6", self.next, bg=ACCENT,
                                  fg="white", size=13, bold=True, pady=10)
        self.next_btn.pack(side="left", fill="x", expand=True, padx=(5, 0))

        # Scrollable actions list
        wrap = tk.Frame(root, bg=BG)
        wrap.pack(fill="both", expand=True, padx=10, pady=(6, 0))
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        self.vsb = self._scrollbar(wrap, self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.list_frame = tk.Frame(self.canvas, bg=BG)
        self.list_win = self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.list_frame.bind("<Configure>",
                             lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.bind_all("<MouseWheel>", self._on_wheel)
        self.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        self.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))

        self.bind("<Configure>", self._on_window_resize)

        self._build_paste_tab()
        self._build_saved_tab()
        self._build_settings_tab()
        self._build_tools_tab()

    def _on_tracker(self):
        try:
            return self.nb.select() == str(self.tracker)
        except tk.TclError:
            return True

    def _tracker_key(self, fn):
        """Shortcut that only works on the Tracker tab, and never while typing."""
        def handler(e):
            if isinstance(e.widget, (tk.Text, tk.Entry, ttk.Entry, ttk.Treeview)):
                return None
            # Ctrl/Alt/Cmd + a key is a hotkey (handled by the hotkey code), not these plain shortcuts
            try:
                st = int(e.state)
            except (TypeError, ValueError):
                st = 0
            if st & (0x4 | (0x20000 if sys.platform == "win32" else 0x8 | (0x10 if IS_MAC else 0))):
                return None
            if not self._on_tracker() or getattr(self, "_capturing", None):
                return None
            fn()
            return None
        return handler

    def _bind_keys(self):
        for k in ("<Right>", "<space>", "<Return>", "<Next>", "<d>", "<D>"):
            self.bind(k, self._tracker_key(self.next))
        for k in ("<Left>", "<BackSpace>", "<Prior>", "<a>", "<A>"):
            self.bind(k, self._tracker_key(self.prev))
        self.bind("<Home>", self._tracker_key(lambda: self.go(0)))
        self.bind("<End>", self._tracker_key(
            lambda: self.go(len(self.rot["turns"]) - 1) if self.rot else None))
        self.bind(f"<{MOD}-o>", lambda e: self.choose_file())
        self.bind("<t>", self._tracker_key(self.show_team))
        self.bind("<T>", self._tracker_key(self.show_team))
        self.bind(f"<{MOD}-plus>", lambda e: self.zoom(0.1))
        self.bind(f"<{MOD}-equal>", lambda e: self.zoom(0.1))
        self.bind(f"<{MOD}-minus>", lambda e: self.zoom(-0.1))
        self.bind(f"<{MOD}-s>", lambda e: self.paste_save() if self.nb.select() == str(self.paste_tab)
                  else self.save_current())

    def _on_wheel(self, e):
        if not self._on_tracker():
            return
        self.canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")

    def _on_tab_changed(self, e=None):
        sel = self.nb.select()
        if sel == str(self.saved_tab):
            self.refresh_saved()
        elif sel == str(self.paste_tab):
            self.paste_text.focus_set()
        elif sel == str(self.tools_tab):
            self._tools_shown()
        elif sel == str(self.tracker):
            self.focus_set()

    # ---- Paste tab ----
    def _text_box(self, parent):
        frame = tk.Frame(parent, bg=PANEL)
        txt = tk.Text(frame, bg=PANEL, fg=FG, insertbackground=FG, selectbackground=ACCENT,
                      selectforeground="white", relief="flat", wrap="word", undo=True,
                      font=self.f(11), padx=10, pady=8, highlightthickness=1,
                      highlightbackground=CARD, highlightcolor=ACCENT)
        sb = self._scrollbar(frame, txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        return frame, txt

    def _build_paste_tab(self):
        t = self.paste_tab
        self.paste_saved_path = None      # saved file the box was loaded from / last saved to
        self.paste_saved_raw = None
        self._paste_job = None

        top = tk.Frame(t, bg=BG)
        top.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(top, text="Paste a rotation", bg=BG, fg=FG, font=self.f(16, "bold"),
                 anchor="w").pack(fill="x")
        self.paste_hint = tk.Label(
            top, bg=BG, fg=MUTED, font=self.f(10), anchor="w", justify="left",
            text="Paste rotation text as people share it (T1 \u2026, B1 \u2026) or rotation JSON. "
                 "It's checked as you type.")
        self.paste_hint.pack(fill="x", pady=(2, 0))

        btns = tk.Frame(t, bg=BG)
        btns.pack(side="bottom", fill="x", padx=10, pady=10)
        self._btn(btns, "Paste from clipboard", self.paste_from_clipboard).pack(side="left")
        self._btn(btns, "Clear", self.paste_clear).pack(side="left", padx=(6, 0))
        self.paste_load_btn = self._btn(btns, "Load into tracker  \u25b6", self.paste_load, bg=ACCENT,
                                        fg="white", size=11, bold=True, pady=6)
        self.paste_load_btn.pack(side="right")
        self.paste_save_btn = self._btn(btns, "Save\u2026", self.paste_save, size=11, pady=6)
        self.paste_save_btn.pack(side="right", padx=(0, 6))

        self.paste_status = tk.Label(t, bg=BG, fg=MUTED, font=self.f(11, "bold"), anchor="w",
                                     justify="left")
        self.paste_status.pack(side="bottom", fill="x", padx=12)

        box, self.paste_text = self._text_box(t)
        box.pack(fill="both", expand=True, padx=12, pady=(8, 6))
        self.paste_text.bind("<<Modified>>", self._paste_modified)
        t.bind("<Configure>", lambda e: [w.configure(wraplength=max(200, e.width - 30))
                                         for w in (self.paste_hint, self.paste_status)])
        draft = self.cfg.get("paste_draft", "")
        if draft:
            self.paste_text.insert("1.0", draft)
            self.paste_text.edit_modified(False)
        self._paste_check()

    def _paste_modified(self, e=None):
        if not self.paste_text.edit_modified():
            return
        self.paste_text.edit_modified(False)
        if self._paste_job:
            self.after_cancel(self._paste_job)
        self._paste_job = self.after(300, self._paste_check)

    def _paste_raw(self):
        return self.paste_text.get("1.0", "end-1c")

    def _paste_check(self):
        """Read the box and say what was found."""
        self._paste_job = None
        raw = self._paste_raw()
        self.cfg["paste_draft"] = raw
        self.paste_rot = None
        if not raw.strip():
            self.paste_status.configure(text="", fg=MUTED)
        else:
            try:
                rot = parse_source(raw)
                self.paste_rot = rot
                teams = len(rot.get("units") or [])
                extra = f"  \u00b7  {teams} team members" if teams else ""
                self.paste_status.configure(
                    fg="#4ade80", text=f"\u2714  {rot['title']}  \u2014  {len(rot['turns'])} turns found{extra}")
            except Exception as ex:
                self.paste_status.configure(fg=NOTE_FG, text="\u26a0  " + str(ex).strip().replace("\n\n", "\n"))
        state = "normal" if self.paste_rot else "disabled"
        self.paste_load_btn.configure(state=state)
        self.paste_save_btn.configure(state=state)
        if self.paste_saved_path and raw != self.paste_saved_raw:
            self.paste_hint.configure(
                text=f"Editing saved rotation \u201c{os.path.splitext(os.path.basename(self.paste_saved_path))[0]}\u201d"
                     " \u2014 unsaved changes. Save to keep them.", fg=NOTE_FG)
        elif self.paste_saved_path:
            self.paste_hint.configure(
                text=f"Saved as \u201c{os.path.splitext(os.path.basename(self.paste_saved_path))[0]}\u201d.",
                fg=MUTED)

    def paste_from_clipboard(self):
        try:
            clip = self.clipboard_get()
        except tk.TclError:
            clip = ""
        if not clip.strip():
            messagebox.showinfo(APP_NAME, "The clipboard is empty. Copy the rotation text first.", parent=self)
            return
        self.paste_text.delete("1.0", "end")
        self.paste_text.insert("1.0", clip)
        self._paste_forget_saved()
        self._paste_check()

    def paste_clear(self):
        self.paste_text.delete("1.0", "end")
        self._paste_forget_saved()
        self._paste_check()

    def _paste_forget_saved(self):
        self.paste_saved_path = self.paste_saved_raw = None
        self.paste_hint.configure(
            fg=MUTED, text="Paste rotation text as people share it (T1 \u2026, B1 \u2026) or rotation JSON. "
                           "It's checked as you type.")

    def paste_load(self):
        self._paste_check()
        if not self.paste_rot:
            return
        raw = self._paste_raw()
        if self.paste_saved_path and raw == self.paste_saved_raw and os.path.exists(self.paste_saved_path):
            path = self.paste_saved_path
        else:
            # Unsaved: keep it in a scratch file so the app can reopen it on the same turn
            os.makedirs(data_dir(), exist_ok=True)
            path = os.path.join(data_dir(), "Last pasted" + (".json" if is_json_source(raw) else ".txt"))
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(raw)
            self.cfg.setdefault("positions", {}).pop(os.path.abspath(path), None)
        self.open_file(path)
        self.nb.select(self.tracker)

    def _details_dialog(self, title, name, boss, gtype, link_name=None, update_default=True):
        """Name, Boss and guild boss Type, plus 'update or save as new' when linked to a saved one.
        Returns {"name", "boss", "type", "mode"} or None."""
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=BG)
        win.transient(self)
        win.resizable(False, False)
        win.attributes("-topmost", self.on_top.get())
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        result = {}

        def label(text, r):
            tk.Label(body, text=text, bg=BG, fg=MUTED, font=self.f(10, "bold"), anchor="w").grid(
                row=r, column=0, sticky="w", pady=(0, 3), columnspan=2)

        def entry_style(w):
            w.configure(bg=PANEL, fg=FG, insertbackground=FG, relief="flat", font=self.f(11),
                        highlightthickness=1, highlightbackground=CARD, highlightcolor=ACCENT)

        label("Name", 0)
        name_var = tk.StringVar(value=name)
        name_e = tk.Entry(body, textvariable=name_var, width=38)
        entry_style(name_e)
        name_e.grid(row=1, column=0, columnspan=2, sticky="we", ipady=4, pady=(0, 10))

        label("Boss", 2)
        boss_var = tk.StringVar(value=boss)
        try:
            known = sorted({e["boss"] for e in library_entries() if e["boss"]}, key=str.lower)
        except OSError:
            known = []
        boss_e = ttk.Combobox(body, textvariable=boss_var, values=known, font=self.f(11), width=24)
        boss_e.grid(row=3, column=0, sticky="we", pady=(0, 10))

        tk.Label(body, text="Type", bg=BG, fg=MUTED, font=self.f(10, "bold"), anchor="w").grid(
            row=2, column=1, sticky="w", padx=(10, 0), pady=(0, 3))
        type_var = tk.StringVar(value=gtype or "\u2014")
        type_e = ttk.Combobox(body, textvariable=type_var, values=("\u2014",) + GUILD_TYPES, state="readonly",
                              font=self.f(11), width=7)
        type_e.grid(row=3, column=1, sticky="w", padx=(10, 0), pady=(0, 10))

        mode_var = tk.StringVar(value="update" if update_default else "new")
        if link_name:
            for i, (val, text) in enumerate((("update", f"Update \u201c{link_name}\u201d"),
                                             ("new", "Save as a new rotation"))):
                tk.Radiobutton(body, text=text, variable=mode_var, value=val, bg=BG, fg=FG, selectcolor=PANEL,
                               activebackground=BG, activeforeground=FG, font=self.f(11), anchor="w",
                               highlightthickness=0, bd=0,
                               command=lambda: on_mode()).grid(row=4 + i, column=0, columnspan=2, sticky="w")

        def on_mode():
            # switching to "new" with the old name would replace the old one: suggest the title instead
            if mode_var.get() == "new" and name_var.get().strip() == (link_name or "") and suggested_new:
                name_var.set(suggested_new)
            elif mode_var.get() == "update" and link_name:
                name_var.set(link_name)

        suggested_new = name if not link_name or name != link_name else ""
        btns = tk.Frame(body, bg=BG)
        btns.grid(row=6, column=0, columnspan=2, sticky="e", pady=(14, 0))

        def save(e=None):
            n = name_var.get().strip()
            if not n:
                name_e.focus_set()
                return
            t = type_var.get()
            result.update(name=n, boss=boss_var.get().strip(), type="" if t not in GUILD_TYPES else t,
                          mode=mode_var.get() if link_name else "new")
            win.destroy()

        self._btn(btns, "Cancel", win.destroy).pack(side="left")
        self._btn(btns, "Save", save, bg=ACCENT, fg="white", bold=True).pack(side="left", padx=(8, 0))
        win.bind("<Return>", save)
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - win.winfo_width()) // 2)
        y = self.winfo_rooty() + 80
        win.geometry(f"+{x}+{y}")
        name_e.focus_set()
        name_e.select_range(0, "end")
        try:
            win.grab_set()
        except tk.TclError:
            pass
        self.wait_window(win)
        return result or None

    def _save_flow(self, raw, rot, default_name, replace=None, allow_new=False, update_default=True,
                   title="Save rotation"):
        """Ask for the name, boss and type, then save. replace: the saved file this updates.
        allow_new: also offer saving it as a new rotation. Returns the saved path or None."""
        link_name = os.path.splitext(os.path.basename(replace))[0] if replace and allow_new else None
        res = self._details_dialog(title, default_name if not link_name or update_default else rot["title"],
                                   rot_meta(rot, "Boss"), guess_guild_type(rot), link_name, update_default)
        if not res:
            return None
        if allow_new and res["mode"] == "new":
            replace = None
        name = res["name"]
        raw = set_rotation_details(raw, res["boss"], res["type"])
        path = library_path(name, raw)
        same = replace and os.path.abspath(replace) == os.path.abspath(path)
        if os.path.exists(path) and not same:
            if not messagebox.askyesno(APP_NAME, f"\u201c{safe_name(name)}\u201d already exists. Replace it?",
                                       parent=self):
                return None
        try:
            new_path = library_save(raw, name, replace=replace)
        except OSError as ex:
            messagebox.showerror(APP_NAME, f"Couldn't save the rotation:\n\n{ex}", parent=self)
            return None
        # Keep the turn you're on if the saved file was renamed
        pos = self.cfg.setdefault("positions", {})
        if replace and os.path.abspath(replace) in pos and not same:
            pos[os.path.abspath(new_path)] = pos.pop(os.path.abspath(replace))
        if replace and self.path and os.path.abspath(self.path) == os.path.abspath(replace):
            self.path = os.path.abspath(new_path)
            self.cfg["last_file"] = self.path
        save_cfg(self.cfg)
        return new_path

    def paste_save(self):
        self._paste_check()
        if not self.paste_rot:
            return
        raw = self._paste_raw()
        linked = self.paste_saved_path if self.paste_saved_path and os.path.exists(self.paste_saved_path) else None
        same = False
        if linked:
            try:
                same = load_rotation(linked)["title"] == self.paste_rot["title"]
            except Exception:
                same = False
        default = os.path.splitext(os.path.basename(linked))[0] if linked and same else self.paste_rot["title"]
        path = self._save_flow(raw, self.paste_rot, default, replace=linked, allow_new=True, update_default=same)
        if path:
            # show what was saved (now with Boss/Type at the top) and stay linked to it
            with open(path, encoding="utf-8-sig") as f:
                saved = f.read().rstrip("\n")
            self.paste_text.delete("1.0", "end")
            self.paste_text.insert("1.0", saved)
            self.paste_saved_path, self.paste_saved_raw = path, saved
            self._paste_check()
            # If this rotation is open in the tracker, show the saved changes
            if self.path and os.path.abspath(self.path) == os.path.abspath(path):
                self.open_file(path, resume=True)

    # ---- Saved tab ----
    def _build_saved_tab(self):
        t = self.saved_tab
        top = tk.Frame(t, bg=BG)
        top.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(top, text="Saved rotations", bg=BG, fg=FG, font=self.f(16, "bold"),
                 anchor="w").pack(side="left")
        self._btn(top, "Show folder", lambda: reveal_in_file_manager(library_dir())).pack(side="right")
        self._btn(top, "Save current rotation", self.save_current).pack(side="right", padx=(0, 6))

        btns = tk.Frame(t, bg=BG)
        btns.pack(side="bottom", fill="x", padx=10, pady=10)
        self.saved_btns = []
        for label, cmd in (("Details\u2026", self.saved_rename), ("Edit text", self.saved_edit),
                           ("Export\u2026", self.saved_export), ("Delete", self.saved_delete)):
            b = self._btn(btns, label, cmd)
            b.pack(side="left", padx=(0, 6))
            self.saved_btns.append(b)
        self.saved_open_btn = self._btn(btns, "Open in tracker  \u25b6", self.saved_open, bg=ACCENT,
                                        fg="white", size=11, bold=True, pady=6)
        self.saved_open_btn.pack(side="right")
        self.saved_btns.append(self.saved_open_btn)

        self.saved_empty = tk.Label(
            t, bg=BG, fg=MUTED, font=self.f(11), justify="left", anchor="nw",
            text="No saved rotations yet.\n\nPaste one in the Paste tab and click Save, or open a file "
                 "and click \u201cSave current rotation\u201d.")

        self.saved_frame = tk.Frame(t, bg=BG)
        self.saved_frame.pack(fill="both", expand=True, padx=12, pady=(8, 0))
        cols = ("name", "type", "boss", "turns", "saved")
        self.saved_tree = ttk.Treeview(self.saved_frame, columns=cols, show="headings",
                                       style="Dark.Treeview", selectmode="browse")
        for c, label, w, anchor, stretch in (("name", "Name", 240, "w", True), ("type", "Type", 60, "center", False),
                                             ("boss", "Boss", 110, "w", False),
                                             ("turns", "Turns", 55, "center", False),
                                             ("saved", "Saved", 95, "w", False)):
            self.saved_tree.heading(c, text=label, anchor=anchor)
            self.saved_tree.column(c, width=w, anchor=anchor, stretch=stretch)
        sb = self._scrollbar(self.saved_frame, self.saved_tree.yview)
        self.saved_tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.saved_tree.pack(side="left", fill="both", expand=True)
        self.saved_tree.tag_configure("broken", foreground=NOTE_FG)
        self.saved_tree.bind("<Double-1>", lambda e: self.saved_open())
        self.saved_tree.bind("<Return>", lambda e: self.saved_open())
        self.saved_tree.bind("<Delete>", lambda e: self.saved_delete())
        self.saved_tree.bind("<<TreeviewSelect>>", lambda e: self._saved_buttons())
        self.saved_info = tk.Label(t, bg=BG, fg=MUTED, font=self.f(10), anchor="w", justify="left")
        self.saved_info.pack(side="bottom", fill="x", padx=12)
        self.saved_paths = {}
        t.bind("<Configure>", lambda e: [w.configure(wraplength=max(200, e.width - 30))
                                         for w in (self.saved_info, self.saved_empty)])

    def refresh_saved(self, select=None):
        tree = self.saved_tree
        current = select or self._saved_selected()
        tree.delete(*tree.get_children())
        self.saved_paths = {}
        try:
            entries = library_entries()
        except OSError as ex:
            entries = []
            self.saved_info.configure(text=f"Couldn't read the saved rotations folder: {ex}")
        for e in entries:
            dt = datetime.fromtimestamp(e["mtime"])
            when = dt.strftime("%b %d") if dt.year == datetime.now().year else dt.strftime("%b %d, %Y")
            turns = str(e["turns"]) if not e["error"] else "!"
            iid = tree.insert("", "end", values=(e["name"], e["type"], e["boss"], turns, when),
                              tags=("broken",) if e["error"] else ())
            self.saved_paths[iid] = e
            if current and os.path.abspath(e["path"]) == os.path.abspath(current):
                tree.selection_set(iid)
                tree.see(iid)
        if entries:
            self.saved_empty.pack_forget()
            if not self.saved_frame.winfo_ismapped():
                self.saved_frame.pack(fill="both", expand=True, padx=12, pady=(8, 0))
            if not tree.selection():
                tree.selection_set(tree.get_children()[0])
        else:
            self.saved_frame.pack_forget()
            self.saved_empty.pack(fill="both", expand=True, padx=12, pady=12)
        self._saved_buttons()

    def _saved_selected(self):
        sel = self.saved_tree.selection() if hasattr(self, "saved_tree") else ()
        e = self.saved_paths.get(sel[0]) if sel else None
        return e["path"] if e else None

    def _saved_entry(self):
        sel = self.saved_tree.selection()
        return self.saved_paths.get(sel[0]) if sel else None

    def _saved_buttons(self):
        e = self._saved_entry()
        for b in self.saved_btns:
            b.configure(state="normal" if e else "disabled")
        if e and e["error"]:
            self.saved_open_btn.configure(state="disabled")
            self.saved_info.configure(fg=NOTE_FG, text="\u26a0  This one can't be read: " + e["error"]
                                      + "  (Edit it to fix it.)")
        elif e:
            self.saved_info.configure(fg=MUTED, text=e["title"])
        else:
            self.saved_info.configure(text="")

    def saved_open(self):
        e = self._saved_entry()
        if e and not e["error"]:
            self.open_file(e["path"], resume=True)
            self.nb.select(self.tracker)

    def saved_edit(self):
        e = self._saved_entry()
        if not e:
            return
        with open(e["path"], encoding="utf-8-sig") as f:
            raw = f.read().rstrip("\n")
        self.paste_text.delete("1.0", "end")
        self.paste_text.insert("1.0", raw)
        self.paste_saved_path, self.paste_saved_raw = e["path"], raw
        self._paste_check()
        self.nb.select(self.paste_tab)

    def saved_rename(self):
        e = self._saved_entry()
        if not e:
            return
        with open(e["path"], encoding="utf-8-sig") as f:
            raw = f.read()
        try:
            rot = load_rotation(e["path"])
        except Exception:
            rot = {"title": e["name"], "meta": []}
        path = self._save_flow(raw, rot, e["name"], replace=e["path"], title="Rotation details")
        if path:
            if self.paste_saved_path and os.path.abspath(self.paste_saved_path) == os.path.abspath(e["path"]):
                self.paste_saved_path = path
                self._paste_check()
            self.refresh_saved(select=path)

    def saved_delete(self):
        e = self._saved_entry()
        if not e:
            return
        if not messagebox.askyesno(APP_NAME, f"Delete \u201c{e['name']}\u201d? This can't be undone.",
                                   icon="warning", parent=self):
            return
        try:
            os.remove(e["path"])
        except OSError as ex:
            messagebox.showerror(APP_NAME, f"Couldn't delete it:\n\n{ex}", parent=self)
            return
        self.cfg.get("positions", {}).pop(os.path.abspath(e["path"]), None)
        if self.paste_saved_path and os.path.abspath(self.paste_saved_path) == os.path.abspath(e["path"]):
            self._paste_forget_saved()
            self._paste_check()
        save_cfg(self.cfg)
        self.refresh_saved()

    def saved_export(self):
        e = self._saved_entry()
        if not e:
            return
        ext = os.path.splitext(e["path"])[1]
        dest = filedialog.asksaveasfilename(
            parent=self, title="Export rotation", initialfile=e["name"] + ext, defaultextension=ext,
            filetypes=[("Rotation", "*" + ext), ("All files", "*.*")])
        if dest:
            import shutil
            try:
                shutil.copyfile(e["path"], dest)
            except OSError as ex:
                messagebox.showerror(APP_NAME, f"Couldn't export it:\n\n{ex}", parent=self)

    def save_current(self):
        """Add the rotation open in the tracker to Saved."""
        if not self.rot or not self.path:
            messagebox.showinfo(APP_NAME, "Open a rotation in the tracker first.", parent=self)
            return
        if os.path.dirname(os.path.abspath(self.path)) == os.path.abspath(library_dir()):
            messagebox.showinfo(APP_NAME, "This rotation is already saved.", parent=self)
            return
        with open(self.path, encoding="utf-8-sig") as f:
            raw = f.read()
        path = self._save_flow(raw, self.rot, self.rot["title"])
        if path:
            # Keep your place: carry the current turn over to the saved copy
            self.cfg.setdefault("positions", {})[os.path.abspath(path)] = self.idx
            self.path = os.path.abspath(path)
            self.cfg["last_file"] = self.path
            save_cfg(self.cfg)
            self.nb.select(self.saved_tab)
            self.refresh_saved(select=path)

    def _on_canvas_resize(self, e):
        self.canvas.itemconfigure(self.list_win, width=e.width)
        for lbl, extra in self.wrap_labels:
            lbl.configure(wraplength=max(100, e.width - extra))

    def _on_window_resize(self, e):
        if e.widget is self:
            w = max(200, self.winfo_width() - 30)
            self.note_lbl.configure(wraplength=w)
            self.title_lbl.configure(wraplength=w)

    # ---- file handling ----
    def choose_file(self):
        start = os.path.dirname(self.path) if self.path else os.path.expanduser("~")
        path = filedialog.askopenfilename(
            title="Open rotation", initialdir=start,
            filetypes=[("Rotation files", "*.json *.txt"), ("JSON", "*.json"),
                       ("Text", "*.txt"), ("All files", "*.*")])
        if path:
            self.open_file(path)

    def open_file(self, path, resume=False):
        try:
            rot = load_rotation(path)
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Couldn't open this rotation:\n\n{e}")
            return
        self.rot = rot
        self.path = os.path.abspath(path)
        self.char_colors = {}
        n = 0
        names = [u["name"].upper() for u in rot.get("units", [])] + \
                [a["char"].upper() for t in rot["turns"] for a in t["actions"] if a["char"]]
        avoid = set().union(*[FIXED_COLOR_CLASHES.get(c, set()) for c in set(names)])
        palette = [col for col in CHAR_PALETTE if col not in avoid]
        for c in names:
            if c in self.char_colors:
                continue
            if c in FIXED_CHAR_COLORS:
                self.char_colors[c] = FIXED_CHAR_COLORS[c]
            else:
                self.char_colors[c] = palette[n % len(palette)]
                n += 1
        positions = self.cfg.get("positions", {})
        self.idx = positions.get(self.path, 0) if resume else 0
        self.idx = max(0, min(self.idx, len(rot["turns"]) - 1))
        self.cfg["last_file"] = self.path
        self.title(f"{rot['title']} \u2014 {APP_NAME} v{APP_VERSION}")
        self.jump.configure(values=[f"{i + 1}. {t['name']}" for i, t in enumerate(rot["turns"])])
        self.render()
        if not resume and rot.get("notes"):
            self.show_info()

    # ---- navigation ----
    def go(self, i):
        if not self.rot:
            return
        self.idx = max(0, min(i, len(self.rot["turns"]) - 1))
        self.render()
        self.cfg.setdefault("positions", {})[self.path] = self.idx
        save_cfg(self.cfg)

    def next(self):
        if self.rot:
            self.go(self.idx + 1)

    def prev(self):
        if self.rot:
            self.go(self.idx - 1)

    def restart(self):
        if self.rot:
            self.go(0)

    def zoom(self, d):
        self.scale = max(0.6, min(2.5, round(self.scale + d, 2)))
        self.cfg["scale"] = self.scale
        for w in self.toolbar.winfo_children():
            try:
                w.configure(font=self.f(10))
            except tk.TclError:
                pass
        self.prev_btn.configure(font=self.f(13))
        self.next_btn.configure(font=self.f(13, "bold"))
        self.render()

    def toggle_top(self):
        self.attributes("-topmost", self.on_top.get())
        self.cfg["on_top"] = self.on_top.get()

    # ---- drawing ----
    def render(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        self.wrap_labels = []
        self.title_lbl.configure(font=self.f(10))
        self.turn_lbl.configure(font=self.f(24, "bold"))
        self.progress_lbl.configure(font=self.f(11))
        self.note_lbl.configure(font=self.f(11, slant="italic"))

        if not self.rot:
            self.title_lbl.configure(text="")
            self.turn_lbl.configure(text="No rotation loaded")
            self.progress_lbl.configure(text="")
            self.note_lbl.configure(text="")
            tk.Label(self.list_frame, text="Click Open\u2026 (or Ctrl+O) to load a .json or .txt rotation.\n\n"
                     "Keys: Space / \u2192 = next turn,  \u2190 = previous turn",
                     bg=BG, fg=MUTED, font=self.f(11), justify="left").pack(anchor="w", pady=20, padx=4)
            self.prev_btn.configure(state="disabled")
            self.next_btn.configure(state="disabled")
            self._draw_bar(0)
            return

        turns = self.rot["turns"]
        t = turns[self.idx]
        sub = self.rot["title"]
        if self.rot["meta"]:
            sub += "   \u00b7   " + "   \u00b7   ".join(self.rot["meta"][:4])
        self.title_lbl.configure(text=sub)
        self.turn_lbl.configure(text=t["name"])
        self.progress_lbl.configure(text=f"{self.idx + 1} / {len(turns)}")
        self.note_lbl.configure(text=t["note"])
        self.jump.current(self.idx)
        self._draw_bar((self.idx + 1) / len(turns))

        if not t["actions"]:
            tk.Label(self.list_frame, text="(No actions listed for this turn)", bg=BG, fg=MUTED,
                     font=self.f(11)).pack(anchor="w", pady=10, padx=4)

        width = max(300, self.canvas.winfo_width())
        step = 0
        for a in t["actions"]:
            if a["kind"] == "note":
                lbl = tk.Label(self.list_frame, text="\u26a0  " + a["detail"], bg=BG, fg=NOTE_FG,
                               font=self.f(11, "bold"), anchor="w", justify="left",
                               wraplength=width - 30)
                lbl.pack(fill="x", padx=4, pady=(4, 6))
                self.wrap_labels.append((lbl, 30))
                continue

            step += 1
            card = tk.Frame(self.list_frame, bg=CARD_ALT if a["alt"] else CARD)
            card.pack(fill="x", pady=3, padx=2)
            cbg = card["bg"]

            tk.Label(card, text=str(step), bg=cbg, fg=MUTED, font=self.f(11),
                     width=3).pack(side="left", padx=(6, 0), pady=8)

            if a["char"]:
                tk.Label(card, text=a["char"].upper(), bg=cbg,
                         fg=self.char_colors.get(a["char"].upper(), FG),
                         font=self.f(14, "bold"), width=9, anchor="w").pack(side="left", padx=(4, 6))

            persona_w = 0
            if a.get("persona"):
                # Wonder's persona: its own outlined tag so it stands apart from the move
                tk.Label(card, text=a["persona"], bg=PERSONA_BG, fg=PERSONA_FG, font=self.f(12, "bold"),
                         padx=8, pady=1, highlightthickness=1, highlightbackground=PERSONA_FG,
                         highlightcolor=PERSONA_FG).pack(side="left", padx=(0, 10))
                persona_w = 120

            if a["btn"]:
                color = BTN_COLORS.get(a["btn"].upper(), DEFAULT_BTN_COLOR)
                tk.Label(card, text=self.btn_label(a["char"], a["btn"]), bg=color, fg="white", font=self.f(13, "bold"),
                         padx=10, pady=2).pack(side="left", padx=(0, 10))

            extra = 260 + persona_w
            detail = a["detail"]
            if a["char"].upper() in ELEMENT_CHARS and detail:
                groups, detail = split_elements(detail)
                for names in groups:
                    pill = tk.Frame(card, bg=cbg)
                    pill.pack(side="left", padx=(0, 8))
                    for name in names:
                        bgc, fgc = ELEMENTS[name]
                        tk.Label(pill, text=name, bg=bgc, fg=fgc, font=self.f(11, "bold"),
                                 padx=7, pady=2).pack(side="left")
                    extra += 70 * len(names)
            if a["alt"]:
                tk.Label(card, text="ALT", bg="#4c3a66", fg="#e9d5ff", font=self.f(9, "bold"),
                         padx=6).pack(side="left", padx=(0, 8))
                extra += 50
            if detail:
                lbl = tk.Label(card, text=detail, bg=cbg, fg=FG, font=self.f(12), anchor="w",
                               justify="left", wraplength=max(100, width - extra))
                lbl.pack(side="left", fill="x", expand=True, pady=6)
                self.wrap_labels.append((lbl, extra))

        self.canvas.yview_moveto(0)
        last = self.idx >= len(turns) - 1
        self.prev_btn.configure(state="normal" if self.idx > 0 else "disabled")
        self.next_btn.configure(state="disabled" if last else "normal",
                                text="Last turn \u2714" if last else "Next turn  \u25b6")

    def _draw_bar(self, frac):
        self.bar.delete("all")
        self.update_idletasks()
        w = self.bar.winfo_width()
        if frac > 0:
            self.bar.create_rectangle(0, 0, int(w * frac), 6, fill=ACCENT, width=0)

    def btn_label(self, char, btn):
        key = (char.upper(), btn.upper())
        names = dict(CHAR_BTN_NAMES)
        if self.rot:
            names.update(self.rot.get("btn_names", {}))
        return names.get(key) or BTN_NAMES.get(btn.upper(), btn)

    def show_team(self):
        if not self.rot:
            return
        if getattr(self, "team_win", None) and self.team_win.winfo_exists():
            self.team_win.destroy()
        win = self.team_win = tk.Toplevel(self)
        win.title("Team — " + self.rot["title"])
        win.configure(bg=BG)
        win.geometry(self.cfg.get("team_geometry", "520x640"))
        win.attributes("-topmost", self.on_top.get())
        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<t>", lambda e: win.destroy())
        win.protocol("WM_DELETE_WINDOW", lambda: (self.cfg.__setitem__("team_geometry", win.geometry()),
                                                  win.destroy()))

        canvas = tk.Canvas(win, bg=BG, highlightthickness=0)
        vsb = self._scrollbar(win, canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        body = tk.Frame(canvas, bg=BG)
        body_win = canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        wraps = []

        def on_resize(e):
            canvas.itemconfigure(body_win, width=e.width)
            for lbl in wraps:
                lbl.configure(wraplength=max(150, e.width - 50))
        canvas.bind("<Configure>", on_resize)

        def line(parent, label, value, fg=FG, italic=False):
            row = tk.Frame(parent, bg=CARD)
            row.pack(fill="x", padx=12, pady=1)
            if label:
                tk.Label(row, text=label, bg=CARD, fg=MUTED, font=self.f(10), width=9,
                         anchor="w").pack(side="left", anchor="n")
            lbl = tk.Label(row, text=value, bg=CARD, fg=fg, anchor="w", justify="left",
                           font=self.f(11, slant="italic" if italic else "roman"), wraplength=380)
            lbl.pack(side="left", fill="x", expand=True)
            wraps.append(lbl)

        units = self.rot.get("units") or []
        personas = self.rot.get("personas") or []
        has_wonder = any(u["name"].upper() == "WONDER" for u in units)

        if not units and not personas:
            if self.rot.get("team"):
                for t in self.rot["team"]:
                    lbl = tk.Label(body, text=t, bg=BG, fg=FG, font=self.f(11), anchor="w",
                                   justify="left", wraplength=400)
                    lbl.pack(fill="x", padx=4, pady=3)
                    wraps.append(lbl)
            else:
                tk.Label(body, text="This rotation has no team info.", bg=BG, fg=MUTED,
                         font=self.f(11)).pack(anchor="w", padx=4, pady=10)

        def persona_block(parent):
            tk.Label(parent, text="Personas", bg=CARD, fg=ACCENT, font=self.f(11, "bold"),
                     anchor="w").pack(fill="x", padx=12, pady=(8, 2))
            for p in personas:
                prow = tk.Frame(parent, bg=PANEL)
                prow.pack(fill="x", padx=12, pady=2)
                top = tk.Frame(prow, bg=PANEL)
                top.pack(fill="x", padx=8, pady=(5, 3))
                tk.Label(top, text=p["name"], bg=PANEL, fg=FG, font=self.f(12, "bold")).pack(side="left")
                for s in p["skills"]:
                    tk.Label(top, text=s, bg="#334155", fg=FG, font=self.f(10), padx=6,
                             pady=1).pack(side="left", padx=(6, 0))
                if p["note"]:
                    lbl = tk.Label(prow, text=p["note"], bg=PANEL, fg=MUTED, font=self.f(10, slant="italic"),
                                   anchor="w", justify="left", wraplength=380)
                    lbl.pack(fill="x", padx=8, pady=(0, 5))
                    wraps.append(lbl)

        for u in units:
            card = tk.Frame(body, bg=CARD)
            card.pack(fill="x", pady=4, padx=2)
            head = tk.Frame(card, bg=CARD)
            head.pack(fill="x", padx=12, pady=(8, 4))
            tk.Label(head, text=u["name"].upper(), bg=CARD,
                     fg=self.char_colors.get(u["name"].upper(), FG),
                     font=self.f(15, "bold")).pack(side="left")
            if u["tag"]:
                tk.Label(head, text=u["tag"], bg="#4c3a66", fg="#e9d5ff", font=self.f(9, "bold"),
                         padx=6).pack(side="left", padx=(8, 0))
            lvl = "  ".join(x for x in (u["awareness"], u["rev"]) if x)
            if lvl:
                tk.Label(head, text=lvl, bg=CARD, fg=MUTED, font=self.f(11)).pack(side="left", padx=(10, 0))
            if u["role"]:
                tk.Label(head, text=u["role"], bg=CARD, fg=NOTE_FG,
                         font=self.f(10, "bold")).pack(side="right")
            if u["weapon"]:
                line(card, "Weapon", u["weapon"])
            if u["cards"]:
                line(card, "Cards", "  ·  ".join(u["cards"]))
            if u["companion"]:
                line(card, "Companion", u["companion"])
            if u["note"]:
                line(card, "", u["note"], fg=NOTE_FG, italic=True)
            if u["name"].upper() == "WONDER" and personas:
                persona_block(card)
            tk.Frame(card, bg=CARD, height=6).pack(fill="x")

        if personas and not has_wonder:
            card = tk.Frame(body, bg=CARD)
            card.pack(fill="x", pady=4, padx=2)
            persona_block(card)
            tk.Frame(card, bg=CARD, height=6).pack(fill="x")

    def show_info(self):
        if not self.rot:
            return
        win = tk.Toplevel(self)
        win.title(self.rot["title"])
        win.configure(bg=BG)
        win.geometry("560x560")
        win.attributes("-topmost", self.on_top.get())
        txt = tk.Text(win, bg=PANEL, fg=FG, font=self.f(11), wrap="word", relief="flat",
                      padx=12, pady=10, insertbackground=FG)
        txt.pack(fill="both", expand=True, padx=8, pady=8)
        txt.tag_configure("h", font=self.f(13, "bold"), foreground=ACCENT, spacing1=8, spacing3=4)
        txt.insert("end", self.rot["title"] + "\n", "h")
        txt.insert("end", f"{APP_NAME} v{APP_VERSION}\n")
        if self.rot["meta"]:
            txt.insert("end", "\n".join(self.rot["meta"]) + "\n")
        if self.rot["team"]:
            txt.insert("end", "\nTeam\n", "h")
            txt.insert("end", "\n".join(self.rot["team"]) + "\n")
        if self.rot["notes"]:
            txt.insert("end", "\nNotes & adjustments\n", "h")
            txt.insert("end", self.rot["notes"] + "\n")
        txt.configure(state="disabled")
        self._btn(win, "Close", win.destroy).pack(pady=(0, 8))
        win.bind("<Escape>", lambda e: win.destroy())

    # ---- updates ----
    def _in_background(self, work, done):
        """Run work() in a thread, then done(result, error) on the UI thread."""
        box = {}

        def run():
            try:
                box["result"] = work()
            except Exception as e:
                box["error"] = e
            box["finished"] = True

        def poll():
            if box.get("finished"):
                done(box.get("result"), box.get("error"))
            else:
                self.after(100, poll)

        threading.Thread(target=run, daemon=True).start()
        poll()

    def check_updates(self, manual=False):
        if getattr(self, "_checking", False):
            return
        self._checking = True

        def done(rel, err):
            self._checking = False
            if err:
                if manual and messagebox.askyesno(
                        APP_NAME, f"Couldn't check for updates:\n\n{err}\n\n"
                                  "Open the download page to get the latest version yourself?", icon="warning"):
                    import webbrowser
                    webbrowser.open(f"https://github.com/{GITHUB_REPO}/releases/latest")
                return
            newer = _ver_tuple(rel["version"]) > _ver_tuple(APP_VERSION)
            # single-file installs: offer the one-time move to the folder version (it's the latest too)
            if install_kind() == "windows-single" and rel.get("zip_url") and \
                    (manual or self.cfg.get("skip_migrate") != rel["version"]):
                if self.prompt_migrate(rel, manual):
                    return
            if not newer:
                if manual:
                    messagebox.showinfo(APP_NAME, f"You're on the latest version (v{APP_VERSION}).")
                return
            if not manual and self.cfg.get("skip_version") == rel["version"]:
                return
            self.prompt_update(rel, manual)

        self._in_background(fetch_latest_release, done)

    def prompt_update(self, rel, manual):
        notes = rel["notes"]
        if len(notes) > 600:
            notes = notes[:600].rstrip() + "…"
        msg = f"Version {rel['version']} is available (you have {APP_VERSION})."
        if notes:
            msg += f"\n\nWhat's new:\n{notes}"
        msg += "\n\nUpdate now? The app will restart."
        if is_frozen() and not rel["exe_url"]:
            # The release is out but this computer's version is still being built
            if manual:
                messagebox.showinfo(APP_NAME, f"Version {rel['version']} is being prepared for this "
                                              "computer. Try again a bit later.")
            return
        ans = messagebox.askyesno(APP_NAME, msg, parent=self)
        if ans:
            self.do_update(rel)
        elif not manual:
            self.cfg["skip_version"] = rel["version"]   # don't nag again for this version
            save_cfg(self.cfg)

    def prompt_migrate(self, rel, manual):
        """Returns True if the move was started."""
        msg = ("Rotation Tracker now comes as a folder instead of a single file. Antivirus programs "
               "flag the folder version far less often.\n\n"
               f"Move to it now? It installs version {rel['version']} in a new folder named "
               "\u201cRotationTracker\u201d next to this file and opens from there. Your settings and "
               "saved rotations stay as they are.\n\nAfterwards, start the app from "
               "RotationTracker\\RotationTracker.exe (you can pin it to the taskbar).")
        if messagebox.askyesno(APP_NAME, msg, parent=self):
            self.do_update(rel, migrate=True)
            return True
        if not manual:
            self.cfg["skip_migrate"] = rel["version"]
            save_cfg(self.cfg)
        return False

    def do_update(self, rel, migrate=False):
        win = tk.Toplevel(self)
        win.title("Updating…")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.transient(self)
        lbl = tk.Label(win, text=f"Downloading v{rel['version']}…", bg=BG, fg=FG,
                       font=self.f(11), padx=30, pady=20)
        lbl.pack()
        state = {"text": lbl["text"]}

        def progress(done, total):
            state["text"] = (f"Downloading v{rel['version']}…  {done * 100 // total}%"
                             if total else f"Downloading v{rel['version']}…  {done // 1024} KB")

        def tick():
            if win.winfo_exists():
                lbl.configure(text=state["text"])
                win.after(150, tick)
        tick()

        def done(cmd, err):
            if err:
                win.destroy()
                if blocked_by_antivirus(err):
                    msg = ("Your antivirus (usually Windows Security) stopped the download, so nothing was "
                           "changed.\n\nThis is a false alarm that antivirus programs sometimes raise for small "
                           "apps that aren't code-signed. Rotation Tracker is open source and built by GitHub "
                           "from its public code.\n\nTo update, download the new version from the download "
                           "page, or in Windows Security \u2192 Protection history, choose Allow for the "
                           "Rotation Tracker item and try again.\n\nOpen the download page now?")
                else:
                    msg = (f"The update failed, nothing was changed:\n\n{err}\n\n"
                           "Open the download page to get the new version yourself?")
                if messagebox.askyesno(APP_NAME, msg, icon="warning"):
                    import webbrowser
                    webbrowser.open(rel["page"] or f"https://github.com/{GITHUB_REPO}/releases/latest")
                return
            if migrate:
                cmd, folder = cmd
                messagebox.showinfo(APP_NAME, f"Rotation Tracker is now in this folder:\n\n{folder}\n\n"
                                              "Start it from RotationTracker.exe in that folder from now on. "
                                              "It will open now.", parent=self)
            self.cfg["geometry"] = self.geometry()
            self.cfg.pop("skip_version", None)
            self.cfg.pop("skip_migrate", None)
            save_cfg(self.cfg)
            try:
                # Clean environment so the new version unpacks into its own temp folder
                subprocess.Popen(cmd + ([self.path] if self.path else []),
                                 cwd=os.path.dirname(os.path.abspath(cmd[0])), env=clean_child_env())
            except Exception as e:
                messagebox.showinfo(APP_NAME, f"Updated to v{rel['version']}. Please start the app "
                                              f"again.\n\n({e})")
            self.destroy()

        work = (lambda: migrate_to_folder(rel, progress)) if migrate else (lambda: install_update(rel, progress))
        self._in_background(work, done)

    # ---- Settings tab: global hotkeys ----
    def _hk_cfg(self):
        hk = dict(HOTKEY_DEFAULTS)
        hk.update(self.cfg.get("hotkeys") or {})
        return hk

    def _build_settings_tab(self):
        t = self.settings_tab
        self._capturing = None
        box = tk.Frame(t, bg=BG)
        box.pack(fill="both", expand=True, padx=14, pady=12)
        tk.Label(box, text="Global hotkeys", bg=BG, fg=FG, font=self.f(16, "bold"), anchor="w").pack(fill="x")
        intro = tk.Label(box, bg=BG, fg=MUTED, font=self.f(10), anchor="w", justify="left",
                         text="Flip turns from inside the game, without switching windows. These keys work "
                              "even when Rotation Tracker isn't the active window.")
        intro.pack(fill="x", pady=(2, 10))

        self.hk_enabled = tk.BooleanVar(value=bool(self._hk_cfg()["enabled"]))
        tk.Checkbutton(box, text="Use global hotkeys", variable=self.hk_enabled, command=self._hk_toggle,
                       bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG, activeforeground=FG,
                       font=self.f(11, "bold"), anchor="w").pack(fill="x")

        rows = tk.Frame(box, bg=BG)
        rows.pack(fill="x", pady=(8, 4))
        self.hk_labels, self.hk_change_btns = {}, {}
        for r_, (action, label) in enumerate(HOTKEY_ACTIONS):
            tk.Label(rows, text=label, bg=BG, fg=FG, font=self.f(11), anchor="w").grid(
                row=r_, column=0, sticky="w", pady=4, padx=(2, 12))
            val = tk.Label(rows, bg=PANEL, fg=FG, font=self.f(11, "bold"), width=18, anchor="w", padx=10,
                           pady=4)
            val.grid(row=r_, column=1, sticky="w", pady=4)
            self.hk_labels[action] = val
            b = self._btn(rows, "Change…", lambda a=action: self._hk_capture(a))
            b.grid(row=r_, column=2, padx=(8, 0))
            self.hk_change_btns[action] = b
            self._btn(rows, "Clear", lambda a=action: self._hk_set(a, "")).grid(row=r_, column=3, padx=(6, 0))

        self.hk_status = tk.Label(box, bg=BG, fg=MUTED, font=self.f(11, "bold"), anchor="w", justify="left")
        self.hk_status.pack(fill="x", pady=(8, 0))
        if IS_MAC:
            self._btn(box, "Open Input Monitoring settings",
                      lambda: subprocess.Popen(["open", _MacHotkeys.SETTINGS_URL])).pack(anchor="w", pady=(8, 0))
        tips = tk.Label(box, bg=BG, fg=MUTED, font=self.f(10), anchor="w", justify="left",
                        text="Tips\n"
                             "• Turn on “On top” on the Tracker tab and play the game in windowed "
                             "or borderless mode, so you can see the tracker over it.\n"
                             + ("\u2022 Pick a key the game doesn't use. On a Mac the key still reaches "
                                "the game as well.\n" if IS_MAC else
                                "\u2022 The key you pick goes to the tracker instead of the game, so choose one "
                                "the game doesn't use.\n") +
                             "• If a key doesn't work, another app may already use it. Pick another one.")
        tips.pack(fill="x", pady=(14, 0))

        tk.Label(box, text="Updates", bg=BG, fg=FG, font=self.f(16, "bold"), anchor="w").pack(fill="x", pady=(22, 0))
        self.auto_update_var = tk.BooleanVar(value=bool(self.cfg.get("auto_update_check", True)))
        tk.Checkbutton(box, text="Check for updates when the app starts", variable=self.auto_update_var,
                       command=lambda: (self.cfg.__setitem__("auto_update_check", bool(self.auto_update_var.get())),
                                        save_cfg(self.cfg)),
                       bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG, activeforeground=FG,
                       font=self.f(11, "bold"), anchor="w").pack(fill="x", pady=(4, 0))

        tk.Label(box, text="Tools", bg=BG, fg=FG, font=self.f(16, "bold"), anchor="w").pack(fill="x", pady=(22, 0))
        self.block_ads_var = tk.BooleanVar(value=bool(self.cfg.get("block_ads")))
        tk.Checkbutton(box, text="Block ads in the Tools tab", variable=self.block_ads_var,
                       command=self._toggle_block_ads, bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG,
                       activeforeground=FG, font=self.f(11, "bold"), anchor="w").pack(fill="x", pady=(4, 0))
        ads_note = tk.Label(box, bg=BG, fg=MUTED, font=self.f(10), anchor="w", justify="left",
                            text="Off by default. The ads are how these free sites pay for themselves, so "
                                 "consider leaving them on or supporting LufelNet and Koduck another way.")
        ads_note.pack(fill="x", pady=(2, 0))
        self.popout_top_var = tk.BooleanVar(value=bool(self.cfg.get("popout_on_top")))
        tk.Checkbutton(box, text=("Keep popped-out tools on top of other windows" if WEBVIEW_EMBEDS else
                                  "Keep tool windows on top of other windows"), variable=self.popout_top_var,
                       command=self._toggle_popout_top, bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG,
                       activeforeground=FG, font=self.f(11, "bold"), anchor="w").pack(fill="x", pady=(10, 0))
        top_note = tk.Label(box, bg=BG, fg=MUTED, font=self.f(10), anchor="w", justify="left",
                            text="Handy for keeping a calculator over the game. Works when the game runs in "
                                 "windowed or borderless mode.")
        top_note.pack(fill="x", pady=(2, 0))
        t.bind("<Configure>", lambda e: [w.configure(wraplength=max(200, e.width - 40))
                                         for w in (intro, self.hk_status, tips, ads_note, top_note)])
        self._hk_refresh()

    def _hk_refresh(self, errors=None):
        hk = self._hk_cfg()
        for action, _ in HOTKEY_ACTIONS:
            self.hk_labels[action].configure(text=pretty_hotkey(hk.get(action)),
                                             fg=FG if parse_hotkey(hk.get(action))[1] else MUTED)
        if self.hotkeys.unavailable:
            self.hk_status.configure(fg=NOTE_FG, text="⚠  " + self.hotkeys.unavailable)
        elif errors and "PERMISSION" in errors.values():
            self.hk_status.configure(
                fg=NOTE_FG, text="\u26a0  macOS needs your permission first. In System Settings \u2192 Privacy & "
                                 "Security \u2192 Input Monitoring, turn on Rotation Tracker, then quit and reopen "
                                 "the app. (After an update you may need to turn it off and on again.)")
        elif errors:
            names = dict(HOTKEY_ACTIONS)
            self.hk_status.configure(fg=NOTE_FG, text="\n".join(
                f"⚠  {names[a]} ({pretty_hotkey(hk[a])}): {msg}. Pick another key." for a, msg in errors.items()))
        elif hk["enabled"] and any(parse_hotkey(hk.get(a))[1] for a, _ in HOTKEY_ACTIONS):
            self.hk_status.configure(fg="#4ade80", text="✔  Hotkeys are on. They work while you're in the game.")
        elif hk["enabled"]:
            self.hk_status.configure(fg=MUTED, text="Set a key above to start using hotkeys.")
        else:
            self.hk_status.configure(fg=MUTED, text="Hotkeys are off.")

    def apply_hotkeys(self):
        hk = self._hk_cfg()
        keys = {a: hk.get(a, "") for a, _ in HOTKEY_ACTIONS} if hk["enabled"] else {}
        try:
            errors = self.hotkeys.apply(keys)
        except Exception as ex:
            errors = {a: str(ex) for a in keys if parse_hotkey(keys[a])[1]}
        if hasattr(self, "hk_status"):
            self._hk_refresh(errors)
        return errors

    def _hk_toggle(self):
        hk = self._hk_cfg()
        hk["enabled"] = bool(self.hk_enabled.get())
        self.cfg["hotkeys"] = hk
        save_cfg(self.cfg)
        self.apply_hotkeys()

    def _hk_set(self, action, value):
        hk = self._hk_cfg()
        # the same key can't do two things
        for a, _ in HOTKEY_ACTIONS:
            if value and a != action and hk.get(a) == value:
                hk[a] = ""
        hk[action] = value
        self.cfg["hotkeys"] = hk
        save_cfg(self.cfg)
        self.apply_hotkeys()

    def _hk_capture(self, action):
        """Wait for the next key combo pressed in the app and use it for this action."""
        if self._capturing:
            self._hk_capture_end()
        self.hotkeys.stop()                      # so pressing the current hotkey can be recorded
        self._capturing, self._held = action, set()
        self.hk_labels[action].configure(text="Press keys…", fg=ACCENT)
        self.hk_status.configure(fg=MUTED, text="Press the key combo you want, for example Ctrl + Alt + →. "
                                                "Esc cancels.")
        self.focus_force()
        # Listen on "all": the tracker's own shortcuts (arrows, Space, A/D) would catch those keys first
        self.bind_all("<KeyPress>", self._hk_key_down)
        self.bind_all("<KeyRelease>", self._hk_key_up)
        self._cap_binds = ["<KeyPress>", "<KeyRelease>"]

    def _hk_key_up(self, e):
        self._held.discard(_TK_MODS.get(e.keysym, ""))

    def _hk_key_down(self, e):
        if not self._capturing:
            return None
        if e.keysym in _TK_MODS:
            self._held.add(_TK_MODS[e.keysym])
            return "break"
        action = self._capturing
        if e.keysym == "Escape":
            self._hk_capture_end()
            self.apply_hotkeys()
            return "break"
        mods = set(self._held)
        st = int(e.state) if str(e.state).lstrip("-").isdigit() else 0
        if st & 0x1:
            mods.add("Shift")
        if st & 0x4:
            mods.add("Ctrl")
        if sys.platform == "win32" and st & 0x20000:
            mods.add("Alt")
        if IS_MAC and st & 0x8:
            mods.add("Cmd")
        if IS_MAC and st & 0x10:
            mods.add("Alt")
        value, problem = hotkey_from_tk(e.keysym, int(getattr(e, "keycode", 0) or 0), mods)
        if problem:
            self.hk_status.configure(fg=NOTE_FG, text="⚠  " + problem + "  (Esc cancels.)")
            return "break"
        self._hk_capture_end()
        self._hk_set(action, value)
        return "break"

    def _hk_capture_end(self):
        for seq in getattr(self, "_cap_binds", []):
            self.unbind_all(seq)
        self._cap_binds = []
        self._capturing = None
        self._hk_refresh()

    def _plain_tracker_key(self, action):
        """Is this hotkey one of the tracker's own keys (like →) with no Ctrl/Alt/Cmd?"""
        mods, key = parse_hotkey(self._hk_cfg().get(action))
        return not (mods - {"Shift"}) and key in ("Right", "Left", "Space", "PageUp", "PageDown", "Home",
                                                  "End", "A", "D", "T")

    def _poll_hotkeys(self):
        while self._hotkey_queue:
            action = self._hotkey_queue.pop(0)
            if self._capturing:
                continue
            if IS_MAC and self._plain_tracker_key(action) and self.focus_displayof() is not None:
                continue     # the tracker is in front and already handled this key as its own shortcut
            {"next": self.next, "prev": self.prev, "restart": self.restart}.get(action, lambda: None)()
        self.after(40, self._poll_hotkeys)

    # ---- Tools tab: Lufel's calculators inside the app ----
    def _build_tools_tab(self):
        t = self.tools_tab
        self.tool_procs, self.tool_frames, self.tool_btns = {}, {}, {}
        self.tool_popped = set()          # tools showing in their own window instead of the tab
        self.tool_current = None
        top = tk.Frame(t, bg=BG)
        top.pack(fill="x", padx=10, pady=(10, 0))
        for key, label, url in TOOLS:
            b = self._btn(top, label, lambda k=key: self.show_tool(k), size=11, pady=5)
            b.pack(side="left", padx=(0, 6))
            self.tool_btns[key] = b
        bar = tk.Frame(t, bg=BG)
        bar.pack(fill="x", padx=10, pady=(6, 6))
        self._btn(bar, "Open in browser", self._tool_in_browser).pack(side="right")
        self._btn(bar, "Reload", self._tool_reload).pack(side="right", padx=(0, 6))
        self.tool_pop_btn = self._btn(bar, "\u2197 Pop out", self._tool_toggle_popout)
        if WEBVIEW_EMBEDS:
            self.tool_pop_btn.pack(side="right", padx=(0, 6))
        self.tool_send_btn = self._btn(bar, "Send copied rotation to Paste", self._tool_send_copied)
        self.tool_credit = tk.Label(t, text=TOOLS_CREDIT, bg=BG, fg=MUTED, font=self.f(9), anchor="w")
        self.tool_credit.pack(side="bottom", fill="x", padx=12, pady=(0, 6))
        self.tool_body = tk.Frame(t, bg=BG)
        self.tool_body.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        for key, label, url in TOOLS:
            f = tk.Frame(self.tool_body, bg=PANEL)
            msg = tk.Label(f, bg=PANEL, fg=MUTED, font=self.f(11), justify="center",
                           text=f"Loading {label}\u2026" if WEBVIEW_EMBEDS else
                           f"{label} opens in its own window.\nClick its button above to bring it back.")
            msg.place(relx=0.5, rely=0.45, anchor="center")
            f.msg = msg
            self.tool_frames[key] = f
        self.tool_hint = tk.Label(self.tool_body, bg=BG, fg=MUTED, font=self.f(11), justify="center",
                                  text="Pick a calculator above.")
        self.tool_hint.place(relx=0.5, rely=0.4, anchor="center")
        try:
            import webview  # noqa: F401
            self.tools_ok = True
        except Exception:
            self.tools_ok = False

    def _tools_shown(self):
        if not self.tool_current:
            self.show_tool(self.cfg.get("last_tool", TOOLS[0][0]))

    def show_tool(self, key):
        tool = next((t for t in TOOLS if t[0] == key), TOOLS[0])
        key, label, url = tool
        self.tool_current = key
        self.cfg["last_tool"] = key
        for k, b in self.tool_btns.items():
            b.configure(bg=ACCENT if k == key else PANEL, fg="white" if k == key else FG)
            if isinstance(b, FlatButton):
                b._colors = (ACCENT if k == key else PANEL, "white" if k == key else FG, ACCENT, "white")
        self.tool_hint.place_forget()
        self.tool_credit.configure(text=TOOL_CREDITS.get(key, TOOLS_CREDIT) +
                                   ("" if WEBVIEW_EMBEDS else "  \u00b7  opens in its own window"))
        if key == "rotmaker":
            self.tool_send_btn.pack(side="left")
        else:
            self.tool_send_btn.pack_forget()
        for k, f in self.tool_frames.items():
            if k == key:
                f.pack(fill="both", expand=True)
            else:
                f.pack_forget()
        frame = self.tool_frames[key]
        if not self.tools_ok:
            frame.msg.configure(fg=NOTE_FG, text=f"The built-in web view isn't available here.\n"
                                                 f"Use \u201cOpen in browser\u201d to open the {label}.")
            return
        proc = self.tool_procs.get(key)
        if key in self.tool_popped and not (proc and proc.poll() is None):
            self.tool_popped.discard(key)          # its window was closed: show it in the tab again
            proc = None
        self._tool_update_popbtn()
        if key in self.tool_popped:
            self._tool_popped_msg(key)
            return
        if proc and proc.poll() is None:
            return                       # already showing (or, on a Mac, its window is open)
        self._tool_start(key, popped=False)

    def _tool_start(self, key, popped):
        key, label, url = next(t for t in TOOLS if t[0] == key)
        frame = self.tool_frames[key]
        self.update_idletasks()
        parent = frame.winfo_id() if (WEBVIEW_EMBEDS and not popped) else 0
        try:
            env = clean_child_env()
            if self.cfg.get("block_ads"):
                env["RT_BLOCK_ADS"] = "1"
            if parent == 0 and self.cfg.get("popout_on_top"):
                env["RT_ON_TOP"] = "1"
            self.tool_procs[key] = subprocess.Popen(
                self_command() + ["--webview", url, str(parent), f"{label} \u2014 {APP_NAME}"],
                env=env, cwd=os.path.dirname(os.path.abspath(app_executable())))
            if popped:
                self.tool_popped.add(key)
                self._tool_popped_msg(key)
                self._tool_watch_popped()
            else:
                frame.msg.configure(fg=MUTED, text=f"Loading {label}\u2026" if WEBVIEW_EMBEDS else
                                    f"{label} is open in its own window.\nClose it there, then click its button "
                                    "to open it again.")
        except OSError as ex:
            frame.msg.configure(fg=NOTE_FG, text=f"Couldn't open the {label}: {ex}")
        self._tool_update_popbtn()

    # ---- pop a tool out into its own window (Windows; on a Mac tools always have their own window) ----
    def _tool_popped_msg(self, key):
        label = next(t[1] for t in TOOLS if t[0] == key)
        self.tool_frames[key].msg.configure(
            fg=MUTED, text=f"{label} is popped out in its own window.\n\n"
                           "Move it next to the game or onto another screen. Close that window,\n"
                           "or click \u201cBring back\u201d above, to show it here again.")

    def _tool_update_popbtn(self):
        popped = self.tool_current in self.tool_popped
        self.tool_pop_btn.configure(text="\u2199 Bring back" if popped else "\u2197 Pop out")

    def _tool_toggle_popout(self):
        key = self.tool_current
        if not key or not self.tools_ok:
            return
        proc = self.tool_procs.pop(key, None)
        if proc and proc.poll() is None:
            proc.terminate()
        if key in self.tool_popped:
            self.tool_popped.discard(key)
            self.after(300, lambda: self.show_tool(key))
        else:
            self.after(300, lambda: self._tool_start(key, popped=True))

    def _tool_watch_popped(self):
        """When a popped-out window is closed, put that tool back in the tab."""
        if getattr(self, "_tool_watching", False):
            return
        self._tool_watching = True

        def check():
            for key in list(self.tool_popped):
                proc = self.tool_procs.get(key)
                if not (proc and proc.poll() is None):
                    self.tool_popped.discard(key)
                    self.tool_procs.pop(key, None)
                    label = next(t[1] for t in TOOLS if t[0] == key)
                    self.tool_frames[key].msg.configure(fg=MUTED, text=f"Loading {label}\u2026")
                    if key == self.tool_current and self.nb.select() == str(self.tools_tab):
                        self.show_tool(key)
                    self._tool_update_popbtn()
            if self.tool_popped:
                self.after(700, check)
            else:
                self._tool_watching = False
        self.after(700, check)

    def _tool_send_copied(self):
        """Rotation Maker: take the rotation the user copied on the site and open it in the Paste tab."""
        try:
            clip = self.clipboard_get()
        except tk.TclError:
            clip = ""
        if not clip.strip():
            messagebox.showinfo(APP_NAME, "Nothing is copied yet.\n\nIn the Rotation Maker, copy your rotation "
                                          "(its copy or export button, or select the text and press Ctrl+C), "
                                          "then click this button again.", parent=self)
            return
        self.nb.select(self.paste_tab)
        self.paste_from_clipboard()

    def _toggle_block_ads(self):
        self.cfg["block_ads"] = bool(self.block_ads_var.get())
        save_cfg(self.cfg)
        # restart open calculators so the change applies
        for key, proc in list(self.tool_procs.items()):
            if proc.poll() is None:
                proc.terminate()
        self.tool_procs.clear()
        self.tool_popped.clear()
        self._tool_update_popbtn()
        if self.tool_current and self.nb.select() == str(self.tools_tab):
            self.after(600, lambda: self.show_tool(self.tool_current))

    def _toggle_popout_top(self):
        self.cfg["popout_on_top"] = bool(self.popout_top_var.get())
        save_cfg(self.cfg)
        # reopen the tool windows that are open so the change applies
        for key in [k for k, p in self.tool_procs.items() if p.poll() is None and
                    (k in self.tool_popped or not WEBVIEW_EMBEDS)]:
            self.tool_procs.pop(key).terminate()
            if WEBVIEW_EMBEDS:
                self.after(400, lambda k=key: self._tool_start(k, popped=True))
            elif key == self.tool_current:
                self.after(400, lambda k=key: self.show_tool(k))

    def _tool_reload(self):
        key = self.tool_current
        if not key:
            return
        proc = self.tool_procs.pop(key, None)
        if proc and proc.poll() is None:
            proc.terminate()
        if key in self.tool_popped:
            self.after(300, lambda: self._tool_start(key, popped=True))
        else:
            self.after(300, lambda: self.show_tool(key))

    def _tool_in_browser(self):
        import webbrowser
        key = self.tool_current or TOOLS[0][0]
        webbrowser.open(next(t[2] for t in TOOLS if t[0] == key))

    def on_close(self):
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        for proc in getattr(self, "tool_procs", {}).values():
            try:
                if proc.poll() is None:
                    proc.terminate()
            except Exception:
                pass
        self.cfg["geometry"] = self.geometry()
        save_cfg(self.cfg)
        self.destroy()


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    if len(sys.argv) > 2 and sys.argv[1] == "--webview":
        try:
            run_webview(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else 0,
                        sys.argv[4] if len(sys.argv) > 4 else APP_NAME)
        except BaseException:
            # keep a record: the calculator window has no console to show errors in
            import traceback
            text = traceback.format_exc()
            for path in (os.environ.get("RT_WEB_DIAG"), os.path.join(data_dir(), "calculator-error.log")):
                if path:
                    try:
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        with open(path, "a", encoding="utf-8") as f:
                            f.write(text + "\n")
                    except OSError:
                        pass
            raise
        return
    if len(sys.argv) > 3 and sys.argv[1] == "--selftest-update":
        # Used by the release build: can this running folder install update itself from a zip?
        with open(sys.argv[3], "w", encoding="utf-8") as f:
            try:
                zip_url = "file:///" + os.path.abspath(sys.argv[2]).replace("\\", "/").lstrip("/")
                cmd = install_update({"exe_url": zip_url, "zip_url": zip_url, "version": "test", "tag": "test"})
                app_dir = os.path.dirname(app_executable())
                backups = sum(n.endswith(".rtold") for _r, _d, fs in os.walk(app_dir) for n in fs)
                f.write(f"OK kind={install_kind()} restart={cmd} replaced_while_running={backups}\n")
            except Exception as ex:
                import traceback
                f.write(f"FAIL {ex}\n{traceback.format_exc()}")
        return
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest-network":
        # Used by the release build: can the packaged app reach GitHub over https?
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            try:
                rel = fetch_latest_release()
                f.write(f"OK latest={rel['tag']} asset={'yes' if rel['exe_url'] else 'no'}\n")
            except urllib.error.HTTPError as ex:
                # GitHub answered (e.g. rate limit on shared build machines): the secure connection works
                f.write(f"OK secure connection works (GitHub replied {ex.code})\n")
            except Exception as ex:
                f.write(f"FAIL {ex}\n")
        return
    start = sys.argv[1] if len(sys.argv) > 1 else None
    app = App(start)
    if os.environ.get("RT_OPEN_TOOL"):           # used by the release tests
        app.after(500, lambda: (app.nb.select(app.tools_tab), app.show_tool(os.environ["RT_OPEN_TOOL"])))
        if os.environ.get("RT_POPOUT_TOOL"):
            app.after(1500, lambda: app.show_tool(os.environ["RT_POPOUT_TOOL"]))
            app.after(2500, app._tool_toggle_popout)
    app.mainloop()


if __name__ == "__main__":
    main()
