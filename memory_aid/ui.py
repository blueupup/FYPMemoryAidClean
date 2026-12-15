import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import font as tkfont

import cv2
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk

from . import config, live

# ---------- colours ----------
BG, PANEL, FIELD = "#F3F4F6", "#FFFFFF", "#F9FAFB"          # page, cards, text boxes
INK, SOFT, FAINT = "#111827", "#6B7280", "#9CA3AF"          # main text, secondary text, hints
LINE, LINE_DARK = "#E5E7EB", "#D1D5DB"
ACCENT, ACCENT_DOWN, ACCENT_SOFT = "#4F46E5", "#4338CA", "#EEF2FF"
GREEN, GREEN_SOFT = "#15803D", "#DCFCE7"
AMBER, AMBER_SOFT = "#B45309", "#FEF3C7"
RED, RED_SOFT = "#DC2626", "#FEE2E2"
DARK = "#0F172A"                                            # the camera panel
BLUE = ACCENT

FONT, HEAD = "Segoe UI", "Segoe UI Semibold"                # HEAD is checked when the window starts
MONO = "Consolas"
SCALE = 1.0                                                 # screen scaling (1.25 on many laptops), set at start
PHOTO_TYPES = [("Photos", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp"), ("All files", "*.*")]

CONFIDENCE = {   # what each level looks like: words, chip colour, word colour. It is not an accuracy (see live.confidence)
    "strong": ("Strong match", GREEN_SOFT, GREEN),
    "good": ("Good match", "#ECFCCB", "#3F6212"),
    "borderline": ("Borderline match", AMBER_SOFT, AMBER),
}

MESSAGES = {
    "not sure": ("I am not sure who this is", "It is fine to ask them their name.", AMBER),
    "no face": ("I cannot see a face", "Please look at the camera and try again.", AMBER),
    "several faces": ("One person at a time, please", "Or switch on “Several people at once” below.", AMBER),
    "error": ("Something went wrong", "Please try again.", AMBER),
}


def plain(result):
    """An enrolment result in words a family member can act on. Returns (text, colour)."""
    if result.enrolled:
        text = ("Added. The photo was clear enough to use as it is." if result.decision == "as is"
                else "Added. The photo was repaired first.")
        notes = {
            "similar_other": f"Please check: it looks a little like {result.other_person}.",
            "low_own": (f"Please check this is {result.person}. It looks different from their other photos, "
                        "which is normal when the photos are many years apart."),
            "drift": "The repair changed the face a lot. A clearer photo would be safer.",
        }
        extra = [notes[f] for f in result.flags if f in notes]
        return " ".join([text] + extra), (AMBER if extra else GREEN)
    reasons = {
        "unreadable": "This file could not be opened as a picture.",
        "several_faces": "Not added. This photo shows more than one person. Please crop it to one person.",
        "poor_quality": ("Not added. The face in this photo is too small or too unclear to recognise safely. "
                         "Please try a sharper photo, or take one with the camera if the person is here."),
        "no_face": "Not added. No face could be found, even after repairing the photo. Please try another photo.",
        "restore_failed": "Not added. The photo needed repairing and the repair did not work. Please try another photo.",
        "matches_other": f"Not added. This looks like {result.other_person}, who is already added.",
    }
    return reasons.get(result.problem, "Not added. Something went wrong with this photo."), RED


# =============================================================================
# The look: small building blocks
# =============================================================================

def px(n):
    # a size in pixels that follows the screen scaling, so the window looks the same on every laptop
    return max(1, int(round(n * SCALE)))


def head(size):
    return (HEAD, size) if HEAD != FONT else (FONT, size, "bold")


def initials(name):
    words = name.split()
    return "".join(w[0] for w in words[:2]).upper() or "?"


_shapes = {}


def rounded(w, h, r, fill=None, outline=None, shadow=0):
    """A rounded rectangle as a picture. Drawn three times too large and shrunk, which gives smooth edges.
    shadow is the margin kept around the shape for a soft shadow."""
    key = (w, h, r, fill, outline, shadow)
    if key not in _shapes:
        k, m = 3, shadow
        shape = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
        ImageDraw.Draw(shape).rounded_rectangle([m * k, m * k, (w - m) * k - 1, (h - m) * k - 1], r * k,
                                                fill=fill, outline=outline, width=k if outline else 0)
        shape = shape.resize((w, h), Image.LANCZOS)
        if shadow:
            under = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(under).rounded_rectangle([m, m + m // 4, w - m - 1, h - m - 1 + m // 4], r,
                                                    fill=(15, 23, 42, 30))
            under = under.filter(ImageFilter.GaussianBlur(m / 2.2))
            under.alpha_composite(shape)
            shape = under
        photo = ImageTk.PhotoImage(shape)
        if w * h > 150_000:                                # large shapes (cards) change with the window, so are not kept
            return photo
        if len(_shapes) > 300:
            _shapes.clear()
        _shapes[key] = photo
    return _shapes[key]


KINDS = {   # fill, fill under the mouse, text, border, then the same when switched off
    "primary": dict(fill=ACCENT, hover=ACCENT_DOWN, fg="#FFFFFF", line=None, off="#C7D2FE", off_fg="#FFFFFF"),
    "secondary": dict(fill=PANEL, hover="#F3F4F6", fg=INK, line=LINE_DARK, off=PANEL, off_fg="#C4C9D0"),
    "danger": dict(fill=PANEL, hover=RED_SOFT, fg=RED, line="#FECACA", off=PANEL, off_fg="#C4C9D0"),
    "ghost": dict(fill=None, hover="#E5E7EB", fg=SOFT, line=None, off=None, off_fg="#C4C9D0"),
    "dark": dict(fill="#1E293B", hover="#334155", fg="#FFFFFF", line=None, off="#1E293B", off_fg="#64748B"),
}


class Button(tk.Canvas):
    """A rounded button. Takes text=, command=, state= and kind= in configure, like an ordinary button."""

    def __init__(self, parent, text="", command=None, kind="secondary", size=12, bold=False, padx=18, pady=9,
                 radius=10, width=None, stretch=False, bg=None):
        self._text, self._command, self._kind, self._state = text, command, kind, "normal"
        self._over = False
        self._font = tkfont.Font(family=HEAD if bold else FONT, size=size,
                                 weight="bold" if bold and HEAD == FONT else "normal")
        self._padx, self._pady, self._radius = px(padx), px(pady), px(radius)
        self._fixed = None if width is None else px(width)
        self._stretch = stretch                            # True: the layout decides the width
        w, h = self._wanted()
        super().__init__(parent, width=w, height=h, bg=bg or parent.cget("bg"), highlightthickness=0, bd=0,
                         takefocus=0)
        self._shape = None
        self._image = self.create_image(0, 0, anchor="nw")
        self._label = self.create_text(w // 2, h // 2, text=text, font=self._font)
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _wanted(self):
        return self._fixed or self._font.measure(self._text) + 2 * self._padx, \
               self._font.metrics("linespace") + 2 * self._pady

    def _hover(self, over):
        self._over = over
        self._draw()

    def _click(self, event):
        inside = 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
        if self._state == "normal" and inside and self._command:
            self._command()

    def _draw(self):
        w = self.winfo_width() if self.winfo_width() > 1 else self.winfo_reqwidth()
        h = self.winfo_height() if self.winfo_height() > 1 else self.winfo_reqheight()
        look = KINDS[self._kind]
        on = self._state == "normal"
        fill = (look["hover"] if self._over else look["fill"]) if on else look["off"]
        line = look["line"] if on or self._kind != "primary" else None
        self._shape = rounded(w, h, min(self._radius, h // 2), fill, line) if fill or line else ""
        self.itemconfigure(self._image, image=self._shape)
        self.itemconfigure(self._label, text=self._text, fill=look["fg"] if on else look["off_fg"])
        self.coords(self._label, w // 2, h // 2 - 1)
        tk.Canvas.configure(self, cursor="hand2" if on else "arrow")

    def configure(self, cnf=None, **kw):
        kw = {**(cnf or {}), **kw}
        mine = [k for k in ("text", "command", "kind", "state") if k in kw]
        for k in mine:
            setattr(self, "_" + k, kw.pop(k))
        if kw:
            tk.Canvas.configure(self, **kw)
        if mine:
            if not self._stretch:
                w, h = self._wanted()
                tk.Canvas.configure(self, width=w, height=h)
            self._draw()
    config = configure

    def cget(self, key):
        return getattr(self, "_" + key) if key in ("text", "command", "kind", "state") else tk.Canvas.cget(self, key)


class Toggle(tk.Frame):
    """A switch with a label, tied to a True or False variable."""

    def __init__(self, parent, text, variable, command=None, size=12, fg=INK):
        super().__init__(parent, bg=parent.cget("bg"))
        self.var, self.command = variable, command
        self.w, self.h = px(44), px(24)
        self.track = tk.Canvas(self, width=self.w, height=self.h, bg=self.cget("bg"), highlightthickness=0,
                               bd=0, cursor="hand2", takefocus=0)
        self.track.pack(side="left")
        label = tk.Label(self, text=text, font=(FONT, size), bg=self.cget("bg"), fg=fg, cursor="hand2")
        label.pack(side="left", padx=(px(10), 0))
        for w in (self.track, label):
            w.bind("<Button-1>", self._flip)
        variable.trace_add("write", lambda *a: self._draw())
        self._draw()

    def _flip(self, event=None):
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def _draw(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:                                # the window has already closed
            return
        on = bool(self.var.get())
        gap, knob = px(3), self.h - 2 * px(3)
        self._a = rounded(self.w, self.h, self.h // 2, ACCENT if on else "#CBD5E1")
        self._b = rounded(knob, knob, knob // 2, "#FFFFFF")
        self.track.delete("all")
        self.track.create_image(0, 0, anchor="nw", image=self._a)
        self.track.create_image(self.w - knob - gap if on else gap, gap, anchor="nw", image=self._b)


class Avatar(tk.Canvas):
    """A coloured circle with one or two letters in it."""

    def __init__(self, parent, size, text_size, bg=None):
        self.size = px(size)
        super().__init__(parent, width=self.size, height=self.size, bg=bg or parent.cget("bg"),
                         highlightthickness=0, bd=0)
        self._image = self.create_image(0, 0, anchor="nw")
        self._label = self.create_text(self.size // 2, self.size // 2 - 1, font=head(text_size))

    def show(self, text, fill, fg):
        self._shape = rounded(self.size, self.size, self.size // 2, fill)
        self.itemconfigure(self._image, image=self._shape)
        self.itemconfigure(self._label, text=text, fill=fg)


class Chip(tk.Canvas):
    def __init__(self, parent, size=13, bg=None):
        super().__init__(parent, width=1, height=1, bg=bg or parent.cget("bg"), highlightthickness=0, bd=0)
        self._font = tkfont.Font(family=HEAD, size=size, weight="bold" if HEAD == FONT else "normal")
        self._image = self.create_image(0, 0, anchor="nw")
        self._dot = self.create_oval(0, 0, 0, 0, width=0)
        self._label = self.create_text(0, 0, anchor="w", font=self._font)

    def show(self, text, fill, fg):
        h = self._font.metrics("linespace") + px(14)
        dot, gap = px(9), px(9)
        w = px(16) + dot + gap + self._font.measure(text) + px(18)
        tk.Canvas.configure(self, width=w, height=h)
        self._shape = rounded(w, h, h // 2, fill)
        self.itemconfigure(self._image, image=self._shape)
        self.coords(self._dot, px(16), (h - dot) // 2, px(16) + dot, (h + dot) // 2)
        self.itemconfigure(self._dot, fill=fg)
        self.coords(self._label, px(16) + dot + gap, h // 2 - 1)
        self.itemconfigure(self._label, text=text, fill=fg)


class Card(tk.Canvas):

    def __init__(self, parent, fill=PANEL, radius=18, shadow=10, bg=None):
        super().__init__(parent, width=1, height=1, bg=bg or parent.cget("bg"), highlightthickness=0, bd=0)
        self.fill, self.radius, self.shadow = fill, px(radius), px(shadow)
        self.inset = self.shadow + int(self.radius * 0.3) + 1     # keeps the square body inside the round corners
        self.body = tk.Frame(self, bg=fill)
        self._image = self.create_image(0, 0, anchor="nw")
        self._shape, self._size = None, None
        self.bind("<Configure>", self._resize)

    def _resize(self, event):
        w, h = event.width, event.height
        if (w, h) == self._size or w < 2 * self.inset + 4 or h < 2 * self.inset + 4:
            return
        self._size = (w, h)
        self._shape = rounded(w, h, self.radius, self.fill, LINE, self.shadow)
        self.itemconfigure(self._image, image=self._shape)
        self.body.place(x=self.inset, y=self.inset, width=w - 2 * self.inset, height=h - 2 * self.inset)


def text_box(parent, value="", width=30, size=13):
    """A text box with a thin border that turns to the accent colour while it is being typed in.
    Returns (frame to place, variable, entry)."""
    frame = tk.Frame(parent, bg=FIELD, highlightthickness=1, highlightbackground=LINE_DARK, highlightcolor=ACCENT)
    var = tk.StringVar(value=value)
    entry = tk.Entry(frame, textvariable=var, font=(FONT, size), width=width, bd=0, relief="flat", bg=FIELD,
                     fg=INK, insertbackground=INK, disabledbackground=FIELD, disabledforeground=SOFT,
                     highlightthickness=0)
    entry.pack(padx=px(10), pady=px(7))
    entry.bind("<FocusIn>", lambda e: frame.configure(highlightbackground=ACCENT))
    entry.bind("<FocusOut>", lambda e: frame.configure(highlightbackground=LINE_DARK))
    return frame, var, entry


# =============================================================================
# The camera
# =============================================================================

class Camera:
    def __init__(self, index):
        self.index = config.CAMERA_INDEX if index is None else index
        self.state = "starting"                # "starting", "on" or "off"
        self._frame, self._lock, self._stop = None, threading.Lock(), False
        threading.Thread(target=self._run, daemon=True).start()
    
    def _run(self):
        if self.index < 0:                     # -1 means "start without a camera"
            self.state = "off"
            return
        cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap.release()
            self.state = "off"
            return
        self.state = "on"
        while not self._stop:
            ok, frame = cap.read()
            if not ok:
                self.state = "off"
                break
            with self._lock:
                self._frame = frame
        cap.release()

    def latest(self):
        with self._lock:
            return None if self._frame is None or self.state != "on" else self._frame.copy()

    def close(self):
        self._stop = True


# =============================================================================
# The window
# =============================================================================

class App:
    def __init__(self, store, camera=None):
        global SCALE, HEAD
        self.store = store
        self.camera_index = camera
        self.engine = threading.Lock()         # one piece of model or gallery work at a time
        self.inbox = queue.Queue()             # messages from the background threads
        self.ready = False                     # True once the models are loaded
        self.busy = False                      # True while a request is being answered
        self.screen = "main"
        self.still = None                      # a photo file being shown in place of the camera
        self.shown = 0                         # counts answers, so an old "clear the screen" timer does nothing
        self.picture = None
        self.selected = None                   # the person picked on the family screen
        self.rows = {}                         # family screen: name -> the widgets of that person's row
        self.panel = None                      # the small window of screen mode, while it is open
        self.closed = False

        self.root = tk.Tk()
        self.root.title("Memory aid")
        self.root.configure(bg=BG)
        SCALE = self.root.winfo_fpixels("1i") / 96
        if HEAD not in tkfont.families(self.root):
            HEAD = FONT
        self.root.minsize(px(980), px(640))
        try:
            self.root.state("zoomed")          # start maximised
        except tk.TclError:
            pass
        self.voice = tk.BooleanVar(value=store.settings.get("voice", True))
        self.details = tk.BooleanVar(value=store.settings.get("details", False))
        self.many = tk.BooleanVar(value=store.settings.get("camera_many", False))   # several people at once
        self.snapshot = None                   # a picture with name tags, shown in place of the camera for a while
        self._tag_font = None

        self.main = tk.Frame(self.root, bg=BG)
        self.family = tk.Frame(self.root, bg=BG)
        self.compare = tk.Frame(self.root, bg=BG)
        self._build_main()
        self._build_family()
        self._build_compare()

        self.main.pack(fill="both", expand=True)

        self.root.bind("<space>", lambda e: self.ask() if self.root.focus_get() is not None
                       and self.root.focus_get().winfo_toplevel() is self.root else None)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.camera = Camera(self.camera_index)
        threading.Thread(target=self._load_models, daemon=True).start()
        self._idle()
        self._tick()

    # ------------------------------------------------------------------ main screen

    def _build_main(self):
        m = self.main
        edge = px(28)
        m.columnconfigure(0, weight=3, uniform="main")
        m.columnconfigure(1, weight=2, uniform="main")
        m.rowconfigure(1, weight=1)

        top = tk.Frame(m, bg=BG)
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=edge, pady=(px(18), px(6)))
        tk.Label(top, text="Memory aid", font=head(18), bg=BG, fg=INK).pack(side="left")
        Button(top, text="Family", command=self.show_family, kind="secondary", size=11, padx=18, pady=7,
               radius=18).pack(side="right")
        Button(top, text="Video call mode", command=self.show_screen, kind="secondary", size=11, padx=18, pady=7,
               radius=18).pack(side="right", padx=px(10))
        Button(top, text="Compare/Testing Mode", command=self.show_test, kind="secondary", size=11, padx=18,pady=7,radius=18).pack(side="right",padx=(10))

        # the camera: one dark rounded panel, drawn as a single picture on every tick
        self.preview = tk.Canvas(m, bg=BG, highlightthickness=0, bd=0)
        self.preview.grid(row=1, column=0, sticky="nsew", padx=(edge, px(4)), pady=px(10))
        self.preview.create_image(0, 0, anchor="nw", tags="pic")
        self.preview.create_text(0, 0, tags="msg", fill="#CBD5E1", font=(FONT, 15), justify="center")
        self.preview.create_image(px(16), px(16), anchor="nw", tags="chip")
        self.preview.create_text(0, 0, tags="chiptext", fill="#FFFFFF", font=(FONT, 10), anchor="w")
        self.retry = Button(self.preview, text="Try the camera again", command=self.retry_camera, kind="dark",
                            size=12, bg=DARK)
        self._panel = None                     # the empty camera panel, rebuilt when the window changes size

        self.answer_card = Card(m)
        self.answer_card.grid(row=1, column=1, sticky="nsew", padx=(px(4), edge - px(10)), pady=0)
        inner = tk.Frame(self.answer_card.body, bg=PANEL)
        inner.place(relx=0.5, rely=0.5, anchor="center")
        self.answer_inner = inner                  # one person's answer
        self.group = tk.Frame(self.answer_card.body, bg=PANEL)   # several people's answer, shown in its place
        self.badge = Avatar(inner, 84, 26)
        self.line1 = tk.Label(inner, font=head(34), bg=PANEL, fg=INK, justify="center")
        self.line2 = tk.Label(inner, font=(FONT, 20), bg=PANEL, fg=INK, justify="center")
        self.line3 = tk.Label(inner, font=(FONT, 15), bg=PANEL, fg=SOFT, justify="center")
        self.line4 = tk.Label(inner, font=(MONO, 10), bg=PANEL, fg=FAINT, justify="center")
        self.chip = Chip(inner)
        self.chip_note = tk.Label(inner, font=(FONT, 12), bg=PANEL, fg=AMBER, justify="center")
        self.line1.pack(pady=(0, px(6)))
        self.line2.pack(pady=px(2))
        self.line3.pack(pady=px(8))
        self.line4.pack(pady=(px(14), 0))
        self.answer_card.body.bind("<Configure>", self._wrap_answer)

        self.button = Button(m, text="Getting ready...", command=self.ask, kind="primary", size=24, bold=True,
                             pady=20, radius=18, stretch=True)
        self.button.configure(state="disabled")
        self.button.grid(row=2, column=0, columnspan=2, sticky="ew", padx=edge, pady=(px(6), px(8)))

        foot = tk.Frame(m, bg=BG)
        foot.grid(row=3, column=0, columnspan=2, sticky="ew", padx=edge, pady=(0, px(16)))
        Toggle(foot, "Say the answer out loud", self.voice, self._save_choices, size=12).pack(side="left")
        Toggle(foot, "Several people at once", self.many, self._save_choices, size=12).pack(side="left",
                                                                                          padx=(px(24), 0))
        tk.Label(foot, text="The space bar works too", font=(FONT, 11), bg=BG, fg=FAINT).pack(side="left",
                                                                                                padx=px(24))
        self.try_photo = Button(foot, text="Try with a photo file", command=self.ask_with_file, kind="secondary",
                                size=10, padx=14, pady=6)
        self._show_details_tools()

    def _wrap_answer(self, event):
        for line in (self.line1, self.line2, self.line3, self.line4, self.chip_note):
            line.configure(wraplength=max(px(200), event.width - px(40)))

    def _say(self, line1, line2="", line3="", line4="", colour=INK, badge=None, level="", note=""):
        # badge is (letters, circle colour, letter colour), or None for no circle.
        # level is "strong", "good" or "borderline" for a name, shown as a chip under the details
        self.group.place_forget()                  # one answer at a time: a list of several people goes away
        self.answer_inner.place(relx=0.5, rely=0.5, anchor="center")
        if badge:
            self.badge.show(*badge)
            self.badge.pack(before=self.line1, pady=(0, px(18)))
        else:
            self.badge.pack_forget()
        self.chip.pack_forget()
        self.chip_note.pack_forget()
        if level in CONFIDENCE:
            self.chip.show(*CONFIDENCE[level])
            self.chip.pack(before=self.line4, pady=(px(12), 0))
            if note:
                self.chip_note.configure(text=note)
                self.chip_note.pack(before=self.line4, pady=(px(6), 0))
        self.line1.configure(text=line1, fg=colour)
        self.line2.configure(text=line2)
        self.line3.configure(text=line3)
        self.line4.configure(text=line4 if self.details.get() else "")

    def _idle(self):
        self.still = None
        self.snapshot = None
        if not self.store.names():
            self._say("Nobody has been added yet", "Ask a family member to press Family and add people.", colour=SOFT)
        else:
            self._say("Press the button", "to ask who this is.", colour=SOFT)
        self._set_button()

    def _set_button(self):
        if not self.ready:
            text, on = "Getting ready...", False
        elif self.busy:
            text, on = "Looking...", False
        else:
            text, on = "Who is this?", bool(self.store.names())
        self.button.configure(text=text, state="normal" if on else "disabled")

    def ask(self, img=None):
        """One request. img is a photo file's picture, or None for the camera."""
        if not self.ready or self.busy or self.screen != "main" or not self.store.names():
            return
        if img is None:
            img = self.camera.latest()
            self.still = None
            if img is None:
                self._say("The camera is not working", "Ask a family member to check it.", colour=INK,
                          badge=("!", AMBER_SOFT, AMBER))
                self._expire()
                return
        else:
            self.still = img
        self.busy = True
        self._set_button()
        many = self.many.get()
        mirrored = self.still is None                      # a camera frame is shown mirrored, a photo file is not

        def work():
            try:
                with self.engine:
                    if many:
                        result = live.recognise_group(img, self.store, mirror=mirrored)
                    else:
                        result = live.recognise(img, self.store)
            except Exception as e:                         # never leave the button stuck on "Looking..."
                result = {"kind": "error", "speech": "", "answer": None, "ms": 0, "error": str(e),
                          "relationship": "", "about": ""}
            self.inbox.put(lambda: self._answered(result, img, mirrored))
        threading.Thread(target=work, daemon=True).start()

    def ask_with_file(self):
        path = filedialog.askopenfilename(parent=self.root, title="Choose a photo to try", filetypes=PHOTO_TYPES)
        if not path:
            return
        img = cv2.imread(path)
        if img is None:
            messagebox.showinfo("Memory aid", "That file could not be opened as a picture.", parent=self.root)
            return
        self.ask(img)

    def _answered(self, result, img=None, mirrored=False):
        self.busy = False
        self._set_button()
        self.snapshot = None
        if result["kind"] == "group":
            self._show_group(result, img, mirrored)
            live.log_screen(self.store, result, "camera")  # counts and timing only, never the names
            if self.voice.get():
                live.speak(result["speech"])
            self._expire()
            return
        a = result["answer"]
        tech = result.get("error", "")
        if a is not None:
            second = f"   runner up {a.runner_up} {a.runner_up_score:.3f}" if a.runner_up else ""
            tech = (f"best {a.best} {a.score:.3f}{second}\n"
                    f"threshold {self.store.settings['threshold']}   rule {self.store.settings['rule']}   "
                    f"{result['ms']:.0f} ms")
        elif result["kind"] != "error":
            tech = f"{result['ms']:.0f} ms"
        if result["kind"] == "named":
            self._say(a.name, result["relationship"], result["about"], tech, INK,
                      badge=(initials(a.name), GREEN_SOFT, GREEN), level=result["confidence"],
                      note=result["confidence_note"])
        else:
            big, small, colour = MESSAGES[result["kind"]]
            self._say(big, small, "", tech, INK,
                      badge=("?" if result["kind"] == "not sure" else "!", AMBER_SOFT, colour))
        if result["kind"] != "error":
            live.log_request(self.store, result)           # latency and outcome only, never the name
            if self.voice.get():
                live.speak(result["speech"])
        self._expire()

    def _show_group(self, result, img, mirrored):
        """Several people: one row each, left to right as the user sees them, and the picture with name tags."""
        self.answer_inner.place_forget()
        self.group.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.9)
        self._group_rows(result, compact=False)
        self.group.update_idletasks()
        if self.group.winfo_reqheight() > self.answer_card.body.winfo_height() - px(16):
            self._group_rows(result, compact=True)         # a small window: the same list, tighter
        if img is not None:
            # the picture that was checked, with a tag on each face, stays up for a while: on a live picture
            # the tags would drift away from people as they move
            seconds = config.GROUP_TAG_SECONDS if mirrored else config.UI_RESULT_SECONDS
            self.snapshot = {"frame": cv2.flip(img, 1) if mirrored else img, "faces": result["faces"],
                             "label": "Snapshot" if mirrored else "Photo file", "until": time.monotonic() + seconds}

    def _group_rows(self, result, compact):
        for child in self.group.winfo_children():
            child.destroy()
        faces = result["faces"]
        wrap = max(px(160), self.answer_card.body.winfo_width() - px(130))
        tk.Label(self.group, text=f"I can see {len(faces)} people", font=head(20 if compact else 24), bg=PANEL,
                 fg=INK, anchor="w").pack(fill="x", pady=(0, px(6 if compact else 12)))
        for f in faces:
            if f["kind"] == "named":
                letters, fill, fg, title = initials(f["name"]), GREEN_SOFT, GREEN, f["name"]
                under = f["relationship"]
            elif f["kind"] == "not sure":
                letters, fill, fg, title, under = "?", AMBER_SOFT, AMBER, "Not sure who this is", "It is fine to ask."
            else:
                letters, fill, fg, title, under = "…", BG, SOFT, "Too far away to tell", "Ask them to come closer."
            level = note = ""
            if f["confidence"]:
                level, _, colour = CONFIDENCE[f["confidence"]]
                note = f" · {f['confidence_note']}" if f["confidence_note"] else ""
            if compact:                                    # the hints go, the level joins the relationship
                under = f["relationship"] if f["kind"] == "named" else ""
            row = tk.Frame(self.group, bg=PANEL)
            row.pack(fill="x", pady=px(3 if compact else 6))
            face = Avatar(row, 40 if compact else 52, 13 if compact else 16)
            face.show(letters, fill, fg)
            face.pack(side="left", anchor="n", padx=(0, px(14)))
            words = tk.Frame(row, bg=PANEL)
            words.pack(side="left", fill="x", expand=True)
            tk.Label(words, text=f["place"], font=(FONT, 10 if compact else 11), bg=PANEL, fg=SOFT,
                     anchor="w").pack(anchor="w")
            tk.Label(words, text=title, font=head(16 if compact else 19), bg=PANEL, fg=INK, anchor="w",
                     justify="left", wraplength=wrap).pack(anchor="w")
            if under:
                tk.Label(words, text=under, font=(FONT, 12 if compact else 13), bg=PANEL, fg=SOFT, anchor="w",
                         justify="left", wraplength=wrap).pack(anchor="w")
            if level:
                tk.Label(words, text=level + note, font=(FONT, 10 if compact else 11), bg=PANEL, fg=colour,
                         anchor="w", justify="left", wraplength=wrap).pack(anchor="w")
        if result["left_out"]:
            more = result["left_out"]
            tk.Label(self.group, text=f"{more} more {'person was' if more == 1 else 'people were'} not checked. "
                                      f"Only the {config.GROUP_MAX_FACES} nearest are.",
                     font=(FONT, 11), bg=PANEL, fg=SOFT, anchor="w", justify="left",
                     wraplength=wrap + px(60)).pack(fill="x", pady=(px(6), 0))
        if self.details.get():
            scores = ", ".join(f"{f['answer'].score:.3f}" for f in faces if f["answer"] is not None)
            tk.Label(self.group, text=f"best scores {scores}\nthreshold {self.store.settings['threshold']}   "
                                      f"{result['ms']:.0f} ms",
                     font=(MONO, 10), bg=PANEL, fg=FAINT, anchor="w", justify="left").pack(fill="x", pady=(px(12), 0))

    def _expire(self):
        # clear the answer after a while, unless a newer answer has replaced it by then
        self.shown += 1
        mine = self.shown
        self.root.after(config.UI_RESULT_SECONDS * 1000,
                        lambda: self._idle() if self.shown == mine and not self.busy and not self.closed else None)

    def retry_camera(self):
        self.camera.close()
        self.camera = Camera(self.camera_index if self.camera_index is None or self.camera_index >= 0 else None)

    # ------------------------------------------------------------------ family screen

    def _build_family(self):
        f = self.family
        edge = px(28)
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)

        top = tk.Frame(f, bg=BG)
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=edge, pady=(px(18), px(6)))
        self.back = Button(top, text="‹  Back", command=self.show_main, kind="secondary", size=11, padx=16,
                           pady=7, radius=18)
        self.back.pack(side="left")
        titles = tk.Frame(top, bg=BG)
        titles.pack(side="left", padx=px(18))
        tk.Label(titles, text="Family", font=head(18), bg=BG, fg=INK).pack(anchor="w")
        tk.Label(titles, text="The people the memory aid knows", font=(FONT, 11), bg=BG, fg=SOFT).pack(anchor="w")

        # a tip with a coloured bar down its left side
        tip_box = tk.Frame(f, bg=ACCENT_SOFT)
        tip_box.grid(row=1, column=0, columnspan=2, sticky="ew", padx=edge, pady=(px(8), px(6)))
        tk.Frame(tip_box, bg=ACCENT, width=px(4)).pack(side="left", fill="y")
        tip = tk.Label(tip_box, text="Tip: add two photos of each person from different ages, for example one old "
                                     "photo and one recent photo. In this project's tests, people were named "
                                     "correctly more often that way.",
                       font=(FONT, 11), bg=ACCENT_SOFT, fg="#3730A3", justify="left", wraplength=900, anchor="w")
        tip.pack(side="left", padx=px(14), pady=px(10))
        f.bind("<Configure>", lambda e: e.widget is f and [w.configure(wraplength=max(400, e.width - px(120)))
                                                           for w in (tip, self.note)])

        # the list of people: a card with one row per person, scrolled with the mouse wheel
        card = Card(f)
        card.grid(row=2, column=0, sticky="nsew", padx=(edge - px(10), px(4)), pady=0)
        self.scroll = tk.Scrollbar(card.body)
        self.list_canvas = tk.Canvas(card.body, bg=PANEL, highlightthickness=0, bd=0,
                                     yscrollcommand=self.scroll.set)
        self.list_canvas.pack(side="left", fill="both", expand=True)
        self.scroll.configure(command=self.list_canvas.yview)
        self.list = tk.Frame(self.list_canvas, bg=PANEL)
        inside = self.list_canvas.create_window(0, 0, anchor="nw", window=self.list)
        self.list_canvas.bind("<Configure>", lambda e: (self.list_canvas.itemconfigure(inside, width=e.width),
                                                        self._list_scroll()))
        self.list.bind("<Configure>", lambda e: self._list_scroll())
        self.list_canvas.bind("<Enter>", lambda e: self.root.bind_all("<MouseWheel>", self._wheel))
        self.list_canvas.bind("<Leave>", lambda e: self.root.unbind_all("<MouseWheel>"))

        side = tk.Frame(f, bg=BG)
        side.grid(row=2, column=1, sticky="n", padx=(px(14), edge), pady=px(10))

        def side_button(text, command, kind):
            b = Button(side, text=text, command=command, kind=kind, size=12, width=210, pady=11, radius=12,
                       bold=kind == "primary")
            b.pack(pady=(0, px(10)))
            return b
        self.add_button = side_button("Add a person", self.add_person, "primary")
        self.more_button = side_button("Add more photos", self.add_photos, "secondary")
        self.edit_button = side_button("Change details", self.change_details, "secondary")
        self.remove_button = side_button("Remove", self.remove_person, "danger")

        foot = tk.Frame(f, bg=BG)
        foot.grid(row=3, column=0, columnspan=2, sticky="ew", padx=edge, pady=(px(4), px(16)))
        self.note = tk.Label(foot, font=(FONT, 12), bg=BG, fg=INK, justify="left", anchor="w", wraplength=900)
        self.note.pack(anchor="w")
        self.adjust = Button(foot, text="Adjust now", command=self.adjust_now, kind="secondary", size=10,
                             padx=14, pady=6)
        self.tech = tk.Label(foot, font=(MONO, 10), bg=BG, fg=SOFT, justify="left", anchor="w")
        tk.Label(foot, text="Photos are never saved. Only a number code of each face is kept, on this computer.",
                 font=(FONT, 11), bg=BG, fg=SOFT).pack(anchor="w", pady=(px(8), px(8)))
        Toggle(foot, "Show technical details (scores, threshold, timing)", self.details, self._details_changed,
               size=11, fg=SOFT).pack(anchor="w")

    def _list_scroll(self):
        # the scroll bar only appears when the list is longer than the card
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))
        if self.list.winfo_reqheight() > self.list_canvas.winfo_height() > 1:
            self.scroll.pack(side="right", fill="y", before=self.list_canvas)
        else:
            self.scroll.pack_forget()
            self.list_canvas.yview_moveto(0)

    def _wheel(self, event):
        if self.list.winfo_reqheight() > self.list_canvas.winfo_height():
            self.list_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _selected(self):
        return self.selected if self.selected in self.store.names() else None

    def select(self, name):
        if self.busy:
            return
        self.selected = name
        for person, widgets in self.rows.items():
            colour = ACCENT_SOFT if person == name else PANEL
            for w in widgets:
                w.configure(bg=colour)
        self._family_buttons()

    def _person_row(self, name):
        k = sum(r["person"] == name for r in self.store.refs)
        d = self.store.info(name)
        row = tk.Frame(self.list, bg=PANEL, cursor="hand2")
        row.pack(fill="x")
        face = Avatar(row, 44, 14)
        face.show(initials(name), "#E0E7FF" if k > 1 else AMBER_SOFT, ACCENT if k > 1 else AMBER)   # amber: only one photo
        face.pack(side="left", padx=(px(14), px(14)), pady=px(12))
        words = tk.Frame(row, bg=PANEL)
        words.pack(side="left", fill="x", expand=True)
        top = tk.Label(words, text=name, font=head(14), bg=PANEL, fg=INK, anchor="w")
        top.pack(anchor="w")
        under = tk.Label(words, text=" · ".join(v for v in (d["relationship"], d["about"]) if v) or "No details yet",
                         font=(FONT, 11), bg=PANEL, fg=SOFT, anchor="w")
        under.pack(anchor="w")
        count = tk.Label(row, text=f"{k} photo" + ("" if k == 1 else "s"), font=(FONT, 11), bg=PANEL,
                         fg=SOFT if k > 1 else AMBER)
        count.pack(side="right", padx=px(18))
        tk.Frame(self.list, bg=LINE, height=1).pack(fill="x", padx=px(14))
        widgets = [row, face, words, top, under, count]
        for w in widgets:
            w.bind("<Button-1>", lambda e, n=name: self.select(n))
        return widgets

    def _family_buttons(self):
        state = "normal" if self._selected() and not self.busy else "disabled"
        for b in (self.more_button, self.edit_button, self.remove_button):
            b.configure(state=state)
        for b in (self.add_button, self.back, self.adjust):
            b.configure(state="disabled" if self.busy else "normal")

    def refresh_family(self, note=None):
        keep = self._selected()
        for child in self.list.winfo_children():
            child.destroy()
        self.rows = {name: self._person_row(name) for name in self.store.names()}
        if not self.rows:
            tk.Label(self.list, text="Nobody has been added yet", font=head(15), bg=PANEL, fg=SOFT
                     ).pack(pady=(px(70), px(4)))
            tk.Label(self.list, text="Press \"Add a person\" to begin.", font=(FONT, 12), bg=PANEL, fg=FAINT).pack()
        self.selected = None
        if keep:
            self.select(keep)

        current = self.store.calibration_is_current()
        self.adjust.pack_forget()
        self.tech.pack_forget()
        if note is None:
            if not self.store.names():
                note = "Nobody has been added yet. Press \"Add a person\" to begin."
            elif current:
                note = "The memory aid is adjusted for this list of people."
            else:
                note = "The memory aid has not been adjusted for this list of people yet."
        self.note.configure(text=note)
        if self.store.names() and not current:
            self.adjust.pack(anchor="w", pady=(px(6), 0), after=self.note)
        if self.details.get():
            s, cal = self.store.settings, self.store.settings.get("calibration")
            text = f"threshold {s['threshold']} ({'calibrated' if current else 'not calibrated'}), rule {s['rule']}"
            if current and cal:
                text += (f"\ntarget FPIR {cal['target_fpir']:.1%}, measured {cal['measured_fpir']:.2%} on "
                         f"{cal['strangers_used_to_test']} held out strangers "
                         f"(95% CI {cal['measured_fpir_ci95'][0]:.2%} to {cal['measured_fpir_ci95'][1]:.2%})")
            self.tech.configure(text=text)
            self.tech.pack(anchor="w", pady=(px(4), 0), after=self.note)
        self._family_buttons()

    def show_family(self):
        if self.busy:
            return
        self.screen = "family"
        self.main.pack_forget()
        self.family.pack(fill="both", expand=True)
        self.refresh_family()

    def show_main(self):
        if self.busy:
            return
        self.screen = "main"
        self.family.pack_forget()
        self.compare.pack_forget()
        self.main.pack(fill="both", expand=True)
        self._idle()


    # ----------Compare/Testing Mode ---------
    def _build_compare(self):
        c =self.compare
        edge = px(20)
        c.columnconfigure(0, weight=1)
        c.rowconfigure(2, weight=1)

        top = tk.Frame(c, bg=BG)
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=edge, pady=(px(18), px(6)))
        self.back_compare = Button(top, text="‹  Back", command=self.show_main, kind="secondary", size=11, padx=16,
                           pady=7, radius=18)
        self.back_compare.pack(side="left")
        titles = tk.Frame(top, bg=BG)
        titles.pack(side="left", padx=px(18))
        tk.Label(titles, text="Compare/Test", font=head(18), bg=BG, fg=INK).pack(anchor="w")

        tip_box = tk.Frame(c, bg=ACCENT_SOFT)
        tip_box.grid(row=1, column=0, columnspan=2, sticky="ew", padx=edge, pady=(px(8), px(6)))
        tk.Frame(tip_box, bg=ACCENT, width=px(4)).pack(side="left", fill="y")
        tip = tk.Label(tip_box, text="Tip: This is the Testing Zone, Images put here will not be saved into the local database.",
                       font=(FONT, 11), bg=ACCENT_SOFT, fg="#3730A3", justify="left", wraplength=900, anchor="w")
        tip.pack(side="left", padx=px(14), pady=px(10))
        c.bind("<Configure>", lambda e: e.widget is c and [w.configure(wraplength=max(400, e.width - px(120)))
                                                           for w in (tip,)])

        top_c = tk.Frame(c, bg=BG)
        top_c.grid(row=2, column=1, sticky="n", padx=(px(14), edge), pady=px(10))

        def side_button(text, command, kind):
            b = Button(top_c, text=text, command=command, kind=kind, size=8, width=190, pady=11, radius=12,
                       bold=kind == "primary")
            b.pack(pady=(0, px(10)))
            return b
        self.add_button_c = side_button("Choose first photo", lambda: self.choose_compare_photo(1), "primary")
        self.more_button_C = side_button("Choose second photo", lambda: self.choose_compare_photo(2), "secondary")
        self.compare_btn = side_button("Compare", self.compare_photos, "primary")

        images = tk.Frame(c, bg=BG)                                      # a holder for the two cards
        images.grid(row=2, column=0, sticky="nsew", padx=(edge, px(4)), pady=px(10))
        images.columnconfigure(0, weight=1, uniform="img", minsize=px(260))
        images.columnconfigure(1, weight=1, uniform="img", minsize=px(260))
        images.rowconfigure(0, weight=1, minsize=px(260))# and stretch in height

        self.card_image_1 = Card(images)
        self.card_image_1.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))

        self.card_image_2 = Card(images)
        self.card_image_2.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))

        self.compare_frames = {1: None, 2: None}    # the photos as OpenCV images, for comparing later
        self.compare_pics = {1: None, 2: None}      # the on-screen versions (see "the catch" below)

        self.name_label_1 = tk.Label(self.card_image_1.body, text="", font=(FONT, 10), bg=PANEL, fg=SOFT)
        self.name_label_1.pack(side="bottom", pady=(0, px(6)))
        self.name_label_2 = tk.Label(self.card_image_2.body, text="", font=(FONT, 10), bg=PANEL, fg=SOFT)
        self.name_label_2.pack(side="bottom", pady=(0, px(6)))


        self.photo_label_1 = tk.Label(self.card_image_1.body, text="No photo yet", font=(FONT, 12), bg=PANEL, fg=SOFT)
        self.photo_label_1.pack(expand=True, fill="both")
        self.photo_label_2 = tk.Label(self.card_image_2.body, text="No photo yet", font=(FONT, 12), bg=PANEL, fg=SOFT)
        self.photo_label_2.pack(expand=True, fill="both")

        results = tk.Frame(c, bg=BG)
        results.grid(row=3, column=0, columnspan=2, sticky="ew", padx=edge, pady=(0, px(16)))
        self.compare_result = tk.Label(results, text="Choose two photos, then press Compare.",
                                    font=(FONT, 13), bg=BG, fg=SOFT, justify="left", anchor="w")
        self.compare_result.pack(anchor="w")

    def compare_photos(self):
        if self.compare_frames[1] is None or self.compare_frames[2] is None:
            self.compare_result.configure(text="Please choose both photos first.", fg=RED)
            return
        if self.busy:
            return
        self.busy = True
        self.compare_btn.configure(state="disabled")
        self.compare_result.configure(text="Comparing...", fg=INK)
        frames = (self.compare_frames[1], self.compare_frames[2])
        threshold = self.store.settings["threshold"]

        def work():                                        # runs in the background
            from . import pipeline
            codes, problem = [], None
            with self.engine:                              # one model job at a time
                pipeline.load()
                for n, img in enumerate(frames, 1):
                    faces = pipeline.detect(img)
                    if len(faces) != 1:                    # same rule as live recognition: one person only
                        problem = (f"Photo {n}: no face found." if not faces else
                                f"Photo {n}: {len(faces)} faces found. Please use a photo of one person.")
                        break
                    code, _ = pipeline.embed(img, faces[0])
                    codes.append(code)

            def finished():                                # runs back on the window's own thread
                self.busy = False
                self.compare_btn.configure(state="normal")
                if problem:
                    self.compare_result.configure(text=problem, fg=RED)
                    return
                score = float(codes[0] @ codes[1])         # cosine similarity
                if score >= threshold:
                    verdict, colour = "Likely the same person", GREEN
                else:
                    verdict, colour = "Not similar enough to say it is the same person", AMBER
                self.compare_result.configure(text=f"Similarity {score:.3f}  (threshold {threshold})\n{verdict}",
                                            fg=colour)
            self.inbox.put(finished)

        threading.Thread(target=work, daemon=True).start()


    def choose_compare_photo(self, slot):
        path = filedialog.askopenfilename(parent=self.root, title=f"Choose photo {slot}", filetypes=PHOTO_TYPES)
        if not path:
            return                                              # the user pressed Cancel
        label = self.photo_label_1 if slot == 1 else self.photo_label_2
        card = self.card_image_1 if slot == 1 else self.card_image_2
        name_label = self.name_label_1 if slot == 1 else self.name_label_2 

        name_label.configure(text=os.path.basename(path))     

        img = cv2.imread(path)                                  # same loader as enrolment.py line 63
        if img is None:
            label.configure(image="", text="This file could not be opened as a picture.")
            return
        self.compare_frames[slot] = img                         # keep the original for recognition later

        w = max(label.winfo_width(), px(200))               # how much room the card has
        h = max(label.winfo_height(), px(200))
        pic = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))   # OpenCV is BGR, Pillow expects RGB
        pic.thumbnail((w, h))                                   # shrink to fit, keeping its shape
        self.compare_pics[slot] = ImageTk.PhotoImage(pic)       # convert to something Tkinter can show
        label.configure(image=self.compare_pics[slot], text="")


    def show_test(self):
        if self.busy:
            return
        self.screen = "Compare"
        self.main.pack_forget()
        self.compare.pack(fill="both", expand=True)
        

    # ---------- screen mode (optional, see screen.py) ----------

    def show_screen(self):
        """Hides this window and opens the small panel that names the people on the screen."""
        if self.busy or self.panel is not None:
            return
        from . import screen
        self.screen = "screen"
        self.camera.close()                    # the video call needs the webcam, so this window lets go of it
        self.root.withdraw()
        self.panel = screen.Panel(self)

    def leave_screen(self):
        if self.panel is not None:
            self.panel.close()
            self.panel = None
        self.root.deiconify()
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        self.camera = Camera(self.camera_index)
        self.screen = "main"
        self._idle()

    # ---------- the slow jobs behind the family screen ----------

    def _calibrate(self):
        """Call with self.engine held. Returns a sentence for the family screen."""
        from .calibrate import calibrate
        if not self.store.names():
            return None
        try:
            calibrate(self.store)
            return "Done. The memory aid has been adjusted for the new list of people."
        except (ValueError, FileNotFoundError):
            return ("The list was saved, but the memory aid could not be adjusted for it "
                    "(the file of practice strangers was not found).")

    def enrol_job(self, name, relationship, about, photos, on_status, on_done, force=False):
        from . import enrolment, pipeline
        self.busy = True
        self._family_buttons()

        def post(fn, *args):
            self.inbox.put(lambda: fn(*args))

        def work():
            results, note = [], None
            with self.engine:
                pipeline.load()
                for i, (source, age) in enumerate(photos):
                    post(on_status, i, "Looking at this photo...", SOFT)
                    try:
                        r = enrolment.enrol_photo(
                            self.store, name, source, age=age, force=force,
                            progress=lambda _m, i=i: post(on_status, i, "Repairing this photo. This takes about "
                                                                        "a minute, please wait...", AMBER))
                    except Exception as e:
                        label = source[0] if isinstance(source, tuple) else os.path.basename(source)
                        r = enrolment.Result(photo=label, decision="rejected",
                                             reason=str(e), problem="error")
                    results.append(r)
                    post(on_status, i, *plain(r))
                if any(r.enrolled for r in results):
                    if relationship is not None:
                        self.store.set_info(name, relationship, about)
                    note = self._calibrate()

            def finished():
                self.busy = False
                self.refresh_family(note)
                on_done(results, note)
            self.inbox.put(finished)
        threading.Thread(target=work, daemon=True).start()

    def _background(self, job, note_while):
        self.busy = True
        self._family_buttons()
        self.note.configure(text=note_while)

        def work():
            with self.engine:
                note = job()

            def finished():
                self.busy = False
                self.refresh_family(note)
            self.inbox.put(finished)
        threading.Thread(target=work, daemon=True).start()

    def adjust_now(self):
        self._background(self._calibrate, "Adjusting the memory aid for this list of people...")

    def remove_person(self):
        name = self._selected()
        if not name:
            return
        if not messagebox.askyesno("Remove", f"Remove {name} completely?\n\nTheir face codes and details will be "
                                             "deleted. This cannot be undone.", icon="warning", parent=self.root):
            return

        def job():
            self.store.remove(name)
            return self._calibrate() or f"{name} was removed. Nobody is added now."
        self._background(job, f"Removing {name}...")

    def add_person(self):
        EnrolDialog(self, None)

    def add_photos(self):
        if self._selected():
            EnrolDialog(self, self._selected())

    def change_details(self):
        if self._selected():
            DetailsDialog(self, self._selected())

    # ------------------------------------------------------------------ shared

    def _save_choices(self):
        self.store.settings["voice"] = bool(self.voice.get())
        self.store.settings["details"] = bool(self.details.get())
        self.store.settings["camera_many"] = bool(self.many.get())
        self.store.save_settings()

    def _show_details_tools(self):
        if self.details.get():
            self.try_photo.pack(side="right")
        else:
            self.try_photo.pack_forget()

    def _details_changed(self):
        self._save_choices()
        self._show_details_tools()
        self.refresh_family(self.note.cget("text"))

    def _load_models(self):
        from . import pipeline
        try:
            with self.engine:
                pipeline.warm_up()
            self.inbox.put(self._models_ready)
        except Exception as e:
            self.inbox.put(lambda: self._say("The memory aid could not start", str(e), colour=INK,
                                             badge=("!", AMBER_SOFT, AMBER)))

    def _models_ready(self):
        self.ready = True
        self._set_button()

    def _camera_panel(self, w, h):
        # the empty dark panel with round corners, and the mask that cuts the camera picture to the same shape
        if self._panel is None or self._panel["size"] != (w, h):
            k = 2
            mask = Image.new("L", (w * k, h * k), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, w * k - 1, h * k - 1], px(20) * k, fill=255)
            mask = mask.resize((w, h), Image.LANCZOS)
            page, dark = Image.new("RGB", (w, h), BG), Image.new("RGB", (w, h), DARK)
            self._panel = {"size": (w, h), "mask": mask, "page": page, "dark": dark,
                           "empty": ImageTk.PhotoImage(Image.composite(dark, page, mask))}
        return self._panel

    def _draw_preview(self):
        c = self.preview
        w, h = c.winfo_width(), c.winfo_height()
        if w < 40 or h < 40:
            return
        panel = self._camera_panel(w, h)
        if self.snapshot is not None and time.monotonic() > self.snapshot["until"]:
            self.snapshot = None                           # back to the live picture
        snap = self.snapshot
        frame = snap["frame"] if snap else self.still if self.still is not None else self.camera.latest()
        c.coords("msg", w // 2, h // 2 - px(20))
        c.itemconfigure("msg", width=w - px(80))
        if frame is None:
            self.picture = panel["empty"]
            c.itemconfigure("pic", image=self.picture)
            c.itemconfigure("chip", image="")
            c.itemconfigure("chiptext", text="")
            if self.camera.state == "off":
                c.itemconfigure("msg", text="The camera could not be opened.\nCheck that it is plugged in "
                                            "and that no other program is using it.")
                if not c.find_withtag("retry"):
                    c.create_window(w // 2, h // 2 + px(60), window=self.retry, tags="retry")
                c.coords("retry", w // 2, h // 2 + px(60))
            else:
                c.itemconfigure("msg", text="Starting the camera...")
                c.delete("retry")
            return
        c.delete("retry")
        if snap is None and self.still is None:
            frame = cv2.flip(frame, 1)                     # a mirror feels natural. The recogniser gets the unmirrored frame
        fh, fw = frame.shape[:2]
        scale = min(w / fw, h / fh)                        # the whole picture is shown, nothing the recogniser sees is cut off
        nw, nh = max(1, int(fw * scale)), max(1, int(fh * scale))
        small = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        layer = panel["dark"].copy()
        layer.paste(Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB)), ((w - nw) // 2, (h - nh) // 2))
        if snap:
            self._draw_tags(layer, snap["faces"], (w - nw) // 2, (h - nh) // 2, scale)
        self.picture = ImageTk.PhotoImage(Image.composite(layer, panel["page"], panel["mask"]))
        c.itemconfigure("pic", image=self.picture)
        c.itemconfigure("msg", text="")
        label = snap["label"] if snap else "Photo file" if self.still is not None else "Live"
        self._chip = rounded(px(30) + tkfont.Font(family=FONT, size=10).measure(label), px(28), px(14),
                             (15, 23, 42, 170))
        c.itemconfigure("chip", image=self._chip)
        c.coords("chiptext", px(31), px(29))
        c.itemconfigure("chiptext", text=label)

    def _draw_tags(self, layer, faces, left, top, scale):
        # a box round each face and its name above it, in the colours of the list beside the picture
        if self._tag_font is None:
            try:
                self._tag_font = ImageFont.truetype("segoeuib.ttf", px(17))     # Segoe UI Bold, Windows' own font
            except OSError:
                self._tag_font = ImageFont.load_default(px(17))
        draw = ImageDraw.Draw(layer)
        colours = {"named": GREEN, "not sure": AMBER, "too small": SOFT}
        for f in faces:
            x1, y1, x2, y2 = (left + f["box"][0] * scale, top + f["box"][1] * scale,
                              left + f["box"][2] * scale, top + f["box"][3] * scale)
            colour = colours[f["kind"]]
            draw.rounded_rectangle([x1, y1, x2, y2], px(8), outline=colour, width=px(4))
            text = f["name"] if f["kind"] == "named" else "Not sure" if f["kind"] == "not sure" else "Too far"
            tx1, ty1, tx2, ty2 = draw.textbbox((0, 0), text, font=self._tag_font)
            tw, th, pad = tx2 - tx1, ty2 - ty1, px(7)
            ly = y1 - th - 2 * pad - px(4)
            if ly < top + px(52):                          # no room above (the corner label is there): go below
                ly = y2 + px(4)
            right = layer.width - left                     # the right edge of the picture inside the panel
            lx = min(max(left, (x1 + x2 - tw) / 2 - pad), right - tw - 2 * pad)
            draw.rounded_rectangle([lx, ly, lx + tw + 2 * pad, ly + th + 2 * pad], px(8), fill=colour)
            draw.text((lx + pad - tx1, ly + pad - ty1), text, font=self._tag_font, fill="#FFFFFF")

    def _tick(self):
        if self.closed:
            return
        while True:
            try:
                self.inbox.get_nowait()()
            except queue.Empty:
                break
        if self.screen == "main":
            self._draw_preview()
        self.root.after(40, self._tick)

    def close(self):
        self.closed = True
        self.camera.close()
        if self.panel is not None:
            self.panel.close()
        self.root.destroy()


# =============================================================================
# The small windows of the family screen
# =============================================================================

class Dialog(tk.Toplevel):
    """A window on top of the family screen. The family screen waits until it is closed."""

    def __init__(self, app, title, subtitle=""):
        super().__init__(app.root)
        self.app = app
        self.title(title)
        self.configure(bg=PANEL, padx=px(28), pady=px(22))
        self.transient(app.root)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda e: self.cancel())
        self.working = False
        tk.Label(self, text=title, font=head(17), bg=PANEL, fg=INK).pack(anchor="w")
        if subtitle:
            tk.Label(self, text=subtitle, font=(FONT, 11), bg=PANEL, fg=SOFT, justify="left").pack(anchor="w")

    def start(self):
        self.update_idletasks()
        x = self.app.root.winfo_rootx() + (self.app.root.winfo_width() - self.winfo_width()) // 2
        y = self.app.root.winfo_rooty() + max(20, (self.app.root.winfo_height() - self.winfo_height()) // 3)
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.grab_set()

    def cancel(self):
        if not self.working:                               # a repair in progress cannot be abandoned half way
            self.destroy()

    def field(self, label, hint, value="", parent=None, width=44):
        parent = parent or self
        tk.Label(parent, text=label, font=head(11), bg=PANEL, fg=INK).pack(anchor="w", pady=(px(14), 0))
        if hint:
            tk.Label(parent, text=hint, font=(FONT, 10), bg=PANEL, fg=SOFT, justify="left").pack(anchor="w")
        frame, var, entry = text_box(parent, value, width)
        frame.pack(anchor="w", pady=(px(5), 0))
        return var, entry

    def buttons(self, primary_text, primary_command):
        row = tk.Frame(self, bg=PANEL)
        row.pack(anchor="e", pady=(px(22), 0))
        self.cancel_button = Button(row, text="Cancel", command=self.cancel, kind="secondary", size=11)
        self.cancel_button.pack(side="left", padx=px(10))
        self.go = Button(row, text=primary_text, command=primary_command, kind="primary", size=11, bold=True,
                         padx=26)
        self.go.pack(side="left")
        self.bind("<Return>", lambda e: primary_command() if self.go.cget("state") == "normal" else None)


class DetailsDialog(Dialog):
    def __init__(self, app, name):
        super().__init__(app, f"Details for {name}", "These are shown and said after the name.")
        self.name = name
        d = app.store.info(name)
        self.relationship, first = self.field("Who they are to the user", "For example: your granddaughter.",
                                              d["relationship"])
        self.about, _ = self.field("Something to remember (optional)", "For example: She visits on Sundays.",
                                   d["about"])
        self.buttons("Save", self.save)
        first.focus_set()
        self.start()

    def save(self):
        self.app.store.set_info(self.name, self.relationship.get(), self.about.get())
        self.app.refresh_family()
        self.destroy()


class EnrolDialog(Dialog):
    def __init__(self, app, name):
        super().__init__(app, "Add a person" if name is None else f"Add more photos of {name}",
                         "Photos are only read. They are never copied or saved.")
        self.fixed_name = name
        self.rows = []                                     # one dict per photo: label, source, age, status, ...
        self.taken = 0                                     # camera photos taken in this window, for their labels
        self.name = self.relationship = self.about = None
        body = tk.Frame(self, bg=PANEL)                     # details on the left, photos on the right
        body.pack(anchor="w")
        if name is None:
            left = tk.Frame(body, bg=PANEL)
            left.pack(side="left", anchor="n", padx=(0, px(34)))
            self.name, first = self.field("Name", "The name the memory aid will say.", parent=left, width=30)
            self.relationship, _ = self.field("Who they are to the user", "For example: your granddaughter.\n"
                                              "It is said after the name.", parent=left, width=30)
            self.about, _ = self.field("Something to remember (optional)", "For example: She visits on Sundays.",
                                       parent=left, width=30)
            first.focus_set()

        right = tk.Frame(body, bg=PANEL)
        right.pack(side="left", anchor="n")
        tk.Label(right, text="Photos", font=head(11), bg=PANEL, fg=INK).pack(anchor="w", pady=(px(14), 0))
        tk.Label(right, text="One person per photo. Old or damaged photos are fine, they are repaired if needed.\n"
                             "Two photos from different ages work best, for example an old photo and one taken now.",
                 font=(FONT, 10), bg=PANEL, fg=SOFT, justify="left").pack(anchor="w")
        pick = tk.Frame(right, bg=PANEL)
        pick.pack(anchor="w", pady=(px(8), px(6)))
        self.choose = Button(pick, text="Choose photos...", command=self.choose_photos, kind="secondary", size=11)
        self.choose.pack(side="left")
        self.camera_button = Button(pick, text="Take a photo with the camera", command=self.open_camera,
                                    kind="secondary", size=11)
        self.camera_button.pack(side="left", padx=(px(10), 0))
        self.list = tk.Frame(right, bg=PANEL, width=px(560))
        self.list.pack(anchor="w", fill="x")
        self.summary = tk.Label(self, font=(FONT, 11), bg=PANEL, fg=INK, justify="left", wraplength=px(860),
                                anchor="w")
        self.summary.pack(anchor="w", pady=(px(12), 0))
        self.buttons("Add", self.begin)
        self.start()

    def choose_photos(self):
        paths = filedialog.askopenfilenames(parent=self, title="Choose photos", filetypes=PHOTO_TYPES)
        if paths:
            self.set_photos(list(paths))

    def set_photos(self, paths):
        """Adds photo files to the list (a file already in the list is not added twice)."""
        have = {r["source"] for r in self.rows if isinstance(r["source"], str)}
        self._add_rows([(os.path.basename(p), p, None) for p in paths if p not in have])

    def open_camera(self):
        if len(self.rows) >= config.UI_MAX_PHOTOS:
            self.summary.configure(text=f"Up to {config.UI_MAX_PHOTOS} photos can be added at once. "
                                        "Add the rest afterwards.", fg=SOFT)
            return
        CameraDialog(self)

    def add_camera_photo(self, frame, face):
        """Called by the camera window. The picture stays in memory only, and goes when this window closes."""
        self.taken += 1
        label = f"Camera photo {self.taken}"
        self._add_rows([(label, (label.lower(), frame), face_thumbnail(frame, face, px(46)))])

    def _add_rows(self, items):
        # items are (label shown, source, small picture or None). A source is a path or (label, picture).
        note = ""
        room = config.UI_MAX_PHOTOS - len(self.rows)
        if len(items) > room:
            items = items[:max(0, room)]
            note = f"Up to {config.UI_MAX_PHOTOS} photos can be added at once. Add the rest afterwards."
        for label, source, thumb in items:
            card = tk.Frame(self.list, bg=FIELD, highlightthickness=1, highlightbackground=LINE)
            card.pack(anchor="w", fill="x", pady=px(3))
            line = tk.Frame(card, bg=FIELD)
            line.pack(anchor="w", fill="x", padx=px(12), pady=(px(8), 0))
            if thumb is not None:
                tk.Label(line, image=thumb, bg=FIELD, bd=0).pack(side="left", padx=(0, px(10)))
            shown = label if len(label) <= 34 else label[:31] + "..."
            words = tk.Frame(line, bg=FIELD)
            words.pack(side="left")
            tk.Label(words, text=shown, font=head(11), bg=FIELD, fg=INK, anchor="w").pack(anchor="w")
            if thumb is not None:
                tk.Label(words, text="Taken just now. Only its code will be kept.", font=(FONT, 9), bg=FIELD,
                         fg=SOFT, anchor="w").pack(anchor="w")
            row = {"label": label, "source": source, "thumb": thumb, "card": card}
            row["remove"] = Button(line, text="Remove", command=lambda r=row: self._remove_row(r), kind="ghost",
                                   size=9, padx=8, pady=3)
            row["remove"].pack(side="right", padx=(px(8), 0))
            row["age"] = tk.StringVar()
            row["entry"] = tk.Entry(line, textvariable=row["age"], font=(FONT, 11), width=4, bd=0, relief="flat",
                                    bg=PANEL, fg=INK, justify="center", highlightthickness=1,
                                    highlightbackground=LINE_DARK, highlightcolor=ACCENT, disabledbackground=FIELD,
                                    disabledforeground=SOFT)
            row["entry"].pack(side="right", ipady=px(3))
            tk.Label(line, text="age in photo (optional)", font=(FONT, 10), bg=FIELD, fg=SOFT).pack(side="right",
                                                                                                    padx=px(8))
            row["status"] = tk.Label(card, text="Ready to add", font=(FONT, 10), bg=FIELD, fg=FAINT, justify="left",
                                     wraplength=px(520), anchor="w")
            row["status"].pack(anchor="w", padx=px(12), pady=(px(2), px(8)))
            self.rows.append(row)
        self.summary.configure(text=note, fg=SOFT)
        self.start()

    def _remove_row(self, row):
        if self.working or row not in self.rows:
            return
        row["card"].destroy()
        self.rows.remove(row)                              # a camera picture in this row is dropped with it
        self.start()

    def _lock(self, locked):
        state = "disabled" if locked else "normal"
        for b in (self.go, self.cancel_button, self.choose, self.camera_button):
            b.configure(state=state)
        for r in self.rows:
            r["entry"].configure(state=state)
            r["remove"].configure(state=state)

    def begin(self, force_rows=None):
        app = self.app
        name = self.fixed_name or self.name.get().strip()
        if not name:
            self.summary.configure(text="Please type the person's name.", fg=RED)
            return
        if not self.rows:
            self.summary.configure(text="Please choose a photo or take one with the camera.", fg=RED)
            return
        existing = app.store.find_name(name)
        if self.fixed_name is None and existing and force_rows is None:
            if not messagebox.askyesno("Already added", f"{existing} is already added.\n\nAdd these photos to "
                                                        f"{existing}?", parent=self):
                return
        rows = self.rows if force_rows is None else force_rows
        photos = []
        for r in rows:
            text = r["age"].get().strip()
            if text and not (text.isdigit() and int(text) <= 120):
                self.summary.configure(text="An age must be a whole number, or left empty.", fg=RED)
                return
            photos.append((r["source"], int(text) if text else None))

        self.working = True
        self.done_name = name
        self._lock(True)
        self.summary.configure(text="Working. Please keep this window open.", fg=INK)

        def on_status(i, text, colour):
            rows[i]["status"].configure(text=text, fg=colour)

        def on_done(results, note):
            self.finished(rows, results)
        typed = self.fixed_name is None and not (existing and force_rows is not None)
        app.enrol_job(name, self.relationship.get() if typed else None, self.about.get() if typed else None,
                      photos, on_status, on_done, force=force_rows is not None)

    def finished(self, rows, results):
        self.working = False
        # A photo that looks like someone else is the one refusal a relative can overrule (twins, close family).
        clashes = [(row, r) for row, r in zip(rows, results) if r.problem == "matches_other"]
        again = [row for row, r in clashes if messagebox.askyesno(
            "Please check", f"{r.photo} looks like {r.other_person}, who is already added.\n\n"
                            f"Is it really a different person, {self.done_name}?\n\n"
                            "Choose No if you are not sure.", default="no", parent=self)]
        if again:
            self.begin(force_rows=again)
            return
        total = sum(r["person"] == self.app.store.find_name(self.done_name) for r in self.app.store.refs)
        added = sum(r.enrolled for r in results)
        if total == 0:
            text, colour = "No photo could be used, so nobody was added. Please try other photos.", RED
            self._lock(False)
        else:
            text = f"{added} photo{'' if added == 1 else 's'} added. {self.done_name} now has {total}."
            if total == 1:
                text += " A second photo from a different age would help."
            colour = GREEN if added else RED
        self.summary.configure(text=text, fg=colour)
        self.cancel_button.configure(state="normal", text="Close")
        self.start()


def face_thumbnail(frame, face, height):
    """A small mirrored picture of the face, shown in the list so the relative can see which photo it is."""
    x1, y1, x2, y2 = face.bbox
    m = (x2 - x1) * 0.35
    h, w = frame.shape[:2]
    crop = frame[max(0, int(y1 - m)):min(h, int(y2 + m)), max(0, int(x1 - m)):min(w, int(x2 + m))]
    crop = cv2.flip(crop, 1)
    scale = height / max(1, crop.shape[0])
    crop = cv2.resize(crop, (max(1, int(crop.shape[1] * scale)), height), interpolation=cv2.INTER_AREA)
    return ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)))

class CameraDialog(tk.Toplevel):

    def __init__(self, owner):
        super().__init__(owner)
        self.owner, self.app = owner, owner.app
        self.frame = self.face = None                      # the photo taken, while it waits for "Use this photo"
        self.state = "live"                                # "live", "checking" or "taken"
        self.picture = None
        self.title("Take a photo")
        self.configure(bg=PANEL, padx=px(24), pady=px(20))
        self.transient(owner)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self.bind("<space>", lambda e: self.take() if self.state == "live" else None)
        self.bind("<Return>", lambda e: self.use() if self.state == "taken" else None)

        tk.Label(self, text="Take a photo", font=head(17), bg=PANEL, fg=INK).pack(anchor="w")
        tk.Label(self, text="Only the person being added should be in front of the camera. Look straight at it.",
                 font=(FONT, 11), bg=PANEL, fg=SOFT).pack(anchor="w")
        self.w, self.h = px(560), px(420)
        box = tk.Frame(self, bg=DARK, width=self.w, height=self.h)    # a fixed size, so the window never jumps
        box.pack(pady=(px(14), px(10)))
        box.pack_propagate(False)
        self.view = tk.Label(box, bg=DARK, fg="#CBD5E1", font=(FONT, 13), wraplength=self.w - px(60))
        self.view.pack(fill="both", expand=True)
        self.message = tk.Label(self, text="Press Take photo, or the space bar.", font=(FONT, 11), bg=PANEL,
                                fg=SOFT, justify="left", wraplength=self.w, anchor="w")
        self.message.pack(anchor="w")
        row = tk.Frame(self, bg=PANEL)
        row.pack(anchor="e", pady=(px(14), 0))
        self.left = Button(row, text="Cancel", command=self.close, kind="secondary", size=11)
        self.left.pack(side="left", padx=px(10))
        self.right = Button(row, text="Take photo", command=self.take, kind="primary", size=11, bold=True, padx=26)
        self.right.pack(side="left")

        self.update_idletasks()
        x = owner.winfo_rootx() + (owner.winfo_width() - self.winfo_width()) // 2
        y = owner.winfo_rooty() + max(10, (owner.winfo_height() - self.winfo_height()) // 3)
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.grab_set()
        self.focus_set()
        self._tick()

    def _say(self, text, colour=SOFT):
        self.message.configure(text=text, fg=colour)

    def _show(self, frame, face=None):
        shown = cv2.flip(frame, 1)                         # a mirror feels natural. The photo itself is not mirrored
        if face is not None:
            fw = shown.shape[1]
            x1, y1, x2, y2 = face.bbox
            cv2.rectangle(shown, (int(fw - x2), int(y1)), (int(fw - x1), int(y2)), (94, 197, 34), 3)
        fh, fw = shown.shape[:2]
        scale = min(self.w / fw, self.h / fh)
        shown = cv2.resize(shown, (max(1, int(fw * scale)), max(1, int(fh * scale))), interpolation=cv2.INTER_AREA)
        self.picture = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(shown, cv2.COLOR_BGR2RGB)))
        self.view.configure(image=self.picture, text="")

    def _tick(self):
        if not self.winfo_exists():
            return
        if self.state == "live":
            frame = self.app.camera.latest()
            if frame is not None:
                self._show(frame)
                self.right.configure(state="normal")
            else:
                self.picture = None
                off = self.app.camera.state == "off"
                self.view.configure(image="", text="The camera could not be opened. Check that it is plugged in and "
                                                   "that no other program is using it." if off
                                                   else "Starting the camera...")
                self.right.configure(state="disabled")
        self.after(40, self._tick)

    def take(self):
        if self.state != "live":
            return
        frame = self.app.camera.latest()
        if frame is None:
            return
        self.state = "checking"
        self._show(frame)
        self._say("Checking the photo...", INK)
        self.right.configure(state="disabled")
        app = self.app

        def work():
            from . import pipeline
            try:
                with app.engine:
                    faces = pipeline.detect(frame)
            except Exception as e:
                faces = e
            app.inbox.put(lambda: self._checked(frame, faces))
        threading.Thread(target=work, daemon=True).start()

    def _checked(self, frame, faces):
        if not self.winfo_exists():
            return
        problem = None
        if isinstance(faces, Exception):
            problem = "Something went wrong while checking the photo. Please try again."
        elif not faces:
            problem = "No face was found. Look straight at the camera and try again."
        elif len(faces) > 1:
            problem = (f"{len(faces)} faces are in view. Only the person being added should be in front of the "
                       "camera.")
        elif faces[0].size < config.CAMERA_MIN_FACE:
            problem = "The face is too small. Please come closer to the camera and try again."
        if problem:
            self.state = "live"
            self._say(problem, AMBER)
            self.right.configure(state="normal")
            return
        self.state, self.frame, self.face = "taken", frame, faces[0]
        self._show(frame, faces[0])
        self._say("This photo can be used. Use it, or take it again.", GREEN)
        self.left.configure(text="Take again", command=self.again)
        self.right.configure(text="Use this photo", command=self.use, state="normal")

    def again(self):
        self.state, self.frame, self.face = "live", None, None
        self._say("Press Take photo, or the space bar.")
        self.left.configure(text="Cancel", command=self.close)
        self.right.configure(text="Take photo", command=self.take)

    def use(self):
        if self.state == "taken":
            self.owner.add_camera_photo(self.frame, self.face)
            self.close()

    def close(self):
        self.frame = self.face = self.picture = None
        self.destroy()
        if self.owner.winfo_exists():
            self.owner.grab_set()                          # the add-person window takes the focus back
            self.owner.focus_set()


def run(store, camera=None, screen=False):
    if sys.stdout is None:                                 # started by pythonw (no terminal): give print somewhere to go
        sys.stdout = sys.stderr = open(os.devnull, "w")
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)     # sharp text on high resolution laptop screens
    except Exception:
        pass
    app = App(store, camera)
    if screen:                                             # start straight in screen mode ("memoryaid ui --screen")
        app.root.after(100, app.show_screen)
    app.root.mainloop()
