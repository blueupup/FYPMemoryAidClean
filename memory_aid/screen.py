import ctypes
import threading
import tkinter as tk

import cv2
import numpy as np

from . import config, live
from . import ui
from .ui import (ACCENT, ACCENT_SOFT, AMBER, AMBER_SOFT, FAINT, GREEN, GREEN_SOFT, INK, LINE, MONO, PANEL, SOFT,
                 Avatar, Button, Toggle, head, initials, px, rounded)

KEY = "#010203"                 # the colour the overlay treats as see-through
TAG, TAG_TEXT = "#111827", "#FFFFFF"


def grab_screen():
    """The main screen as a picture (BGR, like every other image in this build). Nothing is written to disk."""
    from PIL import ImageGrab
    return cv2.cvtColor(np.asarray(ImageGrab.grab()), cv2.COLOR_RGB2BGR)


def where(box, width, height):
    # "top left", "middle", "bottom right": where a face is on the screen, for the list in the panel
    x, y = (box[0] + box[2]) / 2 / width, (box[1] + box[3]) / 2 / height
    row = "top" if y < 1 / 3 else "bottom" if y > 2 / 3 else ""
    col = "left" if x < 1 / 3 else "right" if x > 2 / 3 else ""
    return " ".join(w for w in (row, col) if w) or "middle"


def _window_handle(window):
    window.update_idletasks()
    return ctypes.windll.user32.GetParent(window.winfo_id())


def hide_from_capture(window):
    if not config.SCREEN_HIDE_FROM_CAPTURE:
        return False
    try:
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(_window_handle(window), 0x11))
    except Exception:
        return False


