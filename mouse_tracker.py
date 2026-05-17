import tkinter as tk
from tkinter import scrolledtext
from PIL import ImageGrab
import ctypes
from ctypes import wintypes
from datetime import datetime
import threading
import keyboard

# Windows API — cursor position
user32 = ctypes.windll.user32
GetCursorPos = user32.GetCursorPos
GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]


def get_mouse_pos():
    pt = wintypes.POINT()
    GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def get_pixel_color(x, y):
    img = ImageGrab.grab(bbox=(x, y, x + 1, y + 1))
    return img.getpixel((0, 0))


class MouseTracker:
    SAVE_HOTKEY = "f2"  # global hotkey to save

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Mouse Tracker")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.88)

        self.root.geometry("360x400+50+50")

        self.frame = tk.Frame(self.root, bg="#1a1a2e", bd=1, relief="solid")
        self.frame.pack(fill="both", expand=True)

        # ── Title bar ──
        self.title_bar = tk.Frame(self.frame, bg="#16213e", height=24)
        self.title_bar.pack(fill="x")
        self.title_label = tk.Label(
            self.title_bar, text="Mouse Tracker  |  F2 = Save", bg="#16213e",
            fg="#e0e0e0", font=("Consolas", 9)
        )
        self.title_label.pack(side="left", padx=8, pady=2)
        self.close_btn = tk.Label(
            self.title_bar, text="✕", bg="#16213e", fg="#ff6b6b",
            font=("Consolas", 10, "bold"), cursor="hand2"
        )
        self.close_btn.pack(side="right", padx=8)
        self.close_btn.bind("<Button-1>", lambda e: self.shutdown())

        # ── Live info ──
        self.info_frame = tk.Frame(self.frame, bg="#1a1a2e")
        self.info_frame.pack(fill="x", padx=12, pady=(6, 2))

        tk.Label(self.info_frame, text="Position:", bg="#1a1a2e", fg="#888",
                 font=("Consolas", 9)).grid(row=0, column=0, sticky="w")
        self.pos_label = tk.Label(self.info_frame, text="(0, 0)", bg="#1a1a2e",
                                  fg="#00d2ff", font=("Consolas", 11, "bold"))
        self.pos_label.grid(row=0, column=1, sticky="w", padx=(8, 0))

        tk.Label(self.info_frame, text="RGB:", bg="#1a1a2e", fg="#888",
                 font=("Consolas", 9)).grid(row=1, column=0, sticky="w")
        self.rgb_label = tk.Label(self.info_frame, text="(0, 0, 0)", bg="#1a1a2e",
                                  fg="#00d2ff", font=("Consolas", 11, "bold"))
        self.rgb_label.grid(row=1, column=1, sticky="w", padx=(8, 0))

        tk.Label(self.info_frame, text="HEX:", bg="#1a1a2e", fg="#888",
                 font=("Consolas", 9)).grid(row=2, column=0, sticky="w")
        self.hex_label = tk.Label(self.info_frame, text="#000000", bg="#1a1a2e",
                                  fg="#00d2ff", font=("Consolas", 11, "bold"))
        self.hex_label.grid(row=2, column=1, sticky="w", padx=(8, 0))

        self.swatch = tk.Canvas(self.info_frame, width=28, height=28, bg="#000000",
                                highlightthickness=1, highlightbackground="#333")
        self.swatch.grid(row=0, column=2, rowspan=3, padx=(16, 0))

        # ── Separator ──
        sep = tk.Frame(self.frame, bg="#333", height=1)
        sep.pack(fill="x", padx=12, pady=(6, 2))

        # ── Log label ──
        log_header = tk.Frame(self.frame, bg="#1a1a2e")
        log_header.pack(fill="x", padx=12)
        tk.Label(log_header, text="Saved Positions:", bg="#1a1a2e", fg="#888",
                 font=("Consolas", 9)).pack(side="left")
        self.log_count = tk.Label(log_header, text="0 entries", bg="#1a1a2e", fg="#555",
                                  font=("Consolas", 8))
        self.log_count.pack(side="right")

        # ── Log text area ──
        self.log = scrolledtext.ScrolledText(
            self.frame, height=14, bg="#0d0d1a", fg="#a0ffa0",
            font=("Consolas", 9), bd=0, highlightthickness=0,
            insertbackground="#a0ffa0"
        )
        self.log.pack(fill="both", expand=True, padx=12, pady=(2, 8))

        # Tag for colored log entries
        self.log.tag_config("save", foreground="#ffd700")
        self.log.tag_config("ts", foreground="#555")

        # ── Drag support ──
        self.title_bar.bind("<Button-1>", self.start_drag)
        self.title_bar.bind("<B1-Motion>", self.on_drag)
        self.title_label.bind("<Button-1>", self.start_drag)
        self.title_label.bind("<B1-Motion>", self.on_drag)

        # ── Entry counter ──
        self._entry_count = 0

        # ── Start hotkey listener ──
        self._running = True
        keyboard.add_hotkey(self.SAVE_HOTKEY, self.save_current)

        # ── Start update loop at 30 Hz ──
        self.update()

    # ── Drag ──
    def start_drag(self, event):
        self._drag_x = event.x_root
        self._drag_y = event.y_root

    def on_drag(self, event):
        dx = event.x_root - self._drag_x
        dy = event.y_root - self._drag_y
        x = self.root.winfo_x() + dx
        y = self.root.winfo_y() + dy
        self.root.geometry(f"+{x}+{y}")
        self._drag_x = event.x_root
        self._drag_y = event.y_root

    # ── Log helper ──
    def log_line(self, text, tag=None):
        self.log.insert("end", text, tag)
        self.log.see("end")

    # ── Save current pos + color (triggered by F2) ──
    def save_current(self):
        try:
            x, y = get_mouse_pos()
            r, g, b = get_pixel_color(x, y)
            ts = datetime.now().strftime("%H:%M:%S")
            self._entry_count += 1

            self.log_line(f"[{ts}] ", "ts")
            self.log_line(f"#{self._entry_count}  ", "save")
            self.log_line(f"pos=({x:5d}, {y:5d})  ")
            self.log_line(f"rgb=({r:3d}, {g:3d}, {b:3d})  ")
            self.log_line(f"hex=#{r:02x}{g:02x}{b:02x}\n")

            self.log_count.config(text=f"{self._entry_count} entries")
        except Exception as e:
            self.log_line(f"[ERR] Failed to save: {e}\n")

    # ── Live update loop (30 Hz = 33 ms) ──
    def update(self):
        if not self._running:
            return
        try:
            x, y = get_mouse_pos()
            r, g, b = get_pixel_color(x, y)
            hex_color = f"#{r:02x}{g:02x}{b:02x}"
            self.pos_label.config(text=f"({x}, {y})")
            self.rgb_label.config(text=f"({r}, {g}, {b})")
            self.hex_label.config(text=hex_color)
            self.swatch.config(bg=hex_color)
        except Exception:
            pass
        self.root.after(33, self.update)

    def shutdown(self):
        self._running = False
        try:
            keyboard.remove_hotkey(self.SAVE_HOTKEY)
        except Exception:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = MouseTracker()
    app.run()
