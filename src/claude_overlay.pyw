"""Always-on-top Claude usage card.

Top: monthly account spend (same figure as /usage). Below: tokens from this machine's
Claude Code transcripts. Drag to move. Right-click (or the button in the top-right corner) opens a
menu for the bar style, the colors, the size and closing the card. Drag the grip in the bottom-right
corner to resize: the smaller the card, the less it shows (smallest is just "$121 / $800"). Middle-click
(or Shift+double-click) switches between the plain bar and the car theme. Position, size, bar style and
colors are remembered.
"""
import ctypes
import glob
import json
import math
import os
import random
import socket
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claude_pace
import claude_spend

CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
DATA = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(CLAUDE_DIR, "projects")
CONF = os.path.join(DATA, "overlay_pos.json")
COSTS = os.path.join(DATA, "session_costs.json")
REFRESH_MS = 30_000
RESIZE_MS = 16         # how often a grip drag resizes the window
SPEND_EVERY = 300      # seconds between endpoint calls
SPEND_BACKOFF = 900    # after a 429
LOCK_PORT = 47653

W, PAD = 304, 18          # default width
MIN_W, MIN_H = 170, 44
MAX_W, MAX_H = 700, 520
SIZES = {"mini": (170, 44), "compact": (304, 140), "full": (304, 318)}
BG, BORDER, TRACK = "#14161a", "#2a2d34", "#262930"
TEXT, DIM, FAINT = "#f1f3f7", "#8a8f9a", "#5b606b"
ACCENT, BAR_IDLE = "#8ab4ff", "#303a52"
OK, WARN, BAD = "#4ade80", "#fbbf24", "#f87171"
SANS, SEMI = "Segoe UI", "Segoe UI Semibold"
BAR_STYLES = ("bar", "car")
ROAD, LANE, TYRE, GLASS = "#22252b", "#4a4f5a", "#0b0c0e", "#9fc2ff"

# Seasonal look. "auto" in overlay_pos.json turns Christmas on from Dec 1 to Dec 26.
# The pace colors (OK, WARN, BAD) are never themed so the verdict reads the same.
THEMES = {
    "plain": dict(BG=BG, BORDER=BORDER, TRACK=TRACK, ACCENT=ACCENT, BAR_IDLE=BAR_IDLE),
    "christmas": dict(BG="#10191a", BORDER="#2c3d36", TRACK="#233029", ACCENT="#e8c46a", BAR_IDLE="#2e4a3c"),
}
BULBS = ["#ff5a5a", "#e8c46a", "#4ade80", "#7cb8ff"]
ANIM_MS = 90
FLAKES = 22


def theme_for(setting, today):
    if setting in THEMES:
        return setting
    return "christmas" if today.month == 12 and today.day <= 26 else "plain"


def apply_theme(name):
    globals().update(THEMES[name])


def fmt(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.0f}k"
    return str(n)