class Overlay(tk.Toplevel):

    def __init__(self, root):
        super().__init__(root)
        self.overrideredirect(True)                        # no title bar or border
        self.w, self.h = root.winfo_screenwidth(), root.winfo_screenheight()
        self.geometry(f"{self.w}x{self.h}+0+0")
        self.configure(bg=KEY)
        self.attributes("-topmost", True)
        self.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(self, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self._shapes = []
        try:
            # layered + transparent to the mouse + not in the taskbar: clicks go to the call underneath
            user32, handle = ctypes.windll.user32, _window_handle(self)
            user32.SetWindowLongW(handle, -20, user32.GetWindowLongW(handle, -20) | 0x80000 | 0x20 | 0x80)
        except Exception:
            pass
        self.hidden = hide_from_capture(self)
        self.withdraw()

    def show(self, faces, width, height):
        """faces come from live.recognise_all. width and height are the size of the picture they were found in."""
        self.canvas.delete("all")
        self._shapes = []
        sx, sy = self.w / width, self.h / height
        font, small = head(13), (ui.FONT, 10)
        drawn = 0
        for f in faces:
            if f["kind"] != "named":
                continue
            x1, y1, x2, y2 = f["box"][0] * sx, f["box"][1] * sy, f["box"][2] * sx, f["box"][3] * sy
            self.canvas.create_rectangle(x1, y1, x2, y2, outline="#22C55E", width=px(2))
            name = self.canvas.create_text(0, 0, text=f["name"], font=font, fill=TAG_TEXT, anchor="n")
            lines = [name]
            if f["relationship"]:
                lines.append(self.canvas.create_text(0, 0, text=f["relationship"], font=small, fill="#D1D5DB",
                                                     anchor="n"))
            boxes = [self.canvas.bbox(i) for i in lines]
            tw = max(b[2] - b[0] for b in boxes) + px(28)
            th = sum(b[3] - b[1] for b in boxes) + px(14)
            cx = min(max((x1 + x2) / 2, tw / 2 + 4), self.w - tw / 2 - 4)
            top = y2 + px(8) if y2 + px(8) + th < self.h else y1 - px(8) - th     # under the face, or above at the bottom edge
            shape = rounded(int(tw), int(th), px(12), TAG)
            self._shapes.append(shape)
            self.canvas.tag_lower(self.canvas.create_image(cx - tw / 2, top, anchor="nw", image=shape), name)
            y = top + px(6)
            for i, b in zip(lines, boxes):
                self.canvas.coords(i, cx, y)
                y += b[3] - b[1]
            drawn += 1
        if drawn:
            self.deiconify()
            self.attributes("-topmost", True)
        else:
            self.withdraw()

    def clear(self):
        self.canvas.delete("all")
        self._shapes = []
        self.withdraw()


class Panel(tk.Toplevel):
    """The small window that stays on top of the call."""

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.busy = False
        self.round = 0                                     # counts checks, so an old "clear the tags" timer does nothing
        self.overlay = None
        self.last = None
        self.title("Memory aid")
        self.configure(bg=PANEL, padx=px(18), pady=px(16))
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", app.leave_screen)
        self.keep = tk.BooleanVar(value=app.store.settings.get("screen_keep", False))
        self.tags = tk.BooleanVar(value=app.store.settings.get("screen_tags", True))
        wide = px(320)

        tk.Label(self, text="On screen", font=head(16), bg=PANEL, fg=INK).pack(anchor="w")
        tk.Label(self, text="Names the people it knows in a video call, or anywhere on this screen.",
                 font=(ui.FONT, 10), bg=PANEL, fg=SOFT, justify="left", wraplength=wide).pack(anchor="w")

        self.button = Button(self, text="Getting ready...", command=self.check, kind="primary", size=14, bold=True,
                             width=320, pady=13, radius=14)
        self.button.pack(pady=(px(14), px(10)))
        Toggle(self, f"Keep checking every {config.SCREEN_EVERY_SECONDS} seconds", self.keep, self._switched,
               size=10).pack(anchor="w", pady=px(3))
        Toggle(self, "Show the names on the faces", self.tags, self._switched, size=10).pack(anchor="w", pady=px(3))

        tk.Frame(self, bg=LINE, height=1).pack(fill="x", pady=(px(12), px(4)))
        self.list = tk.Frame(self, bg=PANEL, width=wide)
        self.list.pack(fill="x")
        self.tech = tk.Label(self, font=(MONO, 9), bg=PANEL, fg=FAINT, justify="left", anchor="w", wraplength=wide)
        self.tech.pack(anchor="w")
        tk.Frame(self, bg=LINE, height=1).pack(fill="x", pady=(px(8), px(8)))

        tk.Label(self, text="Nothing from the screen is saved. Please tell the people in the call that this is "
                            "running.", font=(ui.FONT, 9), bg=PANEL, fg=SOFT, justify="left",
                 wraplength=wide).pack(anchor="w")
        Button(self, text="Back to the camera", command=app.leave_screen, kind="secondary", size=10, width=320,
               pady=8).pack(pady=(px(12), 0))

        self._message("Press the button while the call is on the screen.")
        self.update_idletasks()
        self.geometry(f"+{self.winfo_screenwidth() - self.winfo_reqwidth() - px(40)}+{px(80)}")
        self.hidden = hide_from_capture(self)
        self._button()
        self._wait_until_ready()

    # ---------- small helpers ----------

    def _wait_until_ready(self):
        if not self.winfo_exists():
            return
        if self.app.ready:
            self._button()
            if self.keep.get():
                self.check()
        else:
            self.after(200, self._wait_until_ready)

    def _button(self):
        if not self.app.ready:
            text, on = "Getting ready...", False
        elif self.busy:
            text, on = "Looking...", False
        else:
            text, on = "Who is on screen?", bool(self.app.store.names())
        self.button.configure(text=text, state="normal" if on else "disabled")
        if self.app.ready and not self.app.store.names():
            self._message("Nobody has been added yet. Go back to the camera window and press Family.")

    def _switched(self):
        self.app.store.settings["screen_keep"] = bool(self.keep.get())
        self.app.store.settings["screen_tags"] = bool(self.tags.get())
        self.app.store.save_settings()
        if not self.tags.get() and self.overlay:
            self.overlay.clear()
        elif self.tags.get() and self.last:
            self._draw_tags(self.last)
        if self.keep.get():
            self.check()

    def _clear_list(self):
        for child in self.list.winfo_children():
            child.destroy()

    def _message(self, text):
        self._clear_list()
        tk.Label(self.list, text=text, font=(ui.FONT, 11), bg=PANEL, fg=SOFT, justify="left",
                 wraplength=px(320)).pack(anchor="w", pady=px(10))
        self.tech.configure(text="")

    def _row(self, letters, fill, fg, title, under):
        row = tk.Frame(self.list, bg=PANEL)
        row.pack(fill="x", pady=px(5))
        face = Avatar(row, 38, 12)
        face.show(letters, fill, fg)
        face.pack(side="left", padx=(0, px(12)))
        words = tk.Frame(row, bg=PANEL)
        words.pack(side="left", fill="x", expand=True)
        tk.Label(words, text=title, font=head(12), bg=PANEL, fg=INK, anchor="w", justify="left",
                 wraplength=px(260)).pack(anchor="w")
        if under:
            tk.Label(words, text=under, font=(ui.FONT, 10), bg=PANEL, fg=SOFT, anchor="w", justify="left",
                     wraplength=px(260)).pack(anchor="w")

    def _draw_tags(self, result):
        if self.overlay is None:
            self.overlay = Overlay(self.app.root)
        self.overlay.show(result["faces"], *result["size"])
        self.lift()

    # ---------- one check of the screen ----------

    def check(self):
        if self.busy or not self.app.ready or not self.app.store.names() or not self.winfo_exists():
            return
        self.busy = True
        self._button()
        if self.overlay and not self.overlay.hidden:
            self.overlay.clear()                           # tags that cannot be hidden from the capture are removed first
        app = self.app

        def work():
            try:
                img = grab_screen()
                with app.engine:
                    result = live.recognise_all(img, app.store)
                result["size"] = (img.shape[1], img.shape[0])
                del img                                    # the picture of the screen is not kept
            except Exception as e:
                result = {"error": str(e)}
            app.inbox.put(lambda: self._answered(result))
        # a short pause lets the screen redraw without the old tags before the picture is taken
        self.after(60, lambda: threading.Thread(target=work, daemon=True).start())

    def _answered(self, result):
        if not self.winfo_exists():
            return
        self.busy = False
        self._button()
        self.round += 1
        mine = self.round
        if "error" in result:
            self.last = None
            self._message("The screen could not be read. Please try again.")
            self.tech.configure(text=result["error"] if self.app.details.get() else "")
        else:
            self.last = result
            self._list(result)
            live.log_screen(self.app.store, result)        # counts and timing only, never names or the picture
            if self.tags.get():
                self._draw_tags(result)
        if self.keep.get():
            self.after(config.SCREEN_EVERY_SECONDS * 1000, lambda: self.check() if self.round == mine else None)
        else:
            self.after(config.SCREEN_TAG_SECONDS * 1000,
                       lambda: self.overlay.clear() if self.overlay and self.round == mine
                       and self.winfo_exists() else None)

    def _list(self, result):
        self._clear_list()
        faces, (w, h) = result["faces"], result["size"]
        named = [f for f in faces if f["kind"] == "named"]
        unsure = sum(f["kind"] == "not sure" for f in faces)
        small = sum(f["kind"] == "too small" for f in faces) + result["left_out"]
        for f in named:
            under = " · ".join(v for v in (f["relationship"], f["about"]) if v)
            if f["confidence"]:
                under = " · ".join(v for v in (ui.CONFIDENCE[f["confidence"]][0], under) if v)
            place = where(f["box"], w, h)
            self._row(initials(f["name"]), GREEN_SOFT, GREEN, f["name"],
                      f"{under}\n{place} of the screen" if under else f"{place} of the screen")
        if unsure:
            self._row("?", AMBER_SOFT, AMBER, f"{unsure} other face{'' if unsure == 1 else 's'} not recognised",
                      "It is fine to ask them their name.")
        if small:
            self._row("…", "#F3F4F6", SOFT, f"{small} face{'' if small == 1 else 's'} too small to tell",
                      "Make the call window bigger and try again.")
        if not faces:
            self._message("No faces on the screen.")
        if self.app.details.get():
            scores = ", ".join(f"{f['answer'].score:.2f}" for f in faces if f["answer"] is not None)
            self.tech.configure(text=f"{len(faces)} faces   {result['ms']:.0f} ms   threshold "
                                     f"{self.app.store.settings['threshold']}\nbest scores {scores}")
        else:
            self.tech.configure(text="")

    def close(self):
        self.round += 1
        if self.overlay is not None:
            self.overlay.destroy()
            self.overlay = None
        self.destroy()
