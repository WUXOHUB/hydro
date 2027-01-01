# hydro_launcher.py
# Hydro Client — Frostium-style launcher
# Full-bleed animated waterfall + iOS Liquid Glass buttons + centered Play
# Requires: pip install pillow
# Needs: hydro_versions.py, hydro_auth.py in the same folder.

import os, sys, json, math, random, threading, subprocess, shutil
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageDraw, ImageFilter, ImageTk

from hydro_versions import (
    VersionInstaller, install_fabric, extract_natives, current_platform,
)
import hydro_auth

APP_NAME      = "Hydro Client"
VERSION       = "1.0.0-openbeta"
CONFIG_FILE   = "hydro_config.json"
BASE_DIR      = os.path.join(os.path.expanduser("~"), ".hydroclient")
INSTANCES_DIR = os.path.join(BASE_DIR, "instances")

# Palette
BG_DARK     = (4, 12, 24)
BG_MID      = (10, 26, 46)
TEXT_MAIN   = "#f3fbff"
TEXT_SOFT   = "#cfe6f7"
TEXT_MUTED  = "#8fb4d6"
ACCENT      = "#5ce1ff"
SUCCESS     = "#34d399"
DANGER      = "#f87171"
WARN        = "#fbbf24"

DEFAULT_CONFIG = {
    "java_path": "java",
    "username": "Player",
    "memory_mb": 2048,
    "last_instance": None,
    "instances": {},
    "fps_preset": "Balanced",
    "account": None,
}


