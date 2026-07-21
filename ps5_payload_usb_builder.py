#!/usr/bin/env python3
"""
PS5 Payload USB Builder  ·  v1.6
================================
Desktop GUI for building a payload USB folder with autoload.txt.

v1.6 is a visual overhaul (same features as 1.5):
- Crisp on high-DPI Windows screens (no more blurry scaling)
- Real checkbox graphics, coloured release-channel dots, no emoji icons
- Cleaner dark theme, flat buttons with hover states, gradient accent line
- Live filter box for the source list
- Numbered load sequence with striped rows and an empty-state hint
- Double-click a sequence row to edit its delay, Space toggles a checkbox

Functionality:
- Lists the payload repos in sources.json (next to the .py / .exe) without
  using the network. A source's releases are fetched from GitHub / Gitea only
  when you click or expand it.
- Every release shows its release date (MM/DD/YYYY) in a "Released" column.
- Shows a description of each source (click any row).
- Expand .zip assets to pick individual files (usually the .elf).
- "Build USB Folder" downloads everything and writes autoload.txt:

      !1000
      some_payload.elf

Only uses the Python standard library (tkinter, urllib, zipfile, json).

sources.json lives next to the script (or the .exe). A source may carry its
own text, used instead of the repo's:

      {"name": "ftpsrv", "type": "github", "owner": "ps5-payload-dev",
       "repo": "ftpsrv", "description": "FTP server for moving files"}
"""

import io
import json
import os
import queue
import re
import shutil
import sys
import threading
import tempfile
import time
import webbrowser
import zipfile
import urllib.request
import urllib.error
from datetime import datetime

# Crisp rendering on high-DPI Windows displays (must run before Tk starts)
if sys.platform == "win32":
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter import font as tkfont

