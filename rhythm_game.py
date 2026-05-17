"""
Rhythm game assistant — 4-key detection & auto-press.
On startup: pick 4 detection points manually (F7).
Transparent overlay GUI, F8 pause, F9 toggle sliders.
"""

import tkinter as tk
import ctypes
from ctypes import wintypes
from PIL import ImageGrab
import mss
import keyboard
from pynput.keyboard import Controller, KeyCode
import time
import threading
from datetime import datetime
from collections import deque

# ── Windows API ──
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


# ── Defaults ──
DETECT_HZ = 20
COLOR_THRESHOLD = 60
COOLDOWN_MS = 50
SAMPLE_RADIUS = 5
PAUSE_HOTKEY = "f8"
SLIDER_HOTKEY = "f9"
SETUP_HOTKEY = "f7"
LANE_KEYS = ["d", "f", "j", "k"]
LANE_NAMES = ["1 [D]", "2 [F]", "3 [J]", "4 [K]"]

kbd = Controller()


def send_key(key: str):
    kbd.press(KeyCode.from_char(key))
    kbd.release(KeyCode.from_char(key))


def color_dist(r1, g1, b1, r2, g2, b2):
    return ((r1 - r2) ** 2 + (g1 - g2) ** 2 + (b1 - b2) ** 2) ** 0.5