# ============================================================
#  iOS LIQUID GLASS RENDERER
# ============================================================
def make_glass_pill(width, height, backdrop_crop=None,
                    tint=(255, 255, 255), tint_alpha=42,
                    blur_radius=14, active=False, pressed=False,
                    danger=False, golden=False):
    S = 2
    W, H = width * S, height * S
    r = (height // 2) * S

    if backdrop_crop is not None and backdrop_crop.size[0] > 0:
        bg = backdrop_crop.convert("RGBA").resize((W, H), Image.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(blur_radius * S))
    else:
        bg = Image.new("RGBA", (W, H), (12, 28, 50, 255))

    if golden:
        t_col, t_a = (255, 205, 70), 70
    elif danger:
        t_col, t_a = (255, 95, 95), 68
    elif active:
        t_col, t_a = (255, 255, 255), 72
    else:
        t_col, t_a = tint, tint_alpha

    tint_layer = Image.new("RGBA", (W, H), (*t_col, t_a))
    glass = Image.alpha_composite(bg, tint_layer)

    sheen = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    sd.ellipse([-W*0.25, -H*0.95, W*1.25, H*0.72],
               fill=(255, 255, 255, 46 if not pressed else 26))
    sd.polygon([(W*0.08, 0), (W*0.38, 0), (W*0.18, H), (-W*0.12, H)],
               fill=(255, 255, 255, 26))
    sd.polygon([(W*0.55, 0), (W*0.68, 0), (W*0.48, H), (W*0.35, H)],
               fill=(255, 255, 255, 16))
    sheen = sheen.filter(ImageFilter.GaussianBlur(4 * S))
    glass = Image.alpha_composite(glass, sheen)

    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, W-1, H-1], r, fill=255)
    glass.putalpha(Image.composite(glass.getchannel("A"),
                                   Image.new("L", (W, H), 0), mask))

    rim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rim_col = (255, 255, 255, 210 if not pressed else 150)
    if golden: rim_col = (255, 228, 130, 230)
    if danger: rim_col = (255, 170, 170, 210)
    rd.rounded_rectangle([S//2, S//2, W-1-S//2, H-1-S//2], r,
                         outline=rim_col, width=max(1, S))
    rd.rounded_rectangle([2*S, H*0.52, W-2*S, H-2*S], r,
                         outline=(0, 0, 0, 55), width=max(1, S))
    glass = Image.alpha_composite(glass, rim)

    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.paste(glass, (0, 0), mask)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.rounded_rectangle([2*S, 3*S, W-2*S, H-2*S], r, fill=(0, 0, 0, 90))
    glow = glow.filter(ImageFilter.GaussianBlur(7 * S))
    final = Image.alpha_composite(glow, out)

    return final.resize((width, height), Image.LANCZOS)


# ============================================================
#  GLASS BUTTON — Canvas-based (no Tk width/height collisions)
# ============================================================
class GlassButton(tk.Canvas):
    def __init__(self, parent, text, command=None, w=160, h=46,
                 font=("Segoe UI", 10, "bold"), style="glass",
                 backdrop_getter=None, **kw):
        super().__init__(parent, width=w, height=h, bd=0,
                         highlightthickness=0, bg="#061222", **kw)
        self._text = text
        self._command = command
        self._w = w
        self._h = h
        self._font = font
        self._style = style
        self._backdrop_getter = backdrop_getter
        self._state = "normal"
        self._hover = False
        self._pressed = False
        self._img = None
        self._render()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _on_enter(self, _): self._hover = True; self._render()
    def _on_leave(self, _): self._hover = False; self._pressed = False; self._render()
    def _on_press(self, _):
        if self._state == "normal":
            self._pressed = True; self._render()
    def _on_release(self, _):
        was = self._pressed
        self._pressed = False
        self._render()
        if was and self._state == "normal" and self._command:
            self._command()

    def set_state(self, state):
        self._state = state; self._render()

    def set_text(self, text):
        self._text = text; self._render()

    def set_style(self, style):
        self._style = style; self._render()

    def _render(self):
        crop = None
        if self._backdrop_getter:
            try:
                x = self.winfo_rootx() - self.winfo_toplevel().winfo_rootx()
                y = self.winfo_rooty() - self.winfo_toplevel().winfo_rooty()
                crop = self._backdrop_getter(x, y, self._w, self._h)
            except Exception:
                crop = None

        img = make_glass_pill(
            self._w, self._h, backdrop_crop=crop,
            active=(self._style == "active" or self._hover),
            pressed=self._pressed,
            danger=(self._style == "danger"),
            golden=(self._style == "golden"),
            tint_alpha=78 if self._hover else
                       (48 if self._style != "active" else 110),
        )
        self._img = ImageTk.PhotoImage(img)

        if self._state != "normal":
            fg = "#7d93aa"
        elif self._style == "active":
            fg = "#ffffff"
        elif self._style == "golden":
            fg = "#ffe9a6"
        else:
            fg = TEXT_MAIN

        self.delete("all")
        self.create_image(0, 0, image=self._img, anchor="nw")
        self.create_text(self._w // 2, self._h // 2, text=self._text,
                         fill=fg, font=self._font, anchor="center",
                         justify="center")


# ============================================================
#  ANIMATED WATERFALL BACKDROP
# ============================================================
class Backdrop(tk.Canvas):
    def __init__(self, parent, **kw):
        super().__init__(parent, bd=0, highlightthickness=0,
                         bg="#061222", **kw)
        self.w, self.h = 1, 1
        self.t = 0.0
        self._photo = None
        self._pil = None
        self._streaks = []
        self._mist = []
        self._running = True
        self.bind("<Configure>", self._on_resize)
        self.after(30, self._tick)

    def _on_resize(self, e):
        self.w, self.h = max(1, e.width), max(1, e.height)
        self._init_particles()

    def _init_particles(self):
        n = max(50, self.w // 10)
        self._streaks = [self._new_streak(True) for _ in range(n)]
        self._mist = [
            {"x": random.uniform(0, self.w),
             "y": random.uniform(self.h*0.45, self.h*1.05),
             "r": random.uniform(70, 190),
             "a": random.uniform(22, 64),
             "dx": random.uniform(-10, 10),
             "dy": random.uniform(10, 26)}
            for _ in range(16)
        ]

    def _new_streak(self, random_y=False):
        return {
            "x": random.uniform(0, max(1, self.w)),
            "y": random.uniform(-self.h, 0) if not random_y
                 else random.uniform(0, self.h),
            "len": random.uniform(20, 90),
            "speed": random.uniform(220, 620),
            "width": random.uniform(1.0, 3.2),
            "alpha": random.uniform(45, 140),
        }

    def _tick(self):
        if not self._running:
            return
        self.t += 0.016
        self._draw()
        self.after(16, self._tick)

    def _draw(self):
        if self.w < 4 or self.h < 4:
            return
        W, H = self.w, self.h

        grad = Image.new("RGB", (1, H))
        px = grad.load()
        for y in range(H):
            t = y / max(1, H - 1)
            r = int(10*(1-t) + 4*t)
            g = int(26*(1-t) + 12*t)
            b = int(44*(1-t) + 20*t)
            px[0, y] = (r, g, b)
        img = grad.resize((W, H)).convert("RGBA")

        col = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(col)
        cx = W // 2
        half = int(W * 0.30 + 14 * math.sin(self.t * 1.2))
        for i in range(half, 0, -10):
            a = int(22 * (1 - i / max(1, half)))
            cd.rectangle([cx-i, 0, cx+i, H], fill=(90, 190, 255, a))
        col = col.filter(ImageFilter.GaussianBlur(36))
        img = Image.alpha_composite(img, col)

        streaks = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(streaks)
        dt = 0.016
        for p in self._streaks:
            p["y"] += p["speed"] * dt
            p["x"] += math.sin(self.t*2 + p["y"]*0.01) * 8 * dt
            if p["y"] > H + p["len"]:
                p.update(self._new_streak(False))
            edge = 1 - min(1, abs(p["x"] - cx) / max(1, half))
            a = int(p["alpha"] * (0.55 + 0.45*edge))
            c = (170, 230, 255) if edge > 0.55 else (70, 160, 230)
            sd.line([p["x"], p["y"], p["x"], p["y"] + p["len"]],
                    fill=(*c, a), width=max(1, int(p["width"])))
        streaks = streaks.filter(ImageFilter.GaussianBlur(0.8))
        img = Image.alpha_composite(img, streaks)

        mist = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        md = ImageDraw.Draw(mist)
        for m in self._mist:
            m["x"] += m["dx"] * dt
            m["y"] += m["dy"] * dt
            if m["y"] - m["r"] > H:
                m["y"] = H + m["r"]*0.4
                m["x"] = random.uniform(0, W)
            if m["x"] < -m["r"] or m["x"] > W + m["r"]:
                m["x"] = random.uniform(0, W)
            md.ellipse([m["x"]-m["r"], m["y"]-m["r"]*0.45,
                        m["x"]+m["r"], m["y"]+m["r"]*0.45],
                       fill=(190, 235, 255, int(m["a"])))
        mist = mist.filter(ImageFilter.GaussianBlur(34))
        img = Image.alpha_composite(img, mist)

        vig = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        vd = ImageDraw.Draw(vig)
        vd.ellipse([-W*0.25, -H*0.35, W*1.25, H*1.25],
                   outline=(0, 0, 0, 110), width=max(60, W//10))
        vig = vig.filter(ImageFilter.GaussianBlur(70))
        img = Image.alpha_composite(img, vig)

        self._pil = img
        self._photo = ImageTk.PhotoImage(img)
        self.delete("all")
        self.create_image(0, 0, image=self._photo, anchor="nw")

    def crop(self, x, y, w, h):
        if self._pil is None:
            return None
        x0 = max(0, min(self.w, int(x)))
        y0 = max(0, min(self.h, int(y)))
        x1 = max(x0 + 1, min(self.w, x0 + int(w)))
        y1 = max(y0 + 1, min(self.h, y0 + int(h)))
        return self._pil.crop((x0, y0, x1, y1))


# ============================================================
#  MAIN WINDOW
# ============================================================
class HydroLauncher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} — {VERSION}")
        self.geometry("1180x760")
        self.minsize(1040, 680)
        self.configure(bg="#04101e")

        self.cfg = self.load_config()
        self.selected_instance = self.cfg.get("last_instance")
        self.manifest = None
        self._installing = False
        self._view = "home"
        os.makedirs(INSTANCES_DIR, exist_ok=True)

        self.bg = Backdrop(self)
        self.bg.place(x=0, y=0, relwidth=1, relheight=1)

        self._glass_buttons = []

        self._build_topbar()
        self._build_hero()
        self._build_panels()
        self._build_dock()

        self.refresh_instances()
        self.fetch_manifest_async()

        if self.cfg.get("account"):
            self._apply_signed_in(self.cfg["account"])

        self.bind("<Configure>", lambda e: self._refresh_glass())

    # ---------- config ----------
    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE) as f:
                    d = json.load(f)
                c = json.loads(json.dumps(DEFAULT_CONFIG))
                c.update(d)
                return c
            except Exception:
                pass
        return json.loads(json.dumps(DEFAULT_CONFIG))

    def save_config(self):
        self.cfg["last_instance"] = self.selected_instance
        try:
            with open(CONFIG_FILE, "w") as f:
                json.dump(self.cfg, f, indent=2)
        except Exception:
            pass

    def _refresh_glass(self):
        for btn in self._glass_buttons:
            if btn.winfo_exists():
                btn._render()

    def _glass(self, parent, text, cmd=None, width=160, height=46,
               font=("Segoe UI", 10, "bold"), style="glass"):
        b = GlassButton(parent, text, cmd, w=width, h=height,
                        font=font, style=style,
                        backdrop_getter=self.bg.crop)
        self._glass_buttons.append(b)
        return b

    # ---------- TOP BAR ----------
    def _build_topbar(self):
        self.topbar = tk.Frame(self, bg="#061222")
        self.topbar.place(x=18, y=14, relwidth=1.0, width=-36, height=44)

        logo = tk.Frame(self.topbar, bg="#061222")
        logo.pack(side="left")
        tk.Label(logo, text="❄", font=("Segoe UI Symbol", 18, "bold"),
                 bg="#061222", fg=TEXT_MAIN).pack(side="left")
        tk.Label(logo, text="HYDRO", font=("Segoe UI", 15, "bold"),
                 bg="#061222", fg=TEXT_MAIN).pack(side="left", padx=(6, 0))

        right = tk.Frame(self.topbar, bg="#061222")
        right.pack(side="right")

        self.players_pill = self._glass(
            right, "👤  Nobody online", width=150, height=36,
            font=("Segoe UI", 9, "bold"))
        self.players_pill.pack(side="left", padx=6)

        self.plus_btn = self._glass(
            right, "✦  Get Hydro+", width=130, height=36,
            font=("Segoe UI", 9, "bold"), style="golden")
        self.plus_btn.pack(side="left", padx=6)

        self.coins = tk.Label(right, text="◉  0", font=("Segoe UI", 9, "bold"),
                              bg="#061222", fg=TEXT_MAIN)
        self.coins.pack(side="left", padx=8)

        self.avatar = tk.Label(right, text="👤", font=("Segoe UI Emoji", 13),
                               bg="#0c223a", fg=TEXT_MAIN, width=2, height=1)
        self.avatar.pack(side="left", padx=6)

        for sym, fn in (("—", self.iconify),
                        ("▢", self._toggle_max),
                        ("✕", self.destroy)):
            b = tk.Button(right, text=sym, command=fn, bg="#061222",
                          fg=TEXT_SOFT, activebackground="#12314f",
                          activeforeground="#fff", bd=0, relief="flat",
                          font=("Segoe UI", 11), cursor="hand2", width=3)
            b.pack(side="left", padx=1)

    def _toggle_max(self):
        try:
            self.state("zoomed" if self.state() != "zoomed" else "normal")
        except Exception:
            pass

    # ---------- HERO ----------
    def _build_hero(self):
        self.hero = tk.Frame(self, bg="#061222")
        self.hero.place(relx=0.5, rely=0.40, anchor="center")

        self.hero_title = tk.Label(self.hero, text="No instance selected",
                                   font=("Segoe UI", 44, "bold"),
                                   bg="#061222", fg="#ffffff")
        self.hero_title.pack()

        self.hero_sub = tk.Label(self.hero,
                                 text="Create or pick an instance below.",
                                 font=("Segoe UI", 12),
                                 bg="#061222", fg=TEXT_SOFT)
        self.hero_sub.pack(pady=(4, 22))

        row = tk.Frame(self.hero, bg="#061222")
        row.pack()

        self.play_btn = self._glass(
            row, "▶   PLAY", self.on_launch,
            width=280, height=64,
            font=("Segoe UI", 15, "bold"), style="active")
        self.play_btn.pack(side="left", padx=8)

        self.opt_btn = self._glass(
            row, "⚙", self.open_options,
            width=64, height=64,
            font=("Segoe UI Symbol", 18, "bold"))
        self.opt_btn.pack(side="left", padx=8)

        self.status_var = tk.StringVar(value="Ready.")
        self.status_label = tk.Label(self.hero, textvariable=self.status_var,
                                     font=("Segoe UI", 9),
                                     bg="#061222", fg=TEXT_MUTED)
        self.status_label.pack(pady=(16, 0))

    # ---------- PANELS ----------
    def _build_panels(self):
        self.left_panel = tk.Frame(self, bg="#061222")
        self.left_panel.place(x=22, y=84, width=250,
                              relheight=1.0, height=-190)

        tk.Label(self.left_panel, text="INSTANCES", font=("Segoe UI", 9, "bold"),
                 bg="#061222", fg=ACCENT).pack(anchor="w", pady=(0, 4))

        self.inst_list = tk.Listbox(
            self.left_panel, bg="#0a1c30", fg=TEXT_MAIN,
            selectbackground="#1f6d9e", selectforeground="#ffffff",
            relief="flat", font=("Segoe UI", 10),
            activestyle="none", highlightthickness=0, borderwidth=0)
        self.inst_list.pack(fill="both", expand=True, pady=(0, 8))
        self.inst_list.bind("<<ListboxSelect>>", self.on_instance_select)

        row = tk.Frame(self.left_panel, bg="#061222")
        row.pack(fill="x")
        self._glass(row, "＋ New", self.new_instance, width=116, height=38,
                    font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self._glass(row, "✕ Delete", self.delete_instance,
                    width=116, height=38,
                    font=("Segoe UI", 9, "bold"),
                    style="danger").pack(side="left")

        self.right_panel = tk.Frame(self, bg="#061222")
        self.right_panel.place(relx=1.0, x=-22, y=84, width=280, anchor="ne",
                               relheight=1.0, height=-190)

        tk.Label(self.right_panel, text="SETTINGS", font=("Segoe UI", 9, "bold"),
                 bg="#061222", fg=ACCENT).pack(anchor="w", pady=(0, 8))

        self.user_var = tk.StringVar(value=self.cfg["username"])
        self._field("Username", self.user_var)

        self.mem_var = tk.IntVar(value=self.cfg["memory_mb"])
        self._scale("Memory (MB)", self.mem_var, 512, 16384, 256)

        self.java_var = tk.StringVar(value=self.cfg["java_path"])
        self._field("Java path", self.java_var)

        self._glass(self.right_panel, "Save settings", self.on_save,
                    width=280, height=40,
                    font=("Segoe UI", 9, "bold")).pack(pady=(6, 14))

        tk.Frame(self.right_panel, bg="#1a3a5c",
                 height=1).pack(fill="x", pady=4)

        tk.Label(self.right_panel, text="MICROSOFT ACCOUNT",
                 font=("Segoe UI", 9, "bold"), bg="#061222",
                 fg=ACCENT).pack(anchor="w", pady=(6, 4))
        self.auth_status = tk.Label(
            self.right_panel,
            text="Not signed in.\nSign in with your Microsoft account.",
            font=("Segoe UI", 8), bg="#061222", fg=TEXT_MUTED,
            justify="left")
        self.auth_status.pack(anchor="w", pady=(0, 8))

        self.signin_btn = self._glass(
            self.right_panel, "Sign in with Microsoft", self.start_sign_in,
            width=280, height=44, font=("Segoe UI", 10, "bold"))
        self.signin_btn.pack()

        self.left_panel.place_forget()
        self.right_panel.place_forget()

    def _field(self, label, var):
        tk.Label(self.right_panel, text=label, font=("Segoe UI", 9),
                 bg="#061222", fg=TEXT_MUTED).pack(anchor="w")
        tk.Entry(self.right_panel, textvariable=var, bg="#0c223a", fg=TEXT_MAIN,
                 insertbackground=ACCENT, relief="flat",
                 font=("Segoe UI", 9)).pack(fill="x", pady=(2, 10))

    def _scale(self, label, var, lo, hi, step):
        tk.Label(self.right_panel, text=label, font=("Segoe UI", 9),
                 bg="#061222", fg=TEXT_MUTED).pack(anchor="w")
        tk.Scale(self.right_panel, from_=lo, to=hi, resolution=step,
                 orient="horizontal", variable=var,
                 bg="#061222", fg=TEXT_MAIN, troughcolor="#0c223a",
                 highlightthickness=0, showvalue=True,
                 activebackground=ACCENT).pack(fill="x", pady=(2, 10))

    # ---------- DOCK ----------
    def _build_dock(self):
        dock = tk.Frame(self, bg="#061222")
        dock.place(relx=0.5, rely=1.0, y=-18, anchor="s")

        self.dock_btns = {}
        items = [
            ("🏠", "Home", lambda: self.set_view("home")),
            ("📦", "Instances", lambda: self.set_view("instances")),
            ("🛒", "Store", lambda: self.set_view("store")),
            ("👥", "Friends", lambda: self.set_view("friends")),
            ("🧥", "Wardrobe", lambda: self.set_view("wardrobe")),
            ("🌐", "Partners", lambda: self.set_view("partners")),
            ("📊", "Stats", lambda: self.set_view("stats")),
            ("⚙", "Settings", lambda: self.set_view("settings")),
        ]
        for icon, label, cmd in items:
            b = self._glass(dock, f"{icon}\n{label}", cmd,
                            width=96, height=58,
                            font=("Segoe UI", 9, "bold"),
                            style="active" if label == "Home" else "glass")
            b.pack(side="left", padx=4)
            self.dock_btns[label] = b

    def set_view(self, view):
        self._view = view
        for name, b in self.dock_btns.items():
            b.set_style("active" if name.lower() == view else "glass")
        if view in ("instances", "settings"):
            self.left_panel.place(x=22, y=84, width=250,
                                  relheight=1.0, height=-190)
            self.right_panel.place(relx=1.0, x=-22, y=84, width=280,
                                   anchor="ne", relheight=1.0, height=-190)
        else:
            self.left_panel.place_forget()
            self.right_panel.place_forget()
        self._refresh_glass()

    def open_options(self):
        self.set_view("settings" if self._view != "settings" else "home")

    # ---------- instance management ----------
    def refresh_instances(self):
        self.inst_list.delete(0, "end")
        names = list(self.cfg["instances"].keys())
        for n in names:
            self.inst_list.insert("end", n)
        if self.selected_instance in names:
            idx = names.index(self.selected_instance)
            self.inst_list.selection_set(idx)
            self.on_instance_select()
        elif names:
            self.selected_instance = names[0]
            self.inst_list.selection_set(0)
            self.on_instance_select()
        else:
            self.selected_instance = None
            self.on_instance_select()

    def new_instance(self):
        dlg = tk.Toplevel(self)
        dlg.title("New Hydro instance")
        dlg.configure(bg="#08182c")
        dlg.geometry("440x320")
        dlg.resizable(False, False)
        dlg.transient(self); dlg.grab_set()

        tk.Label(dlg, text="Create instance", font=("Segoe UI", 13, "bold"),
                 bg="#08182c", fg=TEXT_MAIN).pack(anchor="w", padx=20,
                                                 pady=(18, 4))
        tk.Label(dlg, text="Name", font=("Segoe UI", 9),
                 bg="#08182c", fg=TEXT_MUTED).pack(anchor="w", padx=20)
        name_var = tk.StringVar(value=f"Hydro-{len(self.cfg['instances'])+1}")
        tk.Entry(dlg, textvariable=name_var, bg="#04101e", fg=TEXT_MAIN,
                 insertbackground=ACCENT, relief="flat",
                 font=("Segoe UI", 10)).pack(fill="x", padx=20, pady=(4, 10))

        tk.Label(dlg, text="Minecraft version", font=("Segoe UI", 9),
                 bg="#08182c", fg=TEXT_MUTED).pack(anchor="w", padx=20)
        ver_var = tk.StringVar(value="1.21.4")
        versions = self.version_list() or [
            "1.21.4", "1.20.6", "1.20.4", "1.19.4", "1.18.2", "1.16.5"
        ]
        ttk.Combobox(dlg, textvariable=ver_var, values=versions,
                     state="readonly").pack(fill="x", padx=20, pady=(4, 10))

        tk.Label(dlg, text="Loader", font=("Segoe UI", 9),
                 bg="#08182c", fg=TEXT_MUTED).pack(anchor="w", padx=20)
        loader_var = tk.StringVar(value="Fabric")
        ttk.Combobox(dlg, textvariable=loader_var,
                     values=["Fabric", "Vanilla"],
                     state="readonly").pack(fill="x", padx=20, pady=(4, 14))

        def create():
            name = name_var.get().strip()
            if not name or name in self.cfg["instances"]:
                messagebox.showerror("Hydro", "Invalid or duplicate name.")
                return
            idir = os.path.join(INSTANCES_DIR, name)
            os.makedirs(idir, exist_ok=True)
            self.cfg["instances"][name] = {
                "version": ver_var.get(),
                "loader": loader_var.get(),
                "mods": [],
                "preset": "Balanced",
                "dir": idir,
            }
            self.selected_instance = name
            self.save_config()
            self.refresh_instances()
            dlg.destroy()
            self.set_status(f"Created instance '{name}'.", SUCCESS)

        tk.Button(dlg, text="Create", command=create, bg="#1d7fb0",
                  fg="#ffffff", activebackground="#2aa4de", relief="flat",
                  font=("Segoe UI", 10, "bold"), cursor="hand2").pack(
            fill="x", padx=20, pady=6, ipady=8)
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx()+340}+{self.winfo_rooty()+200}")

    def delete_instance(self):
        if not self.selected_instance:
            return
        if not messagebox.askyesno(
                "Hydro", f"Delete instance '{self.selected_instance}'?"):
            return
        name = self.selected_instance
        shutil.rmtree(self.cfg["instances"][name].get("dir", ""),
                      ignore_errors=True)
        del self.cfg["instances"][name]
        self.selected_instance = None
        self.save_config()
        self.refresh_instances()
        self.set_status(f"Deleted '{name}'.", WARN)

    def on_instance_select(self, event=None):
        sel = self.inst_list.curselection()
        if not sel:
            self.hero_title.config(text="No instance selected")
            self.hero_sub.config(text="Create or pick an instance.")
            return
        name = self.inst_list.get(sel[0])
        self.selected_instance = name
        self.cfg["last_instance"] = name
        inst = self.cfg["instances"][name]

        self.hero_title.config(text=name)
        self.hero_sub.config(
            text=f"{inst['loader']} {inst['version']} with "
                 f"{len(inst['mods'])} mods. Played just now.")
        self._refresh_glass()

    # ---------- auth ----------
    def start_sign_in(self):
        if self._installing:
            return
        self.signin_btn.set_state("disabled")
        self.signin_btn.set_text("Starting Microsoft sign-in…")
        self.set_status("Starting Microsoft sign-in…", ACCENT)

        def worker():
            try:
                def on_code(user_code, uri, msg):
                    self.after(0,
                               lambda: self._show_code(user_code, uri, msg))
                result = hydro_auth.full_sign_in(progress=on_code)
                self.cfg["account"] = result
                self.save_config()
                self.after(0, lambda: self._apply_signed_in(result))
            except Exception as e:
                self.after(0, lambda: self._sign_in_failed(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _show_code(self, user_code, uri, msg):
        top = tk.Toplevel(self)
        top.title("Microsoft Sign-in")
        top.configure(bg="#08182c")
        top.geometry("420x220")
        top.transient(self); top.grab_set()
        tk.Label(top, text="Sign in to Microsoft",
                 font=("Segoe UI", 13, "bold"),
                 bg="#08182c", fg=TEXT_MAIN).pack(pady=(16, 4))
        tk.Label(top, text=f"Go to:\n{uri}", font=("Segoe UI", 9),
                 bg="#08182c", fg=TEXT_SOFT).pack()
        code_lbl = tk.Label(top, text=user_code, font=("Consolas", 22, "bold"),
                            bg="#08182c", fg=ACCENT)
        code_lbl.pack(pady=10)
        tk.Label(top, text="Code copied to clipboard. Waiting for approval…",
                 font=("Segoe UI", 8), bg="#08182c", fg=TEXT_MUTED).pack()

        def copy_code():
            try:
                self.clipboard_clear()
                self.clipboard_append(user_code)
                code_lbl.config(fg=SUCCESS)
            except Exception:
                pass

        copy_code()
        code_lbl.bind("<Button-1>", lambda e: copy_code())
        self._auth_dialog = top
        self.set_status("Waiting for Microsoft sign-in…", ACCENT)

    def _apply_signed_in(self, acct):
        self.user_var.set(acct["username"])
        self.auth_status.config(
            text=f"Signed in as {acct['username']}\nUUID: {acct['uuid']}",
            fg=SUCCESS)
        self.signin_btn.set_state("normal")
        self.signin_btn.set_text("Sign out")
        self.signin_btn._command = self.sign_out
        if hasattr(self, "_auth_dialog") and \
                self._auth_dialog.winfo_exists():
            self._auth_dialog.destroy()
        self.set_status(f"Signed in as {acct['username']}.", SUCCESS)

    def _sign_in_failed(self, err):
        self.auth_status.config(text=f"Sign-in failed:\n{err}", fg=DANGER)
        self.signin_btn.set_state("normal")
        self.signin_btn.set_text("Sign in with Microsoft")
        if hasattr(self, "_auth_dialog") and \
                self._auth_dialog.winfo_exists():
            self._auth_dialog.destroy()
        self.set_status("Microsoft sign-in failed.", DANGER)

    def sign_out(self):
        self.cfg["account"] = None
        self.save_config()
        self.user_var.set("Player")
        self.auth_status.config(
            text="Not signed in.\nSign in with your Microsoft account.",
            fg=TEXT_MUTED)
        self.signin_btn.set_state("normal")
        self.signin_btn.set_text("Sign in with Microsoft")
        self.signin_btn._command = self.start_sign_in
        self.set_status("Signed out.")

    # ---------- launch ----------
    def on_launch(self):
        if self._installing:
            return
        if not self.selected_instance:
            messagebox.showinfo("Hydro", "Create or pick an instance first.")
            return
        if not self.cfg.get("account"):
            messagebox.showwarning(
                "Hydro",
                "Sign in with Microsoft first — online play needs it.")
            return
        inst = self.cfg["instances"][self.selected_instance]
        self._installing = True
        self.set_status(f"Preparing {self.selected_instance}…", ACCENT)
        self.play_btn.set_state("disabled")
        self.play_btn.set_text("⏳  LAUNCHING…")
        threading.Thread(target=self._launch_worker, args=(inst,),
                         daemon=True).start()

    def _launch_worker(self, inst):
        try:
            inst_dir = inst["dir"]
            acct = self.cfg["account"]

            def prog(path, skipped):
                base = os.path.basename(path)
                self.after(
                    0, self.set_status,
                    f"{'Cached' if skipped else 'Downloaded'}: {base}",
                    TEXT_MUTED)

            self.after(0, self.set_status, "Installing base version…", ACCENT)
            base_vj = VersionInstaller(inst_dir, inst["version"]).install(prog)

            vj = base_vj
            if inst["loader"] == "Fabric":
                self.after(0, self.set_status, "Installing Fabric loader…",
                           ACCENT)
                fabric_vj = install_fabric(inst_dir, inst["version"],
                                           "latest", prog)
                merged = json.loads(json.dumps(base_vj))
                merged["mainClass"] = fabric_vj["mainClass"]
                merged["libraries"] = (base_vj.get("libraries", []) +
                                       fabric_vj.get("libraries", []))
                merged["arguments"] = base_vj.get("arguments", {})
                vj = merged

            lib_dir = os.path.join(inst_dir, "libraries")
            natives = extract_natives(
                vj, lib_dir,
                os.path.join(inst_dir, "natives", current_platform()),
                current_platform())

            cp = []
            for lib in vj.get("libraries", []):
                a = lib.get("downloads", {}).get("artifact")
                if a:
                    p = os.path.join(lib_dir, a["path"])
                    if os.path.exists(p):
                        cp.append(p)
            cp.append(os.path.join(inst_dir, "versions", inst["version"],
                                   f"{inst['version']}.jar"))
            classpath = os.pathsep.join(cp)

            run_dir = os.path.join(inst_dir, "run")
            os.makedirs(run_dir, exist_ok=True)
            assets_dir = os.path.join(inst_dir, "assets")

            subs = {
                "auth_player_name":  acct["username"],
                "version_name":      inst["version"],
                "game_directory":    run_dir,
                "assets_root":       assets_dir,
                "assets_index_name": vj["assetIndex"]["id"],
                "version_type":      vj.get("type", "release"),
                "classpath":         classpath,
                "natives_directory": natives,
                "launcher_name":     "HydroClient",
                "launcher_version":  VERSION,
                "auth_uuid":         acct["uuid"],
                "auth_access_token": acct["access_token"],
                "auth_session":      acct["access_token"],
                "user_type":         "msa",
                "user_properties":   "{}",
            }

            def sub(s):
                for k, v in subs.items():
                    s = s.replace("${" + k + "}", str(v))
                return s

            def expand(entry):
                if isinstance(entry, str):
                    return [sub(entry)]
                if isinstance(entry, dict):
                    val = entry.get("value", [])
                    if isinstance(val, str):
                        val = [val]
                    return [sub(x) for x in val]
                return []

            jvm_args = []
            for a in vj.get("arguments", {}).get("jvm", []):
                jvm_args += expand(a)
            game_args = []
            for a in vj.get("arguments", {}).get("game", []):
                game_args += expand(a)

            mem = int(self.mem_var.get())
            base_jvm = [f"-Xmx{mem}M", f"-Xms{mem//2}M",
                        "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled",
                        "-XX:MaxGCPauseMillis=200"]

            cmd = ([self.java_var.get()] + base_jvm +
                   jvm_args + [vj["mainClass"]] + game_args)

            self.after(0, self.set_status, "Starting Minecraft…", ACCENT)
            proc = subprocess.Popen(
                cmd, cwd=run_dir,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1)
            self.after(0, self.set_status,
                       f"Game running (PID {proc.pid}).", SUCCESS)
            for line in proc.stdout:
                print(line, end="")
            rc = proc.wait()
            self.after(0, self.set_status,
                       f"Game exited (code {rc}).",
                       SUCCESS if rc == 0 else DANGER)
        except Exception as e:
            self.after(0, self.set_status, f"Launch error: {e}", DANGER)
        finally:
            self._installing = False
            self.after(0, lambda: (
                self.play_btn.set_state("normal"),
                self.play_btn.set_text("▶   PLAY"),
            ))

    # ---------- manifest ----------
    def fetch_manifest_async(self):
        threading.Thread(target=self._fetch_manifest, daemon=True).start()

    def _fetch_manifest(self):
        try:
            from hydro_versions import MANIFEST_URL, fetch_json
            self.manifest = fetch_json(MANIFEST_URL)
            self.after(0, self.set_status,
                       f"Version manifest loaded "
                       f"({len(self.manifest['versions'])} versions).",
                       SUCCESS)
        except Exception as e:
            self.after(0, self.set_status,
                       f"Manifest fetch failed: {e}", WARN)

    def version_list(self):
        if not self.manifest:
            return None
        return [v["id"] for v in self.manifest["versions"]
                if v["type"] == "release"][:40]

    # ---------- helpers ----------
    def on_save(self):
        self.cfg["username"] = self.user_var.get().strip() or "Player"
        self.cfg["memory_mb"] = int(self.mem_var.get())
        self.cfg["java_path"] = self.java_var.get()
        self.save_config()
        self.set_status("Settings saved.", SUCCESS)

    def set_status(self, msg, color=TEXT_MUTED):
        self.status_var.set(msg)
        self.status_label.configure(fg=color)


if __name__ == "__main__":
    app = HydroLauncher()
    app.mainloop()