def mix(c1, c2, t):
    """Blend two #rrggbb colors: t=0 gives c1, t=1 gives c2."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def col_for(verdict):
    return {"under": OK, "at": WARN, "over": BAD}[verdict]


def ago(seconds):
    m = int(seconds // 60)
    return "just now" if m < 1 else f"{m}m ago" if m < 90 else f"{m // 60}h ago"


class Usage:
    def __init__(self):
        self.offsets = {}
        self.seen = set()
        self.rows = []  # (local_date, fresh_in_plus_cache_write, cache_read, output)
        self.latest = None  # (timestamp, context_tokens)

    def scan(self):
        for path in glob.glob(os.path.join(ROOT, "*", "*.jsonl")):
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            off = self.offsets.get(path, 0)
            if size <= off:
                continue
            try:
                with open(path, "rb") as f:
                    f.seek(off)
                    chunk = f.read()
            except OSError:
                continue
            end = chunk.rfind(b"\n")
            if end < 0:
                continue
            self.offsets[path] = off + end + 1
            for raw in chunk[: end + 1].splitlines():
                if b'"usage"' not in raw:
                    continue
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                m = d.get("message")
                if d.get("type") != "assistant" or not isinstance(m, dict) or "usage" not in m:
                    continue
                key = (m.get("id"), d.get("requestId")) if m.get("id") else d.get("uuid")
                if key in self.seen:
                    continue
                self.seen.add(key)
                u = m["usage"]
                i = u.get("input_tokens", 0)
                cw = u.get("cache_creation_input_tokens", 0)
                cr = u.get("cache_read_input_tokens", 0)
                o = u.get("output_tokens", 0)
                try:
                    t = datetime.fromisoformat(d.get("timestamp", "").replace("Z", "+00:00")).astimezone()
                except ValueError:
                    continue
                self.rows.append((t.date(), i + cw, cr, o))
                if not d.get("isSidechain") and (self.latest is None or t > self.latest[0]):
                    self.latest = (t, i + cw + cr)

    def total(self, since):
        a = c = o = 0
        for day, i, cr, out in self.rows:
            if day >= since:
                a += i
                c += cr
                o += out
        return a, c, o

    def per_day(self, today, n=7):
        days = [today - timedelta(days=k) for k in range(n - 1, -1, -1)]
        sums = {d: 0 for d in days}
        for day, i, cr, out in self.rows:
            if day in sums:
                sums[day] += i + out
        return [(d, sums[d]) for d in days]


def cost_totals(today):
    try:
        with open(COSTS) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    d0, w0 = today.isoformat(), (today - timedelta(days=6)).isoformat()
    day = sum(v for e in data.values() for k, v in e["days"].items() if k == d0)
    week = sum(v for e in data.values() for k, v in e["days"].items() if k >= w0)
    return day, week


class PopupMenu:
    """A dark menu drawn in the card's own style (tk.Menu falls back to the old grey Win32 look).

    items: ("head", label), ("radio", label, checked, callback), ("cmd", label, callback) or ("sep",).
    Closes on a click elsewhere, Escape, or after an item is picked.
    """
    ROW, HEAD, SEP, PADX, PADY = 28, 26, 11, 12, 6
    BG = "#1d2026"

    def __init__(self, owner, items, x, y, right=False):
        self.owner = owner
        f_item, f_head = owner.f_sm, owner.f_cap
        t = self.top = tk.Toplevel(owner.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.configure(bg=BORDER)
        width = max([f_item.measure(i[1]) for i in items if i[0] in ("radio", "cmd")] + [120]) + 2 * self.PADX + 26
        height = 2 * self.PADY + sum(self.ROW if i[0] in ("radio", "cmd") else self.HEAD if i[0] == "head" else self.SEP
                                     for i in items)
        c = self.c = tk.Canvas(t, width=width, height=height, bg=self.BG, highlightthickness=0, bd=0)
        c.pack(padx=1, pady=1)
        hover = mix(self.BG, ACCENT, 0.16)
        y_ = self.PADY
        for n, item in enumerate(items):
            kind = item[0]
            if kind == "sep":
                c.create_line(self.PADX, y_ + self.SEP // 2, width - self.PADX, y_ + self.SEP // 2, fill=BORDER)
                y_ += self.SEP
            elif kind == "head":
                c.create_text(self.PADX, y_ + self.HEAD / 2 + 2, text=item[1].upper(), anchor="w", fill=FAINT, font=f_head)
                y_ += self.HEAD
            else:
                tag = f"row{n}"
                c.create_rectangle(4, y_ + 1, width - 4, y_ + self.ROW - 1, fill=self.BG, outline="", tags=(tag, f"{tag}bg"))
                if kind == "radio" and item[2]:
                    c.create_text(self.PADX + 6, y_ + self.ROW / 2, text="\u2713", anchor="center", fill=ACCENT,
                                  font=f_item, tags=tag)
                c.create_text(self.PADX + 22, y_ + self.ROW / 2, text=item[1], anchor="w", fill=TEXT, font=f_item, tags=tag)
                cb = item[3] if kind == "radio" else item[2]
                c.tag_bind(tag, "<Enter>", lambda e, g=tag: c.itemconfig(f"{g}bg", fill=hover))
                c.tag_bind(tag, "<Leave>", lambda e, g=tag: c.itemconfig(f"{g}bg", fill=self.BG))
                c.tag_bind(tag, "<ButtonRelease-1>", lambda e, f=cb: self.pick(f))
                y_ += self.ROW
        sw, sh = t.winfo_screenwidth(), t.winfo_screenheight()
        if right:  # x is where the menu's right edge should go
            x -= width + 2
        x = min(max(0, x), sw - width - 10)
        y = y - height - 2 if y + height + 40 > sh else y
        t.geometry(f"+{x}+{max(0, y)}")
        t.bind("<Escape>", lambda e: self.close())
        t.bind("<FocusOut>", lambda e: t.after(50, self._check_focus))
        t.update_idletasks()
        try:  # rounded corners on Windows 11
            hwnd = ctypes.windll.user32.GetParent(t.winfo_id()) or t.winfo_id()
            pref = ctypes.c_int(3)  # DWMWCP_ROUNDSMALL
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), 4)
        except Exception:
            pass
        t.focus_force()
        # The card rarely owns the keyboard focus, so <FocusOut> alone misses most clicks elsewhere.
        # Watch the mouse buttons instead and close when one goes down outside the menu.
        self._buttons = self._buttons_down()
        self._watch()

    @staticmethod
    def _buttons_down():
        try:
            state = ctypes.windll.user32.GetAsyncKeyState
            return {vk for vk in (1, 2, 4) if state(vk) & 0x8000}  # left, right, middle
        except Exception:
            return set()

    def _watch(self):
        try:
            if not self.top.winfo_exists():
                return
            down = self._buttons_down()
            pressed = down - self._buttons
            self._buttons = down
            if pressed:
                px, py = self.top.winfo_pointerxy()
                x0, y0 = self.top.winfo_rootx(), self.top.winfo_rooty()
                if not (x0 <= px < x0 + self.top.winfo_width() and y0 <= py < y0 + self.top.winfo_height()):
                    self.owner.menu_closed_at = time.monotonic()
                    self.close()
                    return
            self.top.after(30, self._watch)
        except tk.TclError:
            pass

    def _check_focus(self):
        try:
            if self.top.focus_get() is None:
                self.close()
        except (KeyError, tk.TclError):
            self.close()

    def pick(self, callback):
        self.close()
        callback()

    def close(self):
        if self.owner.popup is self:
            self.owner.popup = None
        try:
            self.top.destroy()
        except tk.TclError:
            pass


class Overlay:
    H_FULL, H_COMPACT = 318, 140
    GRIP = 16

    def __init__(self):
        self.usage = Usage()
        self.fetching = False
        self.root = r = tk.Tk()
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.attributes("-alpha", 0.96)
        self.expanded = False
        self.w, self.h = W, self.H_COMPACT
        self.sp = {}
        self.home_y = None  # compact y to return to after an expand pushed the card up
        self.bar_style = "bar"
        self.theme_setting = "auto"
        self.load_state()
        self.theme = theme_for(self.theme_setting, datetime.now().date())
        apply_theme(self.theme)
        r.configure(bg=BG)
        self.flakes = []
        self.frame = 0
        self.c = tk.Canvas(r, width=self.w, height=self.h, bg=BG, highlightthickness=1,
                           highlightbackground=BORDER, bd=0)
        self.c.pack(fill="both", expand=True)
        self._resize_job = None
        self._want = None
        self._resizing = None
        self.c.bind("<Configure>", self.on_configure)
        self.f_big = tkfont.Font(family=SEMI, size=28)
        self.f_mid = tkfont.Font(family=SEMI, size=14)
        self.f_val = tkfont.Font(family=SEMI, size=13)
        self.f_sm = tkfont.Font(family=SANS, size=9)
        self.f_cap = tkfont.Font(family=SEMI, size=8)
        self.f_semi_sm = tkfont.Font(family=SEMI, size=9)
        self.load_pos()
        self.tip_text = ""
        self.tip = None
        self.c.tag_bind("tip", "<Enter>", self.tip_show)
        self.c.tag_bind("tip", "<Motion>", self.tip_move)
        self.c.tag_bind("tip", "<Leave>", self.tip_hide)
        self.c.bind("<Double-Button-1>", self.toggle)
        self.c.bind("<Shift-Double-Button-1>", self.next_theme)
        self.c.bind("<Button-2>", self.next_theme)
        self.c.bind("<ButtonPress-1>", self.press)
        self.c.bind("<B1-Motion>", self.drag_move)
        self.c.bind("<ButtonRelease-1>", self.drag_end)
        self.c.bind("<Button-3>", lambda e: self.show_menu(e.x_root, e.y_root))
        self.c.tag_bind("grip", "<Enter>", lambda e: (self.tip_hide(), self.c.config(cursor="size_nw_se")))
        self.c.tag_bind("grip", "<Leave>", lambda e: self.c.config(cursor=""))
        self.c.tag_bind("menu_btn", "<Enter>", lambda e: self.c.itemconfig("menu_dots", fill=TEXT))
        self.c.tag_bind("menu_btn", "<Leave>", lambda e: self.c.itemconfig("menu_dots", fill=DIM))
        self.popup = None
        self.menu_closed_at = 0.0
        self._on_menu = False
        r.update_idletasks()
        self.round_corners()
        self.refresh()
        self.animate()

    # window chrome
    def round_corners(self):
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            pref = ctypes.c_int(2)  # DWMWCP_ROUND (Windows 11)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), 4)
        except Exception:
            pass

    def tip_show(self, e):
        self.tip_hide()
        if not self.tip_text:
            return
        t = self.tip = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.configure(bg=BORDER)
        tk.Label(t, text=self.tip_text, justify="left", anchor="w", wraplength=260, bg="#1d2026", fg=TEXT,
                 font=self.f_sm, padx=10, pady=8).pack(padx=1, pady=1)
        self.tip_move(e)

    def tip_move(self, e):
        t = self.tip
        if not t:
            return
        t.update_idletasks()
        w, h = t.winfo_reqwidth(), t.winfo_reqheight()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = min(e.x_root + 14, sw - w - 8)
        y = e.y_root - h - 14 if e.y_root + h + 30 > sh else e.y_root + 20
        t.geometry(f"+{max(0, x)}+{max(0, y)}")

    def tip_hide(self, e=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None

    def load_state(self):
        try:
            with open(CONF) as f:
                p = json.load(f)
            self.expanded = bool(p.get("expanded", False))
            self.h = self.H_FULL if self.expanded else self.H_COMPACT
            self.w = min(max(int(p.get("w", W)), MIN_W), MAX_W)
            self.h = min(max(int(p.get("h", self.h)), MIN_H), MAX_H)
            self.expanded = self.h >= self.H_FULL - 40
            self.theme_setting = str(p.get("theme", "auto"))
            home_y = p.get("home_y")
            self.home_y = int(home_y) if home_y is not None and self.expanded else None
            if p.get("bar") in BAR_STYLES:
                self.bar_style = p["bar"]
        except (OSError, ValueError, AttributeError):
            pass

    def save_state(self):
        try:
            with open(CONF, "w") as f:
                json.dump({"x": self.root.winfo_x(), "y": self.root.winfo_y(), "expanded": self.expanded,
                           "w": self.w, "h": self.h,
                           "theme": self.theme_setting, "bar": self.bar_style, "home_y": self.home_y}, f)
        except OSError:
            pass

    def tier(self):
        """How much to show: 0 just the amount, 1 amount and bar, 2 the compact card, 3 adds this machine, 4 adds the 7 days."""
        w, h = self.w, self.h
        if h < 76:
            return 0
        if h < 130:
            return 1
        if h < 230 or w < 260:
            return 2
        return 3 if h < 300 else 4

    def resize_to(self, w, h):
        w, h = min(max(w, MIN_W), MAX_W), min(max(h, MIN_H), MAX_H)
        if (w, h) == (self.w, self.h):
            return
        self.w, self.h = w, h
        self.flakes = []
        self.root.geometry(f"{w}x{h}")
        self.redraw()  # draw straight away; the Configure event will see the size already matches

    def set_size(self, name):
        w, h = SIZES[name]
        old_h = self.h
        self.tip_hide()
        self.resize_to(w if name != "full" else max(self.w, w), h)
        self.root.update_idletasks()
        x, y = self.root.winfo_x(), self.root.winfo_y()
        screen_h = self.root.winfo_screenheight()
        if h > old_h and y + h + 8 > screen_h:  # keep the card on screen when growing near the bottom
            if self.home_y is None:
                self.home_y = y
            self.root.geometry(f"+{x}+{max(0, screen_h - h - 48)}")
        elif h < old_h and self.home_y is not None:  # go back to where the card was
            self.root.geometry(f"+{x}+{self.home_y}")
            self.home_y = None
        self.expanded = self.h >= self.H_FULL - 40
        self.save_state()

    def toggle(self, e=None):
        self.set_size("compact" if self.h >= self.H_FULL - 40 else "full")

    def on_configure(self, e):
        """Only reacts to size changes that did not come from resize_to."""
        if (e.width, e.height) == (self.w, self.h):
            return
        self.w, self.h = e.width, e.height
        self.flakes = []
        self.redraw()

    def apply_resize(self):
        """Runs at most every RESIZE_MS while the grip is dragged, so the window keeps up with the mouse."""
        self._resize_job = None
        if self._want:
            self.resize_to(*self._want)

    def redraw(self):
        try:
            self.draw(self.sp)
            self.decorate()
        except Exception:
            pass

    def next_theme(self, e=None):
        self.set_bar_style(BAR_STYLES[(BAR_STYLES.index(self.bar_style) + 1) % len(BAR_STYLES)])
        return "break"

    def set_bar_style(self, name):
        self.bar_style = name
        self.save_state()
        self.refresh_now()

    def set_colors(self, setting):
        self.theme_setting = setting  # refresh() picks the matching look
        self.save_state()
        self.refresh_now()

    def show_menu(self, x, y, right=False):
        """The card's menu: bar style, colors, expand and close. Opened by right-click or the corner button."""
        self.tip_hide()
        if self.popup:
            self.popup.close()
        bar, theme = self.bar_style, self.theme_setting
        items = [
            ("head", "Progress bar"),
            ("radio", "Plain bar", bar == "bar", lambda: self.set_bar_style("bar")),
            ("radio", "Car", bar == "car", lambda: self.set_bar_style("car")),
            ("sep",),
            ("head", "Colors"),
            ("radio", "Automatic (Christmas in December)", theme == "auto", lambda: self.set_colors("auto")),
            ("radio", "Plain", theme == "plain", lambda: self.set_colors("plain")),
            ("radio", "Christmas", theme == "christmas", lambda: self.set_colors("christmas")),
            ("sep",),
            ("head", "Size (or drag the bottom-right corner)"),
            ("cmd", "Minimal: amount only", lambda: self.set_size("mini")),
            ("cmd", "Compact", lambda: self.set_size("compact")),
            ("cmd", "Full: with this machine", lambda: self.set_size("full")),
            ("sep",),
            ("cmd", "Close (reopen from Start menu)", self.root.destroy),
        ]
        self.popup = PopupMenu(self, items, x, y, right)

    def press(self, e):
        self.tip_hide()
        tags = self.c.gettags("current")
        self._on_menu = "menu_btn" in tags
        if "grip" in tags or (e.x > self.w - self.GRIP and e.y > self.h - self.GRIP):
            self._resizing = (e.x_root, e.y_root, self.w, self.h)
            return "break"
        self._resizing = None
        if self._on_menu:  # the corner button opens the menu under itself instead of starting a drag
            if self.popup or time.monotonic() - self.menu_closed_at < 0.3:  # menu was open: this click closes it
                if self.popup:
                    self.popup.close()
                return "break"
            x0, y0, x1, y1 = self.c.bbox("menu_btn")
            self.show_menu(self.root.winfo_rootx() + x1, self.root.winfo_rooty() + y1 + 4, right=True)
            return "break"
        self.drag_start(e)

    def refresh_now(self):
        if getattr(self, "_job", None):
            self.root.after_cancel(self._job)
        self.refresh()

    def load_pos(self):
        x, y = 40, 40
        try:
            with open(CONF) as f:
                p = json.load(f)
            x, y = int(p["x"]), int(p["y"])
        except (OSError, ValueError, KeyError):
            pass
        self.root.geometry(f"{self.w}x{self.h}+{x}+{y}")

    def drag_start(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()
        self._press = (e.x_root, e.y_root)
        self._dragged = False

    def drag_move(self, e):
        if self._resizing:
            x0, y0, w0, h0 = self._resizing
            self._want = (w0 + e.x_root - x0, h0 + e.y_root - y0)
            if not self._resize_job:
                self._resize_job = self.root.after(RESIZE_MS, self.apply_resize)
            return
        if self._on_menu:
            return
        if abs(e.x_root - self._press[0]) + abs(e.y_root - self._press[1]) > 3:
            self._dragged = True
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def drag_end(self, e):
        if self._resizing:
            x0, y0, w0, h0 = self._resizing
            if self._resize_job:
                self.root.after_cancel(self._resize_job)
                self._resize_job = None
            self.resize_to(w0 + e.x_root - x0, h0 + e.y_root - y0)  # land exactly where the mouse let go
            self._resizing = self._want = None
            self.home_y = None
            self.expanded = self.h >= self.H_FULL - 40
            self.save_state()
            return
        if self._on_menu:
            self._on_menu = False
            return
        if getattr(self, "_dragged", False):
            self.home_y = None  # the user picked a new spot, so collapse in place
        self.save_state()

    # drawing helpers
    def pill(self, x0, y0, x1, y1, fill):
        r = (y1 - y0) / 2
        if x1 - x0 < 2 * r:
            x1 = x0 + 2 * r
        c = self.c
        c.create_oval(x0, y0, x0 + 2 * r, y1, fill=fill, outline=fill)
        c.create_oval(x1 - 2 * r, y0, x1, y1, fill=fill, outline=fill)
        c.create_rectangle(x0 + r, y0, x1 - r, y1, fill=fill, outline=fill)

    def car(self, x, y, body):
        """A small side-view car facing right. x is the front bumper, y is where the tyres touch."""
        c = self.c
        L = 34
        b = x - L
        for dy in (-12, -7):  # speed lines
            c.create_line(b - 9, y + dy, b - 3, y + dy, fill=mix(body, BG, 0.55), width=1)
        c.create_polygon(b, y - 4, b, y - 9, b + 2, y - 11, b + 9, y - 11, b + 12, y - 17, b + 23, y - 17,
                         b + 28, y - 11, b + L - 2, y - 10, b + L, y - 8, b + L, y - 4,
                         fill=body, outline=body, joinstyle="round")
        c.create_polygon(b + 12.5, y - 11.5, b + 14, y - 15.5, b + 17.5, y - 15.5, b + 17.5, y - 11.5,
                         fill=GLASS, outline="")
        c.create_polygon(b + 19, y - 11.5, b + 19, y - 15.5, b + 22.5, y - 15.5, b + 26, y - 11.5,
                         fill=GLASS, outline="")
        c.create_rectangle(b + L - 2, y - 9, b + L, y - 7, fill="#fff6c8", outline="")   # headlight
        c.create_rectangle(b, y - 9, b + 1.5, y - 7, fill=BAD, outline="")              # tail light
        for wx in (b + 8, b + L - 8):
            c.create_oval(wx - 4, y - 8, wx + 4, y, fill=TYRE, outline=TYRE)
            c.create_oval(wx - 1.6, y - 5.6, wx + 1.6, y - 2.4, fill=DIM, outline="")

    def flag(self, x, y_top, y_ground):
        """Chequered finish flag; the pole stands at x."""
        c = self.c
        c.create_line(x, y_top, x, y_ground, fill=DIM, width=2)
        s = 3
        for row in range(3):
            for col in range(4):
                f = TEXT if (row + col) % 2 == 0 else "#000000"
                c.create_rectangle(x - 1 - (col + 1) * s, y_top + row * s, x - 1 - col * s, y_top + (row + 1) * s,
                                   fill=f, outline=f)

    def road(self, x0, x1, y0, y1, pct, proj_pct, col):
        """Car theme for the progress bar: the car drives towards the finish flag (the limit)."""
        c = self.c
        end = x1 - 6                      # leave room for the flag
        self.pill(x0, y0, end, y1, ROAD)
        span = end - x0
        mid = (y0 + y1) / 2
        if proj_pct and proj_pct > pct:  # faded stretch: where the car is projected to be at month end
            self.pill(x0, y0, x0 + max(10, span * proj_pct / 100), y1, mix(col, ROAD, 0.7))
        driven = x0 + max(10, span * min(pct, 100) / 100)
        self.pill(x0, y0, driven, y1, mix(col, ROAD, 0.4))
        c.create_line(driven + 4, mid, end - 4, mid, fill=LANE, dash=(4, 4))
        self.flag(x1, y0 - 14, y1)
        front = min(max(driven, x0 + 34), end)
        self.car(front, y0 + 5, col)

    def bar(self, x0, x1, y0, y1, pct, proj_pct, col):
        if self.bar_style == "car":
            self.road(x0, x1, y0 + 2, y1 + 2, pct, proj_pct, col)
        else:
            self.pill(x0, y0, x1, y1, TRACK)
            if proj_pct and proj_pct > pct:  # faded extension: where spend is projected to end the month
                self.pill(x0, y0, x0 + max(10, (x1 - x0) * proj_pct / 100), y1, mix(col, TRACK, 0.62))
            self.pill(x0, y0, x0 + max(10, (x1 - x0) * min(pct, 100) / 100), y1, col)

    def spend_tick(self):
        cache = claude_spend.read_cache() or {}
        wait = SPEND_BACKOFF if cache.get("status") == "rate limited" else SPEND_EVERY
        if not self.fetching and time.time() - cache.get("attempt_ts", 0) >= wait:
            self.fetching = True

            def work():
                try:
                    claude_spend.fetch()
                finally:
                    self.fetching = False
            threading.Thread(target=work, daemon=True).start()
        return cache

    def make_tip(self, sp, pc):
        month = f"{pc['frac'] * 100:.0f}% through the month"
        if not pc["proj"]:
            return f"{month}, too early to project."
        word = {"under": "Under pace", "at": "On pace", "over": "Over pace"}[pc["verdict"]]
        tail = f"limit hit ~{pc['hit']:%b} {pc['hit'].day}" if pc["hit"] else f"projected ${pc['proj']:,.0f} at month end"
        return f"{word}: {sp['pct']:.0f}% of the limit used, {month}.\n{tail[0].upper() + tail[1:]}."

    def draw(self, sp):
        c = self.c
        c.delete("all")
        now = time.time()
        W, H, tier = self.w, self.h, self.tier()
        stale = ("used" in sp) and (sp.get("status") != "ok" or now - sp.get("ts", 0) > 1200)
        dot = FAINT if "used" not in sp else (WARN if stale else OK)
        # menu button: a wider invisible box behind the dots makes it easy to hit
        my = 14 if tier == 0 else 23
        c.create_rectangle(W - PAD - 12, my - 8, W - PAD + 6, my + 12, fill=BG, outline="", tags="menu_btn")
        c.create_text(W - PAD - 3, my, text="\u22ef", anchor="center", fill=DIM, font=self.f_mid, tags=("menu_btn", "menu_dots"))
        self.tip_text = ""

        if "used" in sp:
            pct = sp["pct"]
            col = BAD if pct >= sp.get("crit", 90) else WARN if pct >= sp.get("warn", 75) else OK
            if stale:
                col = DIM
            big = f"${sp['used']:,.0f}"
            lim = f"/ ${sp['limit']:,.0f}"
            pc = claude_pace.pace(sp["used"], sp["limit"])
            proj_pct = min(pc["proj"] / sp["limit"] * 100, 100) if pc["proj"] and not stale else None
        if tier == 0:
            cy = H / 2 + 2
            c.create_oval(PAD - 6, cy - 4, PAD + 2, cy + 4, fill=dot, outline=dot)
            if "used" in sp:
                c.create_text(PAD + 10, cy, text=big, anchor="w", fill=TEXT, font=self.f_mid)
                c.create_text(PAD + 16 + self.f_mid.measure(big), cy + 1, text=lim, anchor="w", fill=DIM, font=self.f_sm)
                self.tip_text = self.make_tip(sp, pc)
                c.addtag_overlapping("tip", PAD - 8, cy - 14, W - PAD - 14, cy + 14)
            else:
                c.create_text(PAD + 10, cy, text="--", anchor="w", fill=FAINT, font=self.f_mid)
        elif tier == 1:
            y0 = max(56, H - 28)
            ty = y0 / 2 - 2
            c.create_oval(PAD - 6, 10, PAD + 2, 18, fill=dot, outline=dot)
            if "used" in sp:
                c.create_text(PAD, ty, text=big, anchor="w", fill=TEXT, font=self.f_big)
                bw = self.f_big.measure(big)
                c.create_text(PAD + bw + 6, ty + 8, text=lim, anchor="w", fill=DIM, font=self.f_sm)
                if PAD + bw + 6 + self.f_sm.measure(lim) + 50 < W - PAD:
                    c.create_text(W - PAD, ty + 18, text=f"{pct:.1f}%", anchor="e", fill=col, font=self.f_mid)
                self.bar(PAD, W - PAD, y0, y0 + 10, pct, proj_pct, col)
                self.tip_text = self.make_tip(sp, pc)
                c.addtag_overlapping("tip", PAD - 4, y0 - 4, W - PAD + 4, y0 + 14)
            else:
                c.create_text(PAD, ty, text="--", anchor="w", fill=FAINT, font=self.f_big)
        else:
            c.create_oval(PAD, 21, PAD + 8, 29, fill=dot, outline=dot)
            c.create_text(PAD + 16, 25, text="CLAUDE USAGE", anchor="w", fill=ACCENT, font=self.f_cap)
            if "used" in sp:
                hint = ago(now - sp.get("ts", now)) if not stale else f"{sp.get('status')}, {ago(now - sp.get('ts', now))}"
            else:
                hint = sp.get("status", "loading")
            if PAD + 16 + self.f_cap.measure("CLAUDE USAGE") + 12 + self.f_cap.measure(hint) < W - PAD - 18:
                c.create_text(W - PAD - 18, 25, text=hint, anchor="e", fill=FAINT, font=self.f_cap)
            if "used" in sp:
                c.create_text(PAD, 66, text=big, anchor="w", fill=TEXT, font=self.f_big)
                bw = self.f_big.measure(big)
                c.create_text(PAD + bw + 6, 74, text=lim, anchor="w", fill=DIM, font=self.f_sm)
                if PAD + bw + 6 + self.f_sm.measure(lim) + 50 < W - PAD:
                    c.create_text(W - PAD, 70, text=f"{pct:.1f}%", anchor="e", fill=col, font=self.f_mid)
                self.bar(PAD, W - PAD, 98, 108, pct, proj_pct, col)
                word = {"under": "Under pace", "at": "On pace", "over": "Over pace"}.get(pc["verdict"])
                if word:
                    if pc["hit"]:
                        detail = f"limit hit ~{pc['hit']:%b} {pc['hit'].day}"
                    else:
                        detail = f"on track for ${pc['proj']:,.0f} of ${sp['limit']:,.0f}"
                    c.create_text(PAD, 126, text=word, anchor="w", fill=DIM if stale else col_for(pc["verdict"]), font=self.f_semi_sm)
                    left_w = self.f_semi_sm.measure(word)
                    right_txt = detail
                else:
                    left = max(sp["limit"] - sp["used"], 0)
                    c.create_text(PAD, 126, text=f"${left:,.0f} left", anchor="w", fill=DIM, font=self.f_sm)
                    left_w = self.f_sm.measure(f"${left:,.0f} left")
                    right_txt = "too early in the month for a pace"
                if PAD + left_w + 12 + self.f_sm.measure(right_txt) < W - PAD:
                    c.create_text(W - PAD, 126, text=right_txt, anchor="e", fill=DIM if word else FAINT, font=self.f_sm)
                self.tip_text = self.make_tip(sp, pc)
                c.addtag_overlapping("tip", PAD - 4, 86, W - PAD + 4, 138)
            else:
                c.create_text(PAD, 70, text="--", anchor="w", fill=FAINT, font=self.f_big)

        # resize grip in the bottom-right corner
        g = self.GRIP
        c.create_rectangle(W - g, H - g, W, H, fill=BG, outline="", tags="grip")
        for k in range(3):
            c.create_line(W - 4 - 4 * k, H - 3, W - 3, H - 4 - 4 * k, fill=FAINT, tags="grip")
        c.tag_raise("grip")

        today = datetime.now().astimezone().date()
        u = self.usage
        if tier < 3:
            return

        c.create_line(PAD, 144, W - PAD, 144, fill=BORDER)

        # this machine
        c.create_text(PAD, 160, text="THIS MACHINE", anchor="w", fill=FAINT, font=self.f_cap)
        ti, tc, to = u.total(today)
        wi, wc, wo = u.total(today - timedelta(days=6))
        ctx_val, ctx_sub = "--", "no data"
        if u.latest:
            ctx_val = fmt(u.latest[1])
            ctx_sub = ago((datetime.now().astimezone() - u.latest[0]).total_seconds())
        cols = [("CONTEXT", ctx_val, ctx_sub), ("TODAY", fmt(ti + to), f"cache {fmt(tc)}"),
                ("7 DAYS", fmt(wi + wo), f"cache {fmt(wc)}")]
        cw = (W - 2 * PAD) / 3
        for n, (lab, val, sub) in enumerate(cols):
            x = PAD + n * cw
            c.create_text(x, 182, text=lab, anchor="w", fill=DIM, font=self.f_cap)
            c.create_text(x, 202, text=val, anchor="w", fill=TEXT, font=self.f_val)
            c.create_text(x, 220, text=sub, anchor="w", fill=FAINT, font=self.f_cap)

        if tier < 4:
            return
        # 7 day bars
        days = u.per_day(today)
        top = max([v for _, v in days] + [1])
        base, h = 288, 40
        bw_ = (W - 2 * PAD) / 7
        for n, (d, v) in enumerate(days):
            x = PAD + n * bw_
            bh = max(2, h * v / top) if v else 2
            colr = ACCENT if d == today else BAR_IDLE
            c.create_rectangle(x + 5, base - bh, x + bw_ - 5, base, fill=colr, outline=colr)
            c.create_text(x + bw_ / 2, base + 10, text=d.strftime("%a")[0],
                          fill=FAINT if d != today else DIM, font=self.f_cap)

        ct = cost_totals(today)
        if ct:
            c.create_text(W - PAD, 160, text=f"est. ${ct[0]:.2f} today", anchor="e", fill=FAINT, font=self.f_cap)

    # seasonal decoration (drawn behind and around the content, never in place of it)
    def set_theme(self, name):
        self.theme = name
        apply_theme(name)
        self.root.configure(bg=BG)
        self.c.config(bg=BG, highlightbackground=BORDER)
        self.flakes = []

    def decorate(self):
        if self.theme != "christmas":
            return
        c = self.c
        W, h = self.w, self.h
        # a string of lights hanging along the top edge (left out at the smallest size, where it would cover the amount)
        if self.tier() > 0:
            n = 13
            pts, step = [], (W - 24) / (n - 1)
            for k in range(n):
                pts += [12 + k * step, 4 if k % 2 == 0 else 7]  # the wire sags between hooks
            c.create_line(*pts, fill=mix(BORDER, TEXT, 0.15), smooth=True, tags="deco")
            for k in range(n):
                x, y = pts[2 * k], pts[2 * k + 1]
                col = BULBS[k % len(BULBS)]
                c.create_oval(x - 2.5, y + 1, x + 2.5, y + 7, fill=col, outline="", tags=("deco", "bulb"))
        # snow falls behind everything else
        if not self.flakes:
            self.flakes = [[random.uniform(0, W), random.uniform(0, h), random.choice((1, 1, 1.5, 2)),
                            random.uniform(0, 6.28), None] for _ in range(FLAKES)]
        for f in self.flakes:  # [x, y, radius, sway phase, canvas item]
            x, y, r = f[0], f[1], f[2]
            col = mix(BG, TEXT, 0.18 + 0.14 * r)
            f[4] = c.create_oval(x - r, y - r, x + r, y + r, fill=col, outline="", tags="snow")
        c.tag_lower("snow")

    def animate(self):
        if self.theme == "christmas" and self.flakes:
            c, h, W = self.c, self.h, self.w
            self.frame += 1
            for f in self.flakes:
                x, y, r, ph = f[:4]
                ph += 0.05
                y += 0.25 + 0.2 * r
                x = (x + 0.25 * math.sin(ph)) % W
                if y > h + 3:
                    y, x = -3, random.uniform(0, W)
                f[:4] = [x, y, r, ph]
                c.coords(f[4], x - r, y - r, x + r, y + r)
            if self.frame % 8 == 0:  # twinkle: dim a couple of bulbs, light the rest
                for k, item in enumerate(c.find_withtag("bulb")):
                    col = BULBS[k % len(BULBS)]
                    c.itemconfig(item, fill=mix(col, BG, 0.65) if random.random() < 0.25 else col)
        self.root.after(ANIM_MS if self.theme == "christmas" else 2000, self.animate)

    def refresh(self):
        try:
            want = theme_for(self.theme_setting, datetime.now().date())
            if want != self.theme:
                self.set_theme(want)
            sp = self.spend_tick()
            self.usage.scan()
            self.sp = sp
            self.draw(sp)
            self.decorate()
        except Exception as ex:  # keep the widget alive
            self.c.delete("all")
            self.c.create_text(PAD, 30, text=f"error: {ex}", anchor="w", fill=BAD, font=self.f_sm, width=self.w - 2 * PAD)
        self._job = self.root.after(REFRESH_MS, self.refresh)


def single_instance():
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        sys.exit(0)
    return sock


if __name__ == "__main__":
    _lock = single_instance()
    Overlay().root.mainloop()