# ---------------------------------------------------------------------------
# Paths  (works for both .py and frozen .exe via PyInstaller etc.)
# ---------------------------------------------------------------------------
def _app_dir():
    """Directory that contains the script / exe (and ideally sources.json)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _resource_path(name):
    """Locate a data file next to the app, or inside a PyInstaller bundle."""
    candidate = os.path.join(_app_dir(), name)
    if os.path.isfile(candidate):
        return candidate
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = os.path.join(meipass, name)
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(_app_dir(), name)


# ---------------------------------------------------------------------------
# Source definitions  (loaded from sources.json next to the app)
# ---------------------------------------------------------------------------
DEFAULT_SOURCES = [
    {"name": "BackPork", "type": "github", "owner": "BestPig", "repo": "BackPork"},
    {"name": "CheatRunner", "type": "github", "owner": "notmaj0r", "repo": "CheatRunner",
     "tags_fallback": True},
    {"name": "elfldr", "type": "github", "owner": "ps5-payload-dev", "repo": "elfldr"},
    {"name": "etaHEN", "type": "github", "owner": "etaHEN", "repo": "etaHEN"},
    {"name": "ftpsrv", "type": "github", "owner": "ps5-payload-dev", "repo": "ftpsrv"},
    {"name": "garlic-savemgr", "type": "gitea", "base": "https://git.etawen.dev",
     "owner": "earthonion", "repo": "garlic-savemgr"},
    {"name": "HearBridge PS5", "type": "github", "owner": "x-f1reball-x", "repo": "hearbridge-ps5"},
    {"name": "klogsrv", "type": "github", "owner": "ps5-payload-dev", "repo": "klogsrv"},
    {"name": "KeepAwake", "type": "github", "owner": "mortyzip", "repo": "keepawake"},
    {"name": "kstuff", "type": "github", "owner": "EchoStretch", "repo": "kstuff"},
    {"name": "kstuff-lite (drakmor)", "type": "github", "owner": "drakmor", "repo": "kstuff-lite"},
    {"name": "kstuff-lite (EchoStretch)", "type": "github", "owner": "EchoStretch", "repo": "kstuff-lite"},
    {"name": "kstuff-ng", "type": "github", "owner": "EchoStretch", "repo": "kstuff-ng"},
    {"name": "kstuff-toggle", "type": "github", "owner": "EchoStretch", "repo": "kstuff-toggle"},
    {"name": "nanoDNS", "type": "github", "owner": "drakmor", "repo": "nanoDNS"},
    {"name": "octet", "type": "github", "owner": "sub0x00001", "repo": "octet"},
    {"name": "OmniPad-CE", "type": "github", "owner": "jpemendonca", "repo": "OmniPad-CE"},
    {"name": "onionHEN", "type": "github", "owner": "aydencharles", "repo": "onionHEN"},
    {"name": "PIZZA-HEN", "type": "github", "owner": "Michele-M-Media", "repo": "PIZZA-HEN"},
    {"name": "pldmgr", "type": "github", "owner": "itsPLK", "repo": "ps5-payload-manager"},
    {"name": "ps-patch-system", "type": "github", "owner": "illusionyy", "repo": "ps-patch-system"},
    {"name": "PS-Game-Patch (patch XML)", "type": "github", "owner": "illusionyy", "repo": "PS-Game-Patch"},
    {"name": "ps5-app-dumper", "type": "github", "owner": "EchoStretch", "repo": "ps5-app-dumper"},
    {"name": "ps5-dump-forge", "type": "github", "owner": "quer3q", "repo": "ps5-dump-forge"},
    {"name": "ps5-linux-loader", "type": "github", "owner": "ps5-linux", "repo": "ps5-linux-loader"},
    {"name": "ps5-mvfg", "type": "github", "owner": "Swordpdf", "repo": "ps5-mvfg"},
    {"name": "ps5-patchdl", "type": "github", "owner": "knutwurst", "repo": "ps5-patchdl"},
    {"name": "ps5-webkit-autoloader", "type": "github", "owner": "itsPLK", "repo": "ps5-webkit-autoloader"},
    {"name": "ps5-web-file-manager", "type": "github", "owner": "owendswang", "repo": "ps5-web-file-manager"},
    {"name": "ps5debug-NG", "type": "github", "owner": "OpenSourcereR-dev", "repo": "ps5debug-NG"},
    {"name": "ps5upload", "type": "github", "owner": "phantomptr", "repo": "ps5upload"},
    {"name": "PS5-Lapy-JB-Daemon", "type": "github", "owner": "itsPLK", "repo": "PS5-Lapy-JB-Daemon"},
    {"name": "shsrv", "type": "github", "owner": "ps5-payload-dev", "repo": "shsrv"},
    {"name": "ShadowMountPlus", "type": "github", "owner": "drakmor", "repo": "ShadowMountPlus"},
    {"name": "websrv", "type": "github", "owner": "ps5-payload-dev", "repo": "websrv"},
    {"name": "zftpd", "type": "github", "owner": "seregonwar", "repo": "zftpd"},
]

LOAD_INFO = {"path": None, "error": None, "fallback": False}


def load_sources():
    """Load SOURCES from sources.json. Falls back to built-in defaults.
    Always returns the list sorted alphabetically by name (case-insensitive).
    The outcome is recorded in LOAD_INFO so the GUI can show it.
    """
    path = _resource_path("sources.json")
    LOAD_INFO.update(path=path, error=None, fallback=False)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, list) or not data:
            raise ValueError("sources.json must be a non-empty JSON array")
        for i, s in enumerate(data):
            if not isinstance(s, dict) or "name" not in s or "type" not in s:
                raise ValueError(f"sources.json[{i}] missing required keys (name, type)")
    except FileNotFoundError:
        LOAD_INFO.update(error="file not found", fallback=True)
        print(f"[warn] sources.json not found at {path} – using built-in defaults", file=sys.stderr)
        data = list(DEFAULT_SOURCES)
    except Exception as e:  # noqa: BLE001
        LOAD_INFO.update(error=str(e), fallback=True)
        print(f"[warn] failed to load sources.json ({e}) – using built-in defaults", file=sys.stderr)
        data = list(DEFAULT_SOURCES)

    data.sort(key=lambda s: s.get("name", "").lower())
    return data


SOURCES = load_sources()

USER_AGENT = "ps5-payload-usb-builder/1.6"
VERSION = "1.6"

# Never written to autoload.txt: these are not loadable payloads.
NOT_PAYLOAD_EXTS = {".zip", ".xml", ".json", ".md", ".txt"}

INTERESTING_EXTS = {".elf", ".bin", ".self", ".prx", ".js", ".xml", ".json"}

# Descriptions are cached on disk: GitHub only allows 60 anonymous API calls
# per hour, shared with the release lists.
DESC_CACHE_PATH = os.path.join(os.path.expanduser("~"), ".ps5_usb_builder_descriptions.json")
DESC_CACHE_TTL = 7 * 24 * 3600
DESC_MAX_LEN = 320

# ---------------------------------------------------------------------------
# Colour palette
# ---------------------------------------------------------------------------
C = {
    "bg":        "#0b0e14",   # window
    "bg2":       "#121722",   # cards
    "bg3":       "#18202e",   # raised areas
    "bg4":       "#1f2938",   # hover / stripes
    "fg":        "#e8edf5",
    "fg_dim":    "#9aa6b8",
    "fg_muted":  "#667389",
    "accent":    "#4c8dff",
    "accent_h":  "#6ba1ff",
    "accent_p":  "#3a76e0",
    "accent2":   "#8b5cf6",
    "success":   "#2fbf71",
    "success_h": "#3fd283",
    "success_p": "#25a15e",
    "warning":   "#e3a93a",
    "error":     "#f0616d",
    "border":    "#232c3b",
    "sel":       "#1b355f",
    "btn":       "#1c2434",
    "btn_h":     "#26324a",
    "btn_p":     "#2f3d5a",
    "input_bg":  "#0d1119",
    "log_bg":    "#080a10",
}

# Fonts are resolved once the Tk root exists (see App._resolve_fonts)
F = {
    "ui": ("Segoe UI", 10), "ui_b": ("Segoe UI Semibold", 10), "small": ("Segoe UI", 9),
    "small_b": ("Segoe UI Semibold", 9), "title": ("Segoe UI Semibold", 15),
    "h2": ("Segoe UI Semibold", 11), "mono": ("Consolas", 9),
}

# ---------------------------------------------------------------------------
# Networking helpers (worker threads only)
# ---------------------------------------------------------------------------

def http_get_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json, application/json",
    })
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_get_bytes(url, progress_cb=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = resp.headers.get("Content-Length")
        total = int(total) if total else None
        data = io.BytesIO()
        read = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            data.write(chunk)
            read += len(chunk)
            if progress_cb:
                progress_cb(read, total)
        if total is not None and read != total:
            raise IOError(f"incomplete download ({read} of {total} bytes)")
        return data.getvalue()


def format_release_date(iso):
    """ISO-8601 timestamp -> American date (MM/DD/YYYY) in local time."""
    if not iso:
        return ""
    try:
        s = str(iso).strip()
        if s.endswith(("Z", "z")):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%m/%d/%Y")
    except (ValueError, OSError):
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(iso))
        return f"{m.group(2)}/{m.group(3)}/{m.group(1)}" if m else ""


def normalize_release(rel):
    assets = []
    for a in rel.get("assets", []) or []:
        assets.append({
            "name": a.get("name"),
            "size": a.get("size", 0),
            "url": a.get("browser_download_url") or a.get("url"),
        })
    raw_date = (rel.get("published_at") or rel.get("created_at")
                or rel.get("created") or "")
    return {
        "tag": rel.get("tag_name") or rel.get("name") or "unknown",
        "name": rel.get("name") or rel.get("tag_name") or "unknown",
        "prerelease": bool(rel.get("prerelease")),
        "draft": bool(rel.get("draft")),
        "date": format_release_date(raw_date),
        "assets": assets,
    }


def fetch_source_releases(source):
    if source["type"] == "github":
        url = f"https://api.github.com/repos/{source['owner']}/{source['repo']}/releases?per_page=100"
    elif source["type"] == "gitea":
        base = source["base"].rstrip("/")
        url = f"{base}/api/v1/repos/{source['owner']}/{source['repo']}/releases?limit=50"
    else:
        raise ValueError(f"unknown source type {source['type']}")

    raw = http_get_json(url)
    releases = [normalize_release(r) for r in raw]
    releases = [r for r in releases if r["assets"]]

    if releases or not source.get("tags_fallback"):
        return releases

    tags_url = f"https://api.github.com/repos/{source['owner']}/{source['repo']}/tags"
    tags = http_get_json(tags_url)
    fallback = []
    for t in tags:
        fallback.append({
            "tag": t.get("name", "unknown"),
            "name": f"{t.get('name')} (source only, no binary release)",
            "prerelease": False,
            "draft": False,
            "date": "",
            "assets": [{
                "name": f"{t.get('name')}-source.zip",
                "size": 0,
                "url": t.get("zipball_url"),
            }],
        })
    return fallback


# ---------------------------------------------------------------------------
# Source descriptions
# ---------------------------------------------------------------------------

def repo_page_url(source):
    """Web page for a source (also used as its cache key)."""
    if source.get("type") == "gitea":
        base = str(source.get("base", "")).rstrip("/")
    else:
        base = "https://github.com"
    return f"{base}/{source.get('owner', '')}/{source.get('repo', '')}"


def readme_summary(text):
    """First paragraph of ordinary prose in a Markdown README, as plain text."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"^(```|~~~).*?^\1", "\n", text, flags=re.S | re.M)
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = []
        for line in block.split("\n"):
            line = line.strip()
            if re.match(r"^(=+|-+)$", line):
                lines = []
                continue
            if line.startswith(("#", "|")):
                continue
            line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)
            line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
            line = re.sub(r"<[^>]+>", "", line)
            line = re.sub(r"^(>|[-*+]\s)\s*", "", line)
            line = re.sub(r"\*\*|__|`", "", line).strip()
            if line:
                lines.append(line)
        summary = " ".join(lines)
        if len(summary) >= 25:
            return summary
    return ""


def fetch_description(source):
    """Repo description, falling back to the README. Returns "" if neither."""
    owner, repo = source["owner"], source["repo"]
    if source["type"] == "github":
        api = f"https://api.github.com/repos/{owner}/{repo}"
        readme = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/README.md"
    elif source["type"] == "gitea":
        api = f"{source['base'].rstrip('/')}/api/v1/repos/{owner}/{repo}"
        readme = f"{api}/raw/README.md"
    else:
        raise ValueError(f"unknown source type {source['type']}")

    desc = (http_get_json(api).get("description") or "").strip()
    if desc:
        return desc
    try:
        return readme_summary(http_get_bytes(readme).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ""
        raise


class DescriptionStore:
    """Thread-safe, disk-backed description lookup."""

    def __init__(self, path=DESC_CACHE_PATH):
        self.path = path
        self.lock = threading.Lock()
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.data = json.load(f)
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}

    def get(self, source):
        own = str(source.get("description") or "").strip()
        if own:
            return own
        key = repo_page_url(source)
        with self.lock:
            entry = self.data.get(key)
        if entry and time.time() - entry.get("time", 0) < DESC_CACHE_TTL:
            return entry.get("text", "")
        try:
            text = fetch_description(source)
        except Exception:
            if entry:
                return entry.get("text", "")
            raise
        if len(text) > DESC_MAX_LEN:
            text = text[:DESC_MAX_LEN].rsplit(" ", 1)[0] + "…"
        with self.lock:
            self.data[key] = {"text": text, "time": time.time()}
            try:
                with open(self.path, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, indent=2)
            except OSError:
                pass
        return text


# ---------------------------------------------------------------------------
# Small UI helpers
# ---------------------------------------------------------------------------

def _lerp_color(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Tooltip:
    def __init__(self, widget, text, delay=450):
        self.widget = widget
        self.text = text
        self.delay = delay
        self._id = None
        self._tip = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _=None):
        self._hide()
        self._id = self.widget.after(self.delay, self._show)

    def _show(self):
        if self._tip:
            return
        x = self.widget.winfo_rootx() + 16
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self._tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.configure(bg=C["border"])
        frame = tk.Frame(tw, bg=C["bg4"], padx=1, pady=1)
        frame.pack(padx=1, pady=1)
        tk.Label(frame, text=self.text, justify="left", bg=C["bg4"], fg=C["fg"],
                 font=F["small"], padx=10, pady=6, wraplength=300).pack()

    def _hide(self, _=None):
        if self._id:
            self.widget.after_cancel(self._id)
            self._id = None
        if self._tip:
            self._tip.destroy()
            self._tip = None


class GradientLine(tk.Canvas):
    """Thin horizontal accent → accent2 gradient under the header."""

    def __init__(self, parent, height=3, c1=None, c2=None):
        super().__init__(parent, height=height, highlightthickness=0, bd=0, bg=C["bg"])
        self.c1, self.c2 = c1 or C["accent"], c2 or C["accent2"]
        self.bind("<Configure>", self._draw)

    def _draw(self, _=None):
        self.delete("all")
        w, h = max(self.winfo_width(), 2), int(self["height"])
        step = 3
        for x in range(0, w, step):
            self.create_rectangle(x, 0, x + step, h, width=0,
                                  fill=_lerp_color(self.c1, self.c2, x / w))


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.sc = max(1.0, self.winfo_fpixels("1i") / 96.0)   # DPI scale factor
        self._resolve_fonts()

        self.title(f"PS5 Payload USB Builder  ·  v{VERSION}")
        self.geometry(f"{self.S(1300)}x{self.S(780)}")
        self.minsize(self.S(1020), self.S(640))
        self.configure(bg=C["bg"])

        self.work_q = queue.Queue()
        self.node_data = {}
        self.checked = {}
        self.zip_cache = {}
        self.seq_items = []
        self.source_nodes = []
        self._building = False
        self.desc_store = DescriptionStore()
        self.descriptions = {}
        self._shown_source = None

        self._make_images()
        self._setup_styles()
        self._build_ui()
        self.after(80, self._poll_queue)
        self.after(180, self._show_ready)
        self.after(200, self._log_source_load)

    # -- scaling / fonts / images -----------------------------------------

    def S(self, n):
        return int(round(n * self.sc))

    def _resolve_fonts(self):
        fams = set(tkfont.families())

        def pick(*names, default):
            for n in names:
                if n in fams:
                    return n
            return default

        ui = pick("Segoe UI", "SF Pro Text", "Helvetica Neue", "Inter", "Ubuntu",
                  "Noto Sans", "DejaVu Sans", default="TkDefaultFont")
        semi = pick("Segoe UI Semibold", default=ui)
        bold = "bold" if semi == ui else ""
        mono = pick("Cascadia Code", "Cascadia Mono", "Consolas", "SF Mono", "Menlo",
                    "DejaVu Sans Mono", "Courier New", default="TkFixedFont")

        def f(fam, size, weight=""):
            return (fam, size, weight) if weight else (fam, size)

        F.update({
            "ui": f(ui, 10), "ui_b": f(semi, 10, bold), "small": f(ui, 9),
            "small_b": f(semi, 9, bold), "title": f(semi, 16, bold),
            "h2": f(semi, 11, bold), "mono": f(mono, 9),
        })

    def _make_images(self):
        """Draw checkbox and dot images with PhotoImage so no assets are needed."""
        k = max(1, round(self.sc))
        n = 18

        def box(fill, border, tick=False):
            img = tk.PhotoImage(width=n, height=n)
            # rounded rectangle: two overlapping rects leave the corners transparent
            img.put(border, to=(3, 2, n - 3, n - 2))
            img.put(border, to=(2, 3, n - 2, n - 3))
            img.put(fill, to=(4, 3, n - 4, n - 3))
            img.put(fill, to=(3, 4, n - 3, n - 4))
            if tick:
                pts = [(5, 9), (6, 10), (7, 11), (8, 12), (9, 11), (10, 10),
                       (11, 9), (12, 8), (13, 7)]
                for x, y in pts:
                    img.put("#ffffff", to=(x, y, x + 1, y + 2))
            return img.zoom(k) if k > 1 else img

        def dot(color, d=10):
            img = tk.PhotoImage(width=n, height=n)
            c, r = (n - 1) / 2, d / 2
            for y in range(n):
                for x in range(n):
                    if (x - c) ** 2 + (y - c) ** 2 <= r * r:
                        img.put(color, to=(x, y))
            return img.zoom(k) if k > 1 else img

        blank = tk.PhotoImage(width=n, height=n)
        self.img = {
            "off": box(C["input_bg"], "#46536b"),
            "on": box(C["accent"], C["accent"], tick=True),
            "release": dot(C["success"]),
            "prerelease": dot(C["warning"]),
            "draft": dot(C["error"]),
            "blank": blank.zoom(k) if k > 1 else blank,
        }

    # -- styling -----------------------------------------------------------

    def _setup_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.style = style

        style.configure(".", background=C["bg"], foreground=C["fg"],
                        fieldbackground=C["input_bg"], borderwidth=0,
                        focuscolor=C["accent"], font=F["ui"])

        style.configure("TFrame", background=C["bg"])
        style.configure("Card.TFrame", background=C["bg2"])
        style.configure("Header.TFrame", background=C["bg"])

        style.configure("TLabel", background=C["bg"], foreground=C["fg"], font=F["ui"])
        style.configure("Title.TLabel", background=C["bg"], foreground=C["fg"], font=F["title"])
        style.configure("Sub.TLabel", background=C["bg"], foreground=C["fg_dim"], font=F["small"])
        style.configure("Dim.TLabel", background=C["bg2"], foreground=C["fg_dim"], font=F["small"])
        style.configure("CardTitle.TLabel", background=C["bg2"], foreground=C["fg"], font=F["h2"])
        style.configure("Badge.TLabel", background=C["bg4"], foreground=C["fg_dim"],
                        font=F["small"], padding=(8, 2))
        style.configure("Status.TLabel", background=C["bg"], foreground=C["fg_dim"], font=F["small"])

        pad = (self.S(12), self.S(7))

        def button(name, bg, hover, press, fg="#ffffff", font=None, padding=pad,
                   disabled_bg=None):
            style.configure(name, background=bg, foreground=fg, borderwidth=0,
                            bordercolor=bg, lightcolor=bg, darkcolor=bg,
                            focusthickness=0, focuscolor=bg, padding=padding,
                            font=font or F["small_b"], relief="flat")
            style.map(name,
                      background=[("disabled", disabled_bg or C["bg3"]),
                                  ("pressed", press), ("active", hover)],
                      bordercolor=[("disabled", disabled_bg or C["bg3"]),
                                   ("pressed", press), ("active", hover)],
                      lightcolor=[("pressed", press), ("active", hover)],
                      darkcolor=[("pressed", press), ("active", hover)],
                      foreground=[("disabled", C["fg_muted"])])

        button("TButton", C["btn"], C["btn_h"], C["btn_p"], fg=C["fg"])
        button("Ghost.TButton", C["bg3"], C["btn_h"], C["btn_p"], fg=C["fg_dim"],
               padding=(self.S(10), self.S(5)))
        button("Accent.TButton", C["accent"], C["accent_h"], C["accent_p"],
               font=F["ui_b"], padding=(self.S(14), self.S(8)), disabled_bg=C["bg4"])
        button("Success.TButton", C["success"], C["success_h"], C["success_p"],
               font=F["h2"], padding=(self.S(14), self.S(11)), disabled_bg=C["bg4"])
        style.configure("Ghost.TButton", bordercolor=C["bg3"])

        style.configure("TEntry", fieldbackground=C["input_bg"], foreground=C["fg"],
                        insertcolor=C["fg"], bordercolor=C["border"],
                        lightcolor=C["border"], darkcolor=C["border"],
                        borderwidth=1, padding=(self.S(8), self.S(6)))
        style.map("TEntry",
                  fieldbackground=[("focus", C["input_bg"])],
                  bordercolor=[("focus", C["accent"])],
                  lightcolor=[("focus", C["accent"])],
                  darkcolor=[("focus", C["accent"])])

        for name in ("Treeview",):
            style.configure(name, background=C["bg2"], foreground=C["fg"],
                            fieldbackground=C["bg2"], borderwidth=0,
                            rowheight=self.S(28), font=F["ui"])
        style.configure("Treeview.Heading", background=C["bg3"], foreground=C["fg_dim"],
                        borderwidth=0, relief="flat", font=F["small_b"],
                        padding=(self.S(10), self.S(7)))
        style.map("Treeview",
                  background=[("selected", C["sel"])],
                  foreground=[("selected", "#ffffff")])
        style.map("Treeview.Heading", background=[("active", C["bg4"])])
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

        style.configure("Vertical.TScrollbar", background=C["bg4"], troughcolor=C["bg2"],
                        bordercolor=C["bg2"], lightcolor=C["bg4"], darkcolor=C["bg4"],
                        arrowcolor=C["fg_muted"], arrowsize=self.S(12), gripcount=0,
                        borderwidth=0)
        style.map("Vertical.TScrollbar",
                  background=[("pressed", C["btn_p"]), ("active", C["btn_h"])])

        style.configure("Horizontal.TProgressbar", background=C["accent"],
                        troughcolor=C["bg3"], bordercolor=C["bg3"],
                        lightcolor=C["accent"], darkcolor=C["accent"], thickness=self.S(4))
        style.configure("TSeparator", background=C["border"])

    # -- UI construction ---------------------------------------------------

    def _card(self, parent):
        return tk.Frame(parent, bg=C["bg2"], highlightthickness=1,
                        highlightbackground=C["border"], highlightcolor=C["border"])

    def _draw_logo(self, parent):
        s = self.S(42)
        cv = tk.Canvas(parent, width=s, height=s, bg=C["bg"], highlightthickness=0, bd=0)
        r = self.S(10)

        def rrect(x1, y1, x2, y2, rad, **kw):
            pts = [x1 + rad, y1, x2 - rad, y1, x2, y1, x2, y1 + rad, x2, y2 - rad, x2, y2,
                   x2 - rad, y2, x1 + rad, y2, x1, y2, x1, y2 - rad, x1, y1 + rad, x1, y1]
            return cv.create_polygon(pts, smooth=True, **kw)

        rrect(1, 1, s - 1, s - 1, r, fill=C["accent"], outline="")
        u = s / 42.0
        bolt = [(24, 7), (12, 23), (20, 23), (17, 35), (30, 18), (22, 18), (24, 7)]
        cv.create_polygon([c * u for p in bolt for c in p], fill="#ffffff", outline="")
        return cv

    def _build_ui(self):
        # ── Header ──────────────────────────────────────────────────────
        header = ttk.Frame(self, style="Header.TFrame")
        header.pack(fill=tk.X, padx=self.S(20), pady=(self.S(16), self.S(12)))

        self._draw_logo(header).pack(side=tk.LEFT, padx=(0, self.S(14)))
        titles = ttk.Frame(header, style="Header.TFrame")
        titles.pack(side=tk.LEFT)
        ttk.Label(titles, text="PS5 Payload USB Builder", style="Title.TLabel").pack(anchor="w")
        ttk.Label(titles, text="Pick payloads, order them, build your autoload USB folder",
                  style="Sub.TLabel").pack(anchor="w", pady=(2, 0))

        ttk.Label(header, text=f"v{VERSION}", style="Badge.TLabel").pack(side=tk.RIGHT)

        GradientLine(self).pack(fill=tk.X)

        # ── Status bar (packed first so it stays at the bottom) ─────────
        status = tk.Frame(self, bg=C["bg"])
        status.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Frame(status, bg=C["border"], height=1).pack(fill=tk.X)
        sin = tk.Frame(status, bg=C["bg"])
        sin.pack(fill=tk.X, padx=self.S(20), pady=self.S(6))
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(sin, textvariable=self.status_var, style="Status.TLabel").pack(side=tk.LEFT)
        self.src_status = ttk.Label(sin, text="", style="Status.TLabel")
        self.src_status.pack(side=tk.RIGHT)

        # ── Body ────────────────────────────────────────────────────────
        body = tk.Frame(self, bg=C["bg"])
        body.pack(fill=tk.BOTH, expand=True, padx=self.S(16), pady=self.S(14))

        pane = tk.PanedWindow(body, orient=tk.HORIZONTAL, bg=C["bg"], bd=0,
                              sashwidth=self.S(10), sashrelief="flat", opaqueresize=True)
        pane.pack(fill=tk.BOTH, expand=True)

        left = self._card(pane)
        right = self._card(pane)
        pane.add(left, stretch="always", minsize=self.S(560))
        pane.add(right, stretch="always", minsize=self.S(380))

        self._build_left(left)
        self._build_right(right)

        self.after(50, lambda: pane.sash_place(0, int(pane.winfo_width() * 0.6), 0))

    # ---- left card -------------------------------------------------------

    def _build_left(self, card):
        top = ttk.Frame(card, style="Card.TFrame")
        top.pack(fill=tk.X, padx=self.S(14), pady=(self.S(14), self.S(8)))
        ttk.Label(top, text="Payload Sources", style="CardTitle.TLabel").pack(side=tk.LEFT)

        self.add_btn = ttk.Button(top, text="Add checked to sequence  →",
                                  command=self.add_checked_to_sequence, style="Accent.TButton")
        self.add_btn.pack(side=tk.RIGHT)
        Tooltip(self.add_btn, "Add all checked assets / zip members to the load sequence")

        self.refresh_btn = ttk.Button(top, text="Refresh", command=self.refresh_all,
                                      style="Ghost.TButton")
        self.refresh_btn.pack(side=tk.RIGHT, padx=(0, self.S(8)))
        Tooltip(self.refresh_btn, "Re-read sources.json and forget fetched release lists")

        # filter row
        frow = ttk.Frame(card, style="Card.TFrame")
        frow.pack(fill=tk.X, padx=self.S(14), pady=(0, self.S(10)))
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self._apply_filter())
        fe = ttk.Entry(frow, textvariable=self.filter_var)
        fe.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.count_lbl = ttk.Label(frow, text="", style="Dim.TLabel")
        self.count_lbl.pack(side=tk.RIGHT, padx=(self.S(10), 0))
        ttk.Label(frow, text="Filter", style="Dim.TLabel").pack(side=tk.LEFT, padx=(0, self.S(8)),
                                                                before=fe)

        # description panel (packed to the bottom before the tree so it keeps its space)
        desc = tk.Frame(card, bg=C["bg3"], padx=self.S(14), pady=self.S(10))
        desc.pack(side=tk.BOTTOM, fill=tk.X, padx=self.S(14), pady=(self.S(8), self.S(14)))
        dh = tk.Frame(desc, bg=C["bg3"])
        dh.pack(fill=tk.X)
        self.desc_title = tk.Label(dh, text="About this source", bg=C["bg3"], fg=C["fg"],
                                   font=F["ui_b"], anchor="w")
        self.desc_title.pack(side=tk.LEFT)
        self.repo_btn = ttk.Button(dh, text="Open repo page", command=self.open_repo_page,
                                   style="Ghost.TButton", state="disabled")
        self.repo_btn.pack(side=tk.RIGHT)
        self.desc_text = tk.Label(desc, text="Click a source to see its description.",
                                  bg=C["bg3"], fg=C["fg_dim"], font=F["small"],
                                  justify="left", anchor="nw", height=3)
        self.desc_text.pack(fill=tk.X, pady=(self.S(6), 0))
        self.desc_text.bind("<Configure>", lambda e: self.desc_text.configure(
            wraplength=max(200, e.width - 8)))

        # tree
        tf = tk.Frame(card, bg=C["bg2"])
        tf.pack(fill=tk.BOTH, expand=True, padx=self.S(14))

        self.tree = ttk.Treeview(tf, columns=("info", "date"), displaycolumns=("date", "info"),
                                 show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Source / Release / Asset", anchor="w")
        self.tree.heading("date", text="Released", anchor="w")
        self.tree.heading("info", text="Description / Info", anchor="w")
        self.tree.column("#0", width=self.S(300), minwidth=self.S(220), stretch=False)
        self.tree.column("date", width=self.S(100), minwidth=self.S(90), stretch=False)
        self.tree.column("info", width=self.S(340), minwidth=self.S(150))

        self.tree.tag_configure("source", font=F["ui_b"])
        self.tree.tag_configure("release", foreground=C["fg"])
        self.tree.tag_configure("prerelease", foreground=C["warning"])
        self.tree.tag_configure("draft", foreground=C["error"])
        self.tree.tag_configure("dim", foreground=C["fg_dim"])
        self.tree.tag_configure("error", foreground=C["error"])

        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<<TreeviewOpen>>", self._on_tree_open)
        self.tree.bind("<space>", self._on_tree_space)

        self._populate_sources()

    # ---- right card ------------------------------------------------------

    def _build_right(self, card):
        top = ttk.Frame(card, style="Card.TFrame")
        top.pack(fill=tk.X, padx=self.S(14), pady=(self.S(14), self.S(8)))
        ttk.Label(top, text="Load Sequence", style="CardTitle.TLabel").pack(side=tk.LEFT)
        self.seq_count_lbl = ttk.Label(top, text="0 items", style="Badge.TLabel")
        self.seq_count_lbl.pack(side=tk.RIGHT)

        sf = tk.Frame(card, bg=C["bg2"])
        sf.pack(fill=tk.BOTH, expand=True, padx=self.S(14))

        self.seq_tree = ttk.Treeview(sf, columns=("delay", "src"), show="tree headings",
                                     height=8, selectmode="browse")
        self.seq_tree.heading("#0", text="Payload", anchor="w")
        self.seq_tree.heading("delay", text="Delay (ms)", anchor="center")
        self.seq_tree.heading("src", text="From", anchor="w")
        self.seq_tree.column("#0", width=self.S(210), minwidth=self.S(120))
        self.seq_tree.column("delay", width=self.S(90), anchor="center", minwidth=self.S(70),
                             stretch=False)
        self.seq_tree.column("src", width=self.S(130), minwidth=self.S(80))
        self.seq_tree.tag_configure("odd", background=C["bg2"])
        self.seq_tree.tag_configure("even", background="#151b28")
        self.seq_tree.bind("<Double-1>", lambda e: self.edit_delay())

        svsb = ttk.Scrollbar(sf, orient="vertical", command=self.seq_tree.yview)
        self.seq_tree.configure(yscrollcommand=svsb.set)
        self.seq_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        svsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.seq_empty = tk.Label(
            sf, text="No payloads yet\nTick files on the left, then press\n“Add checked to sequence”",
            bg=C["bg2"], fg=C["fg_muted"], font=F["small"], justify="center")
        self.seq_empty.place(relx=0.5, rely=0.55, anchor="center")

        sb = ttk.Frame(card, style="Card.TFrame")
        sb.pack(fill=tk.X, padx=self.S(14), pady=(self.S(8), self.S(10)))
        for text, cmd, tip in [
            ("Move up", lambda: self.move_seq(-1), "Move selected payload earlier"),
            ("Move down", lambda: self.move_seq(1), "Move selected payload later"),
            ("Edit delay", self.edit_delay, "Edit delay before this payload (double-click works too)"),
            ("Remove", self.remove_seq, "Remove selected payload from the sequence"),
        ]:
            b = ttk.Button(sb, text=text, command=cmd, style="Ghost.TButton")
            b.pack(side=tk.LEFT, padx=(0, self.S(6)))
            Tooltip(b, tip)

        tk.Frame(card, bg=C["border"], height=1).pack(fill=tk.X, padx=self.S(14))

        # output folder
        of = ttk.Frame(card, style="Card.TFrame")
        of.pack(fill=tk.X, padx=self.S(14), pady=(self.S(12), 0))
        ttk.Label(of, text="Output folder", style="Dim.TLabel").pack(anchor="w")
        row = ttk.Frame(of, style="Card.TFrame")
        row.pack(fill=tk.X, pady=(self.S(5), 0))
        self.outdir_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "ps5_autoloader"))
        ttk.Entry(row, textvariable=self.outdir_var).pack(side=tk.LEFT, fill=tk.X, expand=True,
                                                          padx=(0, self.S(8)))
        bb = ttk.Button(row, text="Browse…", command=self.pick_outdir, style="Ghost.TButton")
        bb.pack(side=tk.LEFT)
        Tooltip(bb, "Choose where payloads and autoload.txt will be written")

        self.build_btn = ttk.Button(card, text="Build USB Folder", command=self.build_usb,
                                    style="Success.TButton")
        self.build_btn.pack(fill=tk.X, padx=self.S(14), pady=(self.S(14), self.S(8)))
        Tooltip(self.build_btn, "Download selected payloads and write autoload.txt")

        self.progress = ttk.Progressbar(card, mode="indeterminate", style="Horizontal.TProgressbar")

        # log
        lh = ttk.Frame(card, style="Card.TFrame")
        lh.pack(fill=tk.X, padx=self.S(14), pady=(self.S(4), self.S(4)))
        ttk.Label(lh, text="Log", style="Dim.TLabel").pack(side=tk.LEFT)
        ttk.Button(lh, text="Clear", command=self._clear_log,
                   style="Ghost.TButton").pack(side=tk.RIGHT)

        lf = tk.Frame(card, bg=C["border"], padx=1, pady=1)
        lf.pack(fill=tk.BOTH, expand=True, padx=self.S(14), pady=(0, self.S(14)))
        self.log = tk.Text(lf, height=7, wrap="word", state="disabled", bg=C["log_bg"],
                           fg=C["fg_dim"], insertbackground=C["fg"], font=F["mono"],
                           relief="flat", bd=0, padx=self.S(10), pady=self.S(8),
                           selectbackground=C["sel"], spacing1=2)
        self.log.pack(fill=tk.BOTH, expand=True)
        self.log.tag_configure("info", foreground=C["fg_dim"])
        self.log.tag_configure("ok", foreground=C["success"])
        self.log.tag_configure("warn", foreground=C["warning"])
        self.log.tag_configure("err", foreground=C["error"])
        self.log.tag_configure("accent", foreground=C["accent"])
        self.log.tag_configure("time", foreground=C["fg_muted"])

    # -- helpers -----------------------------------------------------------

    def _set_status(self, msg):
        self.status_var.set(msg)

    def _update_seq_count(self):
        n = len(self.seq_items)
        self.seq_count_lbl.configure(text=f"{n} item{'s' if n != 1 else ''}")
        if n:
            self.seq_empty.place_forget()
        else:
            self.seq_empty.place(relx=0.5, rely=0.55, anchor="center")

    def _log_source_load(self):
        if LOAD_INFO["fallback"]:
            self.log_msg(f"sources.json problem ({LOAD_INFO['error']}) at {LOAD_INFO['path']}", "err")
            self.log_msg(f"Using {len(SOURCES)} BUILT-IN default source(s) instead - "
                         "your edits are NOT being used until the file is fixed", "err")
        else:
            self.log_msg(f"Loaded {len(SOURCES)} source(s) from {LOAD_INFO['path']}", "accent")

    # -- logging -----------------------------------------------------------

    def log_msg(self, msg, tag="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", f"{ts}  ", "time")
        self.log.insert("end", msg + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    # -- queue polling -----------------------------------------------------

    def _poll_queue(self):
        try:
            while True:
                fn = self.work_q.get_nowait()
                try:
                    fn()
                except Exception as e:  # noqa: BLE001
                    self.log_msg(f"Internal error: {e}", "err")
        except queue.Empty:
            pass
        self.after(80, self._poll_queue)

    def run_bg(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    # -- descriptions ------------------------------------------------------

    def _fetch_description(self, source):
        key = repo_page_url(source)

        def worker():
            try:
                text = self.desc_store.get(source) or "No description provided by this repo."
                err = None
            except Exception as e:  # noqa: BLE001
                err = str(e)
                text = f"Could not load the description ({err}). Press Refresh, then click again."

            def apply():
                self.descriptions[key] = text
                for n, d in self.node_data.items():
                    if not err and d.get("kind") == "source" and repo_page_url(d["source"]) == key:
                        self.tree.set(n, "info", " ".join(text.split()))
                if err:
                    self.log_msg(f"[{source['name']}] description failed: {err}", "warn")
                if self._shown_source and repo_page_url(self._shown_source) == key:
                    self._show_description(self._shown_source)

            self.work_q.put(apply)

        self.run_bg(worker)

    def _show_description(self, source):
        self._shown_source = source
        url = repo_page_url(source)
        self.desc_title.configure(text=f"{source['name']}  ·  by {source.get('owner', '?')}")
        own = str(source.get("description") or "").strip()
        if not own and url not in self.descriptions:
            self.descriptions[url] = "Loading description…"
            self._fetch_description(source)
        self.desc_text.configure(text=own or self.descriptions[url])
        self.repo_btn.configure(state="normal")

    def open_repo_page(self):
        if not self._shown_source:
            return
        url = repo_page_url(self._shown_source)
        if url.startswith(("https://", "http://")):
            webbrowser.open(url)

    # -- source list -------------------------------------------------------

    def _populate_sources(self):
        self.source_nodes = []
        for s in SOURCES:
            node = self.tree.insert("", "end", text=f"  {s['name']}", open=False,
                                    image=self.img["blank"], tags=("source",),
                                    values=(self._row_description(s), ""))
            self.node_data[node] = {"kind": "source", "source": s, "state": "idle"}
            self.source_nodes.append(node)
            ph = self.tree.insert(node, "end", text="     loading releases…", tags=("dim",))
            self.node_data[ph] = {"kind": "placeholder"}
        self._update_count_label(len(self.source_nodes))

    def _row_description(self, source):
        """Text for a source row. Never touches the network."""
        text = str(source.get("description") or "").strip()
        if not text:
            entry = self.desc_store.data.get(repo_page_url(source)) or {}
            text = entry.get("text", "")
        return " ".join(text.split()) or "click to load description"

    def _update_count_label(self, shown):
        total = len(self.source_nodes)
        self.count_lbl.configure(text=f"{shown} of {total}" if shown != total else f"{total} sources")

    def _apply_filter(self):
        q = self.filter_var.get().strip().lower()
        for node in self.source_nodes:
            self.tree.detach(node)
        shown = 0
        for node in self.source_nodes:
            s = self.node_data[node]["source"]
            hay = " ".join([s.get("name", ""), s.get("owner", ""), s.get("repo", ""),
                            self.tree.set(node, "info")]).lower()
            if not q or q in hay:
                self.tree.move(node, "", "end")
                shown += 1
        self._update_count_label(shown)

    def _show_ready(self):
        self._set_status("Ready  ·  expand a source to load its releases")
        self.src_status.configure(text=f"{len(SOURCES)} sources")

    def refresh_all(self):
        """Re-read sources.json and rebuild the tree. No network requests."""
        SOURCES[:] = load_sources()
        self.filter_var.set("")
        self.tree.delete(*self.tree.get_children(""))
        self.node_data = {}
        self.checked = {}
        self.descriptions = {}
        self._shown_source = None
        self.desc_title.configure(text="About this source")
        self.desc_text.configure(text="Click a source to see its description.")
        self.repo_btn.configure(state="disabled")
        self._populate_sources()
        self._log_source_load()
        self._show_ready()

    def _load_source(self, node):
        data = self.node_data.get(node)
        if not data or data.get("kind") != "source" or data["state"] in ("loading", "loaded"):
            return
        data["state"] = "loading"
        self._set_status(f"Fetching releases: {data['source']['name']}…")
        self._fetch_source_node(node, data["source"])

    def _fetch_source_node(self, node, source):
        self.tree.set(node, "date", "loading…")
        self.tree.item(node, text=f"  {source['name']}")

        def worker():
            try:
                releases = fetch_source_releases(source)
                err = None
            except Exception as e:  # noqa: BLE001
                releases, err = [], str(e)

            def apply():
                if not self.tree.exists(node):
                    return
                for child in self.tree.get_children(node):
                    self.tree.delete(child)
                self.node_data[node]["state"] = "error" if err else "loaded"
                if err:
                    self.tree.item(node, text=f"  {source['name']}", tags=("source", "error"))
                    self.tree.set(node, "date", "error")
                    self.log_msg(f"[{source['name']}] fetch failed: {err}", "err")
                else:
                    self.tree.item(node, text=f"  {source['name']}  ({len(releases)})")
                    dated = [r["date"] for r in releases if r.get("date")]
                    self.tree.set(node, "date", dated[0] if dated else "")
                    for rel in releases:
                        channel = ("draft" if rel["draft"] else
                                   "prerelease" if rel["prerelease"] else "release")
                        n_assets = len(rel["assets"])
                        rnode = self.tree.insert(
                            node, "end", text=f"  {rel['tag']}", image=self.img[channel],
                            tags=(channel,),
                            values=(f"{channel}  ·  {n_assets} asset{'s' if n_assets != 1 else ''}",
                                    rel.get("date") or "—"))
                        self.node_data[rnode] = {"kind": "release", "source": source, "release": rel}
                        for asset in rel["assets"]:
                            is_zip = asset["name"].lower().endswith(".zip")
                            kind_lbl = self._type_label(asset["name"])
                            size = self._fmt_size(asset["size"])
                            info = "  ·  ".join(x for x in (kind_lbl, size) if x)
                            anode = self.tree.insert(rnode, "end", text=f"  {asset['name']}",
                                                     image=self.img["off"], values=(info, ""))
                            self.node_data[anode] = {
                                "kind": "asset", "source": source, "release": rel,
                                "asset": asset, "is_zip": is_zip,
                            }
                            self.checked[anode] = False
                            if is_zip:
                                ph = self.tree.insert(anode, "end", text="     expand to inspect zip",
                                                      tags=("dim",))
                                self.node_data[ph] = {"kind": "zip_placeholder"}

                if err:
                    ph = self.tree.insert(node, "end",
                                          text="     could not load - collapse and expand to retry",
                                          tags=("error",))
                    self.node_data[ph] = {"kind": "placeholder"}
                    self._set_status(f"Could not load {source['name']}")
                else:
                    self._set_status("Ready")

            self.work_q.put(apply)

        self.run_bg(worker)

    @staticmethod
    def _type_label(name):
        ext = os.path.splitext(name)[1].lower().lstrip(".")
        return ext.upper() if ext else ""

    @staticmethod
    def _fmt_size(n):
        if not n:
            return ""
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024:
                return f"{n:.0f} {unit}"
            n /= 1024
        return f"{n:.1f} TB"

    # -- zip lazy expansion ------------------------------------------------

    def _on_tree_open(self, event):
        node = self.tree.focus()
        data = self.node_data.get(node)
        if data and data.get("kind") == "source":
            self._load_source(node)
            return
        if not data or data.get("kind") != "asset" or not data.get("is_zip"):
            return
        children = self.tree.get_children(node)
        if len(children) != 1:
            return
        ph = children[0]
        if self.node_data.get(ph, {}).get("kind") != "zip_placeholder":
            return

        self.tree.set(node, "info", "downloading zip…")
        self._set_status(f"Inspecting zip: {data['asset']['name']}")

        def worker():
            asset = data["asset"]
            try:
                local_path = self.zip_cache.get(asset["url"])
                if not local_path:
                    raw = http_get_bytes(asset["url"])
                    fd, local_path = tempfile.mkstemp(suffix=".zip")
                    with os.fdopen(fd, "wb") as f:
                        f.write(raw)
                    self.zip_cache[asset["url"]] = local_path
                with zipfile.ZipFile(local_path) as zf:
                    names = [n for n in zf.namelist() if not n.endswith("/")]
                err = None
            except Exception as e:  # noqa: BLE001
                names, err = [], str(e)

            def apply():
                if not self.tree.exists(node):
                    return
                self.tree.delete(ph)
                if err:
                    self.tree.set(node, "info", "zip error")
                    self.log_msg(f"Failed to inspect zip {asset['name']}: {err}", "err")
                    self._set_status("Ready")
                    return
                self.tree.set(node, "info", f"ZIP  ·  {len(names)} file(s)")
                for member in names:
                    base = member.rsplit("/", 1)[-1]
                    mnode = self.tree.insert(node, "end", text=f"  {base}",
                                             image=self.img["off"],
                                             values=(member, ""))
                    self.node_data[mnode] = {
                        "kind": "zip_member", "source": data["source"], "release": data["release"],
                        "asset": asset, "member": member, "member_base": base,
                    }
                    self.checked[mnode] = False
                self._set_status("Ready")

            self.work_q.put(apply)

        self.run_bg(worker)

    # -- checkbox handling -------------------------------------------------

    def _set_checked(self, node, value):
        self.checked[node] = value
        self.tree.item(node, image=self.img["on" if value else "off"])

    def _toggle(self, node):
        data = self.node_data.get(node)
        if data and data.get("kind") in ("asset", "zip_member"):
            self._set_checked(node, not self.checked.get(node, False))

    def _on_tree_space(self, event):
        node = self.tree.focus()
        if node:
            self._toggle(node)
        return "break"

    def _on_tree_click(self, event):
        node = self.tree.identify_row(event.y)
        if not node:
            return
        # the expand arrow only expands; make sure the open handler sees this row
        if "indicator" in str(self.tree.identify_element(event.x, event.y)):
            self.tree.focus(node)
            return
        data = self.node_data.get(node)
        if data and data.get("source"):
            self._show_description(data["source"])
        if data and data.get("release"):
            rel = data["release"]
            self._set_status(f"{data['source']['name']} {rel['tag']}  ·  released "
                             f"{rel.get('date') or 'date unknown'}")
        self._toggle(node)

    # -- sequence list -----------------------------------------------------

    def add_checked_to_sequence(self):
        added = 0
        skipped = []
        for node, is_checked in list(self.checked.items()):
            if not is_checked or not self.tree.exists(node):
                continue
            data = self.node_data.get(node)
            if not data:
                continue
            if data["kind"] == "asset":
                filename = data["asset"]["name"]
                item = {"kind": "asset", "source": data["source"], "asset": data["asset"],
                        "filename": filename}
            elif data["kind"] == "zip_member":
                filename = data["member_base"]
                item = {"kind": "zip_member", "source": data["source"], "asset": data["asset"],
                        "member": data["member"], "filename": filename}
            else:
                continue

            if os.path.splitext(filename)[1].lower() in NOT_PAYLOAD_EXTS:
                skipped.append(filename)
                continue

            item["delay"] = 1000
            self.seq_items.append(item)
            added += 1
            self._set_checked(node, False)

        self._redraw_sequence()
        if added:
            self.log_msg(f"Added {added} item(s) to the load sequence", "ok")
            self._set_status(f"Added {added} payload(s)")
        elif not skipped:
            self.log_msg("Nothing checked - select payloads first", "warn")
        if skipped:
            self.log_msg(f"Not added (not a payload): {', '.join(skipped)}. "
                         "For a .zip, expand it and tick the file inside.", "warn")

    def _seq_selected_index(self):
        sel = self.seq_tree.selection()
        if not sel:
            return None
        return self.seq_tree.index(sel[0])

    def move_seq(self, delta):
        i = self._seq_selected_index()
        if i is None:
            return
        j = i + delta
        if j < 0 or j >= len(self.seq_items):
            return
        self.seq_items[i], self.seq_items[j] = self.seq_items[j], self.seq_items[i]
        self._redraw_sequence()
        children = self.seq_tree.get_children()
        self.seq_tree.selection_set(children[j])
        self.seq_tree.see(children[j])

    def remove_seq(self):
        i = self._seq_selected_index()
        if i is None:
            return
        name = self.seq_items[i]["filename"]
        del self.seq_items[i]
        self._redraw_sequence()
        self.log_msg(f"Removed “{name}” from sequence", "info")

    def edit_delay(self):
        i = self._seq_selected_index()
        if i is None:
            messagebox.showinfo("No selection", "Select a payload in the sequence first.")
            return
        item = self.seq_items[i]

        win = tk.Toplevel(self)
        win.title("Edit delay")
        win.configure(bg=C["bg2"])
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()

        w, h = self.S(360), self.S(200)
        x = self.winfo_rootx() + (self.winfo_width() - w) // 2
        y = self.winfo_rooty() + (self.winfo_height() - h) // 2
        win.geometry(f"{w}x{h}+{x}+{y}")

        frm = tk.Frame(win, bg=C["bg2"], padx=self.S(22), pady=self.S(18))
        frm.pack(fill=tk.BOTH, expand=True)

        tk.Label(frm, text="Delay before loading", bg=C["bg2"], fg=C["fg_dim"],
                 font=F["small"]).pack(anchor="w")
        tk.Label(frm, text=item["filename"], bg=C["bg2"], fg=C["fg"],
                 font=F["h2"]).pack(anchor="w", pady=(0, self.S(12)))

        var = tk.StringVar(value=str(item["delay"]))
        row = tk.Frame(frm, bg=C["bg2"])
        row.pack(anchor="w")
        entry = ttk.Entry(row, textvariable=var, width=10, font=F["ui"])
        entry.pack(side=tk.LEFT)
        tk.Label(row, text="ms   (0 = no delay)", bg=C["bg2"], fg=C["fg_muted"],
                 font=F["small"]).pack(side=tk.LEFT, padx=(self.S(10), 0))
        entry.focus_set()
        entry.select_range(0, "end")

        def save():
            try:
                item["delay"] = max(0, int(var.get().strip()))
            except ValueError:
                messagebox.showerror("Invalid value",
                                     "Delay must be a whole number of milliseconds.", parent=win)
                return
            self._redraw_sequence()
            win.destroy()

        br = tk.Frame(frm, bg=C["bg2"])
        br.pack(fill=tk.X, side=tk.BOTTOM)
        ttk.Button(br, text="Save", command=save, style="Accent.TButton").pack(side=tk.LEFT,
                                                                               padx=(0, self.S(8)))
        ttk.Button(br, text="Cancel", command=win.destroy, style="Ghost.TButton").pack(side=tk.LEFT)
        win.bind("<Return>", lambda e: save())
        win.bind("<Escape>", lambda e: win.destroy())

    def _redraw_sequence(self):
        sel_idx = self._seq_selected_index()
        self.seq_tree.delete(*self.seq_tree.get_children())
        for n, item in enumerate(self.seq_items):
            fromlabel = item["source"]["name"] + ("  (zip)" if item["kind"] == "zip_member" else "")
            self.seq_tree.insert("", "end", text=f"  {n + 1}.  {item['filename']}",
                                 values=(item["delay"], fromlabel),
                                 tags=("even" if n % 2 else "odd",))
        self._update_seq_count()
        if sel_idx is not None and self.seq_items:
            kids = self.seq_tree.get_children()
            self.seq_tree.selection_set(kids[min(sel_idx, len(kids) - 1)])

    # -- build -------------------------------------------------------------

    def pick_outdir(self):
        d = filedialog.askdirectory(initialdir=self.outdir_var.get())
        if d:
            self.outdir_var.set(d)

    def build_usb(self):
        if self._building:
            return
        if not self.seq_items:
            messagebox.showwarning("Nothing to build",
                                   "Add at least one payload to the sequence first.")
            return
        outdir = self.outdir_var.get().strip()
        if not outdir:
            messagebox.showwarning("No output folder", "Choose an output folder first.")
            return

        try:
            os.makedirs(outdir, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Cannot use output folder", str(e))
            return
        seq_snapshot = list(self.seq_items)
        self._building = True
        self.build_btn.configure(state="disabled", text="Building…")
        self.progress.pack(fill=tk.X, padx=self.S(14), pady=(0, self.S(8)), after=self.build_btn)
        self.progress.start(12)
        self._set_status("Building payload folder…")
        self.log_msg(f"Building into {outdir} …", "accent")

        def worker():
            used_names = set()
            lines = []
            ok = True
            for item in seq_snapshot:
                try:
                    final_name = self._materialize(item, outdir, used_names)
                except Exception as e:  # noqa: BLE001
                    ok = False
                    self.work_q.put(lambda e=e, item=item: self.log_msg(
                        f"FAILED: {item['filename']}: {e}", "err"))
                    continue
                if item["delay"] > 0:
                    lines.append(f"!{item['delay']}")
                lines.append(final_name)
                self.work_q.put(lambda n=item["filename"]: self.log_msg(f"Downloaded: {n}", "ok"))

            autoload_path = os.path.join(outdir, "autoload.txt")
            try:
                with open(autoload_path, "w", encoding="utf-8", newline="\n") as f:
                    f.write("\n".join(lines) + "\n")
                write_err = None
            except OSError as e:
                write_err = str(e)

            def done():
                self.progress.stop()
                self.progress.pack_forget()
                self._building = False
                self.build_btn.configure(state="normal", text="Build USB Folder")
                if write_err:
                    self.log_msg(f"Could not write autoload.txt: {write_err}", "err")
                    self._set_status("Build failed")
                    messagebox.showerror("Build failed",
                                         f"Could not write autoload.txt:\n\n{write_err}")
                    return
                self.log_msg(f"Wrote {autoload_path}", "accent")
                self._set_status("Build complete" if ok else "Build finished with errors")
                if ok:
                    messagebox.showinfo(
                        "Done",
                        f"Payload folder built at:\n\n{outdir}\n\n"
                        "Copy the contents of this folder to the root of your USB drive\n"
                        "(or into whatever folder your payload manager expects)."
                    )
                else:
                    messagebox.showwarning(
                        "Finished with errors",
                        "Some payloads failed and were left out.\nCheck the log for details."
                    )

            self.work_q.put(done)

        self.run_bg(worker)

    def _materialize(self, item, outdir, used_names):
        name = self._unique_name(item["filename"], used_names)
        dest = os.path.join(outdir, name)

        if item["kind"] == "asset":
            data = http_get_bytes(item["asset"]["url"])
            with open(dest, "wb") as f:
                f.write(data)
            return name

        if item["kind"] == "zip_member":
            local_zip = self.zip_cache.get(item["asset"]["url"])
            if not local_zip:
                raw = http_get_bytes(item["asset"]["url"])
                fd, local_zip = tempfile.mkstemp(suffix=".zip")
                with os.fdopen(fd, "wb") as f:
                    f.write(raw)
                self.zip_cache[item["asset"]["url"]] = local_zip
            with zipfile.ZipFile(local_zip) as zf, zf.open(item["member"]) as src, \
                    open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
            return name

        raise ValueError(f"unknown item kind {item['kind']}")

    @staticmethod
    def _unique_name(name, used_names):
        if name not in used_names:
            used_names.add(name)
            return name
        base, ext = os.path.splitext(name)
        n = 2
        while f"{base}_{n}{ext}" in used_names:
            n += 1
        new_name = f"{base}_{n}{ext}"
        used_names.add(new_name)
        return new_name


if __name__ == "__main__":
    App().mainloop()