# ── GUI ──
class RhythmGUI:
    def __init__(self, engine):
        self.engine = engine
        self.root = tk.Tk()
        self.root.title("Rhythm Assist")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.70)
        self.root.configure(bg="#0a0a0a")

        self._w = 300
        self._h_compact = 200
        self._h_expand = 270
        self.root.geometry(f"{self._w}x{self._h_compact}+2100+40")

        # ── Title bar ──
        self.title_bar = tk.Frame(self.root, bg="#111", height=20)
        self.title_bar.pack(fill="x")
        self.title_label = tk.Label(
            self.title_bar, text="Rhythm Assist | F7=Setup F8=Pause F9=Sliders",
            bg="#111", fg="#888", font=("Consolas", 7)
        )
        self.title_label.pack(side="left", padx=6, pady=1)
        self.close_btn = tk.Label(
            self.title_bar, text="X", bg="#111", fg="#ff4444",
            font=("Consolas", 9, "bold"), cursor="hand2"
        )
        self.close_btn.pack(side="right", padx=6)
        self.close_btn.bind("<Button-1>", lambda e: self.shutdown())

        # ── Status + stats ──
        row1 = tk.Frame(self.root, bg="#0a0a0a")
        row1.pack(fill="x", padx=8, pady=(6, 0))

        self.status_dot = tk.Canvas(row1, width=8, height=8,
                                    bg="#ffaa00", highlightthickness=0)
        self.status_dot.pack(side="left")
        self.status_label = tk.Label(
            row1, text="SETUP", bg="#0a0a0a", fg="#ffaa00",
            font=("Consolas", 10, "bold")
        )
        self.status_label.pack(side="left", padx=4)
        self.fps_label = tk.Label(row1, text="", bg="#0a0a0a",
                                  fg="#aaa", font=("Consolas", 9))
        self.fps_label.pack(side="right")
        self.hits_label = tk.Label(row1, text="", bg="#0a0a0a",
                                   fg="#aaa", font=("Consolas", 9))
        self.hits_label.pack(side="right", padx=(0, 8))

        # ── Lane bars ──
        self.lane_bars = []
        self.lane_dist_labels = []
        lane_colors = ["#ff6b6b", "#ffd93d", "#6bcb77", "#4d96ff"]
        for i in range(4):
            row = tk.Frame(self.root, bg="#0a0a0a")
            row.pack(fill="x", padx=8, pady=1)
            tk.Label(row, text=LANE_NAMES[i], bg="#0a0a0a",
                     fg=lane_colors[i], font=("Consolas", 9), width=10, anchor="w").pack(side="left")
            bar = tk.Canvas(row, width=130, height=8, bg="#1a1a1a", highlightthickness=0)
            bar.pack(side="left", padx=(4, 0))
            dist_lbl = tk.Label(row, text="--", bg="#0a0a0a", fg="#555",
                                font=("Consolas", 8), width=6, anchor="e")
            dist_lbl.pack(side="right")
            self.lane_bars.append(bar)
            self.lane_dist_labels.append(dist_lbl)

        # ── Separator ──
        self.sep = tk.Frame(self.root, bg="#1a1a1a", height=1)
        self.sep.pack(fill="x", padx=8, pady=(4, 2))

        # ── Slider panel (collapsed by default) ──
        self.slider_panel = tk.Frame(self.root, bg="#0a0a0a")

        # ── FPS slider ──
        fps_frame = tk.Frame(self.slider_panel, bg="#0a0a0a")
        fps_frame.pack(fill="x", padx=8, pady=1)
        tk.Label(fps_frame, text="FPS:", bg="#0a0a0a", fg="#555",
                 font=("Consolas", 8), width=4, anchor="w").pack(side="left")
        self.fps_val_label = tk.Label(fps_frame, text=str(DETECT_HZ),
                                      bg="#0a0a0a", fg="#aaa", font=("Consolas", 9, "bold"), width=3)
        self.fps_val_label.pack(side="right")
        self.fps_scale = tk.Scale(
            fps_frame, from_=5, to=60, orient="horizontal",
            bg="#0a0a0a", fg="#aaa", highlightthickness=0, bd=0,
            length=170, sliderlength=10, troughcolor="#1a1a1a",
            activebackground="#333", command=self.on_fps_change
        )
        self.fps_scale.set(DETECT_HZ)
        self.fps_scale.pack(side="right", padx=(0, 4))

        # ── Threshold slider ──
        thresh_frame = tk.Frame(self.slider_panel, bg="#0a0a0a")
        thresh_frame.pack(fill="x", padx=8, pady=1)
        tk.Label(thresh_frame, text="Thr:", bg="#0a0a0a", fg="#555",
                 font=("Consolas", 8), width=4, anchor="w").pack(side="left")
        self.thresh_val_label = tk.Label(thresh_frame, text=str(COLOR_THRESHOLD),
                                         bg="#0a0a0a", fg="#aaa", font=("Consolas", 9, "bold"), width=3)
        self.thresh_val_label.pack(side="right")
        self.thresh_scale = tk.Scale(
            thresh_frame, from_=30, to=150, orient="horizontal",
            bg="#0a0a0a", fg="#aaa", highlightthickness=0, bd=0,
            length=170, sliderlength=10, troughcolor="#1a1a1a",
            activebackground="#333", command=self.on_threshold_change
        )
        self.thresh_scale.set(COLOR_THRESHOLD)
        self.thresh_scale.pack(side="right", padx=(0, 4))

        # ── Cooldown slider ──
        cooldown_frame = tk.Frame(self.slider_panel, bg="#0a0a0a")
        cooldown_frame.pack(fill="x", padx=8, pady=1)
        tk.Label(cooldown_frame, text="Cd:", bg="#0a0a0a", fg="#555",
                 font=("Consolas", 8), width=4, anchor="w").pack(side="left")
        self.cooldown_val_label = tk.Label(cooldown_frame, text=f"{COOLDOWN_MS}ms",
                                           bg="#0a0a0a", fg="#aaa", font=("Consolas", 9, "bold"), width=5)
        self.cooldown_val_label.pack(side="right")
        self.cooldown_scale = tk.Scale(
            cooldown_frame, from_=0, to=self._cooldown_max(),
            orient="horizontal",
            bg="#0a0a0a", fg="#aaa", highlightthickness=0, bd=0,
            length=170, sliderlength=10, troughcolor="#1a1a1a",
            activebackground="#333", command=self.on_cooldown_change
        )
        self.cooldown_scale.set(COOLDOWN_MS)
        self.cooldown_scale.pack(side="right", padx=(0, 4))

        self._sliders_visible = False

        # ── Log ──
        self.log_text = tk.Label(self.root, text="", bg="#0a0a0a", fg="#ccc",
                                 font=("Consolas", 8), anchor="w", justify="left")
        self.log_text.pack(fill="x", padx=8, pady=(4, 4))

        # ── Drag ──
        self.title_bar.bind("<Button-1>", self.start_drag)
        self.title_bar.bind("<B1-Motion>", self.on_drag)
        self.title_label.bind("<Button-1>", self.start_drag)
        self.title_label.bind("<B1-Motion>", self.on_drag)

        self._setup_step = 0
        self.refresh_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)

        self.root.after(200, self.start_setup)

    def _cooldown_max(self):
        return max(1, int(1000 / self.engine.detect_hz))

    # ── Setup ──
    def start_setup(self):
        self._setup_step = 0
        self.engine.setup_lanes = []
        self.status_dot.config(bg="#ffaa00")
        self.status_label.config(text="SETUP", fg="#ffaa00")
        self.log_text.config(
            text=f"Pick {LANE_NAMES[0]}: move cursor to\n"
                 f"detection spot and press {SETUP_HOTKEY.upper()}",
            fg="#ffaa00"
        )
        keyboard.add_hotkey(SETUP_HOTKEY, self.on_setup_pick)

    def on_setup_pick(self):
        x, y = get_mouse_pos()
        r, g, b = get_pixel_color(x, y)
        i = self._setup_step

        lane = {"x": x, "y": y, "br": r, "bg": g, "bb": b, "key": LANE_KEYS[i], "name": str(i + 1)}
        self.engine.setup_lanes.append(lane)

        self.engine.log(f"L{i+1}[{LANE_KEYS[i].upper()}]: ({x},{y}) rgb=({r},{g},{b})")
        self.log_text.config(text=self.engine.get_recent_log(), fg="#ccc")

        self._setup_step += 1
        if self._setup_step >= 4:
            keyboard.remove_hotkey(SETUP_HOTKEY)
            self.engine.commit_setup()
            self.status_dot.config(bg="#ff4444")
            self.status_label.config(text="PAUSED", fg="#ff4444")
            self.engine.log("Setup done. Press F8 to start.")
            self.log_text.config(text=self.engine.get_recent_log(), fg="#ccc")
        else:
            self.log_text.config(
                text=self.log_text.cget("text") + "\n" +
                f"Pick {LANE_NAMES[self._setup_step]}: press {SETUP_HOTKEY.upper()}",
                fg="#ffaa00"
            )

    # ── Toggle sliders ──
    def toggle_sliders(self):
        if self._sliders_visible:
            self.slider_panel.pack_forget()
            self._sliders_visible = False
            self.root.geometry(f"{self._w}x{self._h_compact}")
        else:
            self.slider_panel.pack(fill="x", before=self.log_text)
            self._sliders_visible = True
            self.root.geometry(f"{self._w}x{self._h_expand}")

    # ── Slider callbacks ──
    def on_fps_change(self, val):
        v = int(val)
        self.engine.detect_hz = v
        self.fps_val_label.config(text=str(v))
        new_max = self._cooldown_max()
        self.cooldown_scale.config(to=new_max)
        cur = int(self.cooldown_scale.get())
        if cur > new_max:
            self.cooldown_scale.set(new_max)
            self.engine.cooldown = new_max / 1000.0
            self.cooldown_val_label.config(text=f"{new_max}ms")

    def on_threshold_change(self, val):
        v = int(val)
        self.engine.threshold = v
        self.thresh_val_label.config(text=str(v))

    def on_cooldown_change(self, val):
        v = int(val)
        self.engine.cooldown = v / 1000.0
        self.cooldown_val_label.config(text=f"{v}ms")

    # ── Drag ──
    def start_drag(self, event):
        self._dx = event.x_root
        self._dy = event.y_root

    def on_drag(self, event):
        dx = event.x_root - self._dx
        dy = event.y_root - self._dy
        self.root.geometry(f"+{self.root.winfo_x() + dx}+{self.root.winfo_y() + dy}")
        self._dx = event.x_root
        self._dy = event.y_root

    # ── UI refresh (10 Hz) ──
    def refresh_ui(self):
        eng = self.engine

        if eng.running:
            self.status_dot.config(bg="#00ff00")
            self.status_label.config(text="RUNNING", fg="#00ff00")
            self.fps_label.config(text=f"FPS:{eng.current_fps:.0f}")
            self.hits_label.config(text=f"Hits:{eng.total_hits}")
        elif eng.setup_done:
            self.status_dot.config(bg="#ff4444")
            self.status_label.config(text="PAUSED", fg="#ff4444")
            self.fps_label.config(text=f"FPS:{eng.current_fps:.0f}")
            self.hits_label.config(text=f"Hits:{eng.total_hits}")
        else:
            self.fps_label.config(text="")
            self.hits_label.config(text="")

        t = time.time()
        for i, bar in enumerate(self.lane_bars):
            elapsed = t - eng.last_press_time[i]
            if elapsed < 0.3:
                bar.config(bg="#00ff88")
            else:
                bar.config(bg="#1a1a1a")

            if eng.current_dists[i] >= 0:
                d = eng.current_dists[i]
                if d > eng.threshold:
                    c = "#ff4444"
                elif d > eng.threshold * 0.6:
                    c = "#ffaa00"
                else:
                    c = "#555"
                self.lane_dist_labels[i].config(text=f"{d:.0f}", fg=c)
            else:
                self.lane_dist_labels[i].config(text="--")

        self.root.after(100, self.refresh_ui)

    def shutdown(self):
        self.engine.stop()
        try:
            keyboard.remove_hotkey(SETUP_HOTKEY)
        except Exception:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


