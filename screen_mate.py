"""Muse Screen Mate — a little animated Muse who lives at the bottom of
your desktop while the connector runs. She bobs, blinks, waves, and shows
a speech bubble with the connection status.

- Drag her anywhere with the mouse.
- Double-click to hide/show.
- Right-click for menu (Hide / Wave / Close mate).
Pure tkinter canvas drawing, no image files needed.
"""
import math
import tkinter as tk


class ScreenMate:
    W, H = 180, 210

    def __init__(self, root, status_fn=None):
        self.root = root
        self.status_fn = status_fn or (lambda: "")
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        import sys
        bg = "#f5f0ff"
        if sys.platform == "win32":  # transparentcolor is Windows-only
            try:
                self.win.attributes("-transparentcolor", "#ff00ff")
                bg = "#ff00ff"
            except tk.TclError:
                pass
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.win.geometry(f"{self.W}x{self.H}+{sw - self.W - 30}+{sh - self.H - 60}")
        self.canvas = tk.Canvas(self.win, width=self.W, height=self.H,
                                bg=bg, highlightthickness=0)
        self.canvas.pack()
        self.t = 0
        self.waving = 60  # wave on appear
        self.bubble_text = "Hi! I'm Muse 💜"
        self.bubble_until = 90
        self._drag = None
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<Double-Button-1>", lambda e: self.toggle())
        self.canvas.bind("<Button-3>", self._menu)
        self.visible = True
        self._tick()

    # ---------- interaction ----------
    def _press(self, e):
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _move(self, e):
        if self._drag:
            self.win.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _menu(self, e):
        m = tk.Menu(self.win, tearoff=0)
        m.add_command(label="Wave 👋", command=self.wave)
        m.add_command(label="Hide mate", command=self.toggle)
        m.add_command(label="Close mate", command=self.close)
        m.tk_popup(e.x_root, e.y_root)

    def wave(self):
        self.waving = 70
        self.say("Hello hello! 👋")

    def say(self, text, frames=110):
        self.bubble_text = text
        self.bubble_until = self.t + frames

    def toggle(self):
        self.visible = not self.visible
        if self.visible:
            self.win.deiconify(); self.wave()
        else:
            self.win.withdraw()

    def close(self):
        self.visible = False
        self.win.destroy()

    # ---------- animation ----------
    def _tick(self):
        if not self.win.winfo_exists():
            return
        self.t += 1
        if self.waving > 0:
            self.waving -= 1
        # status bubble refresh
        if self.t % 50 == 0:
            self.win.lift()
        if self.t % 50 == 0 and self.t > self.bubble_until:
            s = self.status_fn()
            if s:
                self.say(s, 45)
        self._draw()
        self.win.after(40, self._tick)  # ~25 fps

    def _draw(self):
        c = self.canvas
        c.delete("all")
        bob = math.sin(self.t / 9.0) * 4
        cx, cy = 90, 128 + bob          # body centre
        # shadow
        c.create_oval(cx - 38, 192, cx + 38, 204, fill="#cbb8e8", outline="")
        # legs / shoes
        step = math.sin(self.t / 6.0) * 3
        c.create_oval(cx - 26, 178 + step, cx - 4, 192 + step, fill="#7b2d8b", outline="")
        c.create_oval(cx + 4, 178 - step, cx + 26, 192 - step, fill="#7b2d8b", outline="")
        # dress (maroon + gold, like Priya)
        c.create_polygon(cx - 16, cy - 18, cx + 16, cy - 18,
                         cx + 40, 182, cx - 40, 182,
                         fill="#8e1f3c", outline="#5c1226", width=2, smooth=True)
        c.create_polygon(cx - 40, 182, cx + 40, 182, cx + 36, 168, cx - 36, 168,
                         fill="#e8a91c", outline="")
        # left arm (resting, gentle sway)
        sway = math.sin(self.t / 11.0) * 5
        c.create_line(cx - 15, cy - 10, cx - 42, cy + 22 + sway,
                      fill="#f2b98a", width=11, capstyle="round")
        c.create_oval(cx - 49, cy + 16 + sway, cx - 35, cy + 30 + sway,
                      fill="#f2b98a", outline="")
        # right arm (waves when waving, else rests)
        if self.waving > 0:
            ang = -2.2 + math.sin(self.t / 2.6) * 0.55
            hx, hy = cx + 15 + math.cos(ang) * 42, cy - 12 + math.sin(ang) * 42
        else:
            hx, hy = cx + 42, cy + 22 - sway
        c.create_line(cx + 15, cy - 10, hx, hy, fill="#f2b98a", width=11, capstyle="round")
        c.create_oval(hx - 8, hy - 8, hx + 8, hy + 8, fill="#f2b98a", outline="")
        # hair back + braid
        c.create_oval(cx - 34, cy - 78, cx + 34, cy - 6, fill="#2b1a12", outline="")
        for i in range(5):
            bx = cx + 30 + math.sin(self.t / 8.0 + i) * 2
            by = cy - 34 + i * 13
            c.create_oval(bx - 8, by - 8, bx + 8, by + 8, fill="#2b1a12", outline="")
        c.create_oval(cx + 24, cy + 26, cx + 40, cy + 40, fill="#e8a91c", outline="")  # braid tie
        # face
        c.create_oval(cx - 27, cy - 72, cx + 27, cy - 14, fill="#f7c9a0", outline="")
        # hair fringe
        c.create_arc(cx - 28, cy - 78, cx + 28, cy - 30, start=0, extent=180,
                     fill="#2b1a12", outline="")
        # bindi + cheeks
        c.create_oval(cx - 3, cy - 52, cx + 3, cy - 46, fill="#c21807", outline="")
        c.create_oval(cx - 24, cy - 38, cx - 12, cy - 28, fill="#f49ac1", outline="")
        c.create_oval(cx + 12, cy - 38, cx + 24, cy - 28, fill="#f49ac1", outline="")
        # eyes (blink every ~3s)
        blink = (self.t % 75) < 4
        for ex in (cx - 12, cx + 12):
            if blink:
                c.create_line(ex - 6, cy - 42, ex + 6, cy - 42, fill="#2b1a12", width=3)
            else:
                c.create_oval(ex - 6, cy - 49, ex + 6, cy - 35, fill="white", outline="")
                c.create_oval(ex - 3, cy - 46, ex + 3, cy - 38, fill="#2b1a12", outline="")
                c.create_oval(ex - 1, cy - 45, ex + 2, cy - 42, fill="white", outline="")
        # brows, nose, smile
        c.create_arc(cx - 18, cy - 56, cx - 5, cy - 46, start=20, extent=120,
                     style="arc", outline="#2b1a12", width=2)
        c.create_arc(cx + 5, cy - 56, cx + 18, cy - 46, start=40, extent=120,
                     style="arc", outline="#2b1a12", width=2)
        smile = 4 + (2 if self.waving > 0 else 0)
        c.create_arc(cx - 10, cy - 38, cx + 10, cy - 38 + smile * 2,
                     start=200, extent=140, style="arc", outline="#b03060", width=3)
        # gold earrings + necklace
        c.create_oval(cx - 31, cy - 36, cx - 24, cy - 27, fill="#e8a91c", outline="")
        c.create_oval(cx + 24, cy - 36, cx + 31, cy - 27, fill="#e8a91c", outline="")
        c.create_arc(cx - 13, cy - 24, cx + 13, cy - 2, start=200, extent=140,
                     style="arc", outline="#e8a91c", width=3)
        # speech bubble
        if self.t < self.bubble_until and self.bubble_text:
            txt = self.bubble_text
            w = max(70, min(168, len(txt) * 6 + 18))
            x0, y0 = 90 - w // 2, 2
            c.create_polygon(84, 44, 96, 44, 90, 56, fill="white", outline="")
            c.create_rectangle(x0, y0, x0 + w, y0 + 42, fill="white",
                               outline="#b388d9", width=2)
            c.create_text(90, y0 + 21, text=txt, width=w - 10,
                          font=("Segoe UI", 9, "bold"), fill="#4a148c",
                          justify="center")