# ── Detection Engine ──
class DetectionEngine:
    def __init__(self):
        self.running = False
        self.setup_done = False
        self.lanes = []
        self.setup_lanes = []
        self.detect_hz = DETECT_HZ
        self.threshold = COLOR_THRESHOLD
        self.cooldown = COOLDOWN_MS / 1000.0
        self.total_hits = 0
        self.current_fps = 0.0
        self.last_press_time = [0.0, 0.0, 0.0, 0.0]
        self.current_dists = [-1.0, -1.0, -1.0, -1.0]
        self._log = deque(maxlen=5)
        self._sct = mss.MSS()
        self._stop = False
        self._sample_radius = SAMPLE_RADIUS

    def log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log.append(f"[{ts}] {msg}")

    def get_recent_log(self):
        return "\n".join(self._log) if self._log else ""

    def commit_setup(self):
        self.lanes = list(self.setup_lanes)
        self.setup_done = True

    def stop(self):
        self.running = False
        self._stop = True

    def toggle_pause(self):
        if not self.setup_done:
            return
        self.running = not self.running
        self.log("RUNNING" if self.running else "PAUSED")

    def _sample_region_avg(self, img, cx, cy, left, top):
        r, g, b = 0, 0, 0
        count = 0
        rad = self._sample_radius
        for dy in range(-rad, rad + 1):
            for dx in range(-rad, rad + 1):
                px = cx - left + dx
                py = cy - top + dy
                pixel = img.pixel(px, py)
                b += pixel[0]
                g += pixel[1]
                r += pixel[2]
                count += 1
        return r // count, g // count, b // count

    def run(self):
        self.log("Waiting for setup...")
        frame_times = deque(maxlen=60)
        rad = self._sample_radius

        while not self._stop:
            if not self.running or not self.lanes:
                time.sleep(0.05)
                continue

            t0 = time.perf_counter()

            lanes = self.lanes
            xs = [L["x"] for L in lanes]
            ys = [L["y"] for L in lanes]
            left = min(xs) - rad
            top = min(ys) - rad
            right = max(xs) + rad + 1
            bottom = max(ys) + rad + 1

            try:
                img = self._sct.grab({
                    "left": left, "top": top,
                    "width": right - left, "height": bottom - top
                })
            except Exception:
                continue

            now = time.time()

            for i, lane in enumerate(lanes):
                if now - self.last_press_time[i] < self.cooldown:
                    continue

                avg_r, avg_g, avg_b = self._sample_region_avg(
                    img, lane["x"], lane["y"], left, top
                )
                dist = color_dist(avg_r, avg_g, avg_b, lane["br"], lane["bg"], lane["bb"])
                self.current_dists[i] = dist

                if dist > self.threshold:
                    send_key(lane["key"])
                    self.last_press_time[i] = now
                    self.total_hits += 1
                    self.log(f"L{i+1}[{lane['key'].upper()}] dist={dist:.0f}")

            for i in range(len(lanes)):
                if now - self.last_press_time[i] < self.cooldown:
                    self.current_dists[i] = -1.0

            t1 = time.perf_counter()
            frame_times.append(t1 - t0)
            if len(frame_times) >= 10:
                avg_t = sum(frame_times) / len(frame_times)
                self.current_fps = 1.0 / avg_t if avg_t > 0 else 0

            elapsed = t1 - t0
            interval = 1.0 / self.detect_hz
            if elapsed < interval:
                time.sleep(interval - elapsed)


# ── Main ──
def main():
    engine = DetectionEngine()
    keyboard.add_hotkey(PAUSE_HOTKEY, engine.toggle_pause)

    detect_thread = threading.Thread(target=engine.run, daemon=True)
    detect_thread.start()

    gui = RhythmGUI(engine)
    keyboard.add_hotkey(SLIDER_HOTKEY, gui.toggle_sliders)

    gui.run()


if __name__ == "__main__":
    main()
