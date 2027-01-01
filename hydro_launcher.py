# hydro_launcher.py
# Hydro Client — Frostium-style Minecraft: Java Edition launcher
# Animated waterfall background, glass buttons, centered Play button,
# working Microsoft device-code sign-in.
#
# Requires: pip install pillow
# Also needs: hydro_versions.py, hydro_auth.py in the same folder.

import os, sys, json, math, random, threading, subprocess, shutil
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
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

# ---- palette (deep water) ----
BG_TOP     = (8, 20, 40)       # deep navy at top
BG_BOTTOM  = (3, 10, 24)       # almost black at bottom
WATER_HI   = (120, 210, 255)   # waterfall highlight
WATER_MID  = (40, 140, 210)    # waterfall mid
WATER_LO   = (12, 60, 110)     # waterfall shadow
GLASS_TINT = (180, 220, 255)   # glass button tint
GLASS_EDGE = (230, 245, 255)   # glass button edge highlight
TEXT_MAIN  = "#eaf6ff"
TEXT_MUTED = "#8fb4d6"
ACCENT     = "#22d3ee"
SUCCESS    = "#34d399"
DANGER     = "#f87171"
WARN       = "#fbbf24"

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
#  GLASS BUTTON (anti-aliased, alpha-blended rounded rect)
# ============================================================
class GlassButton(tk.Label):
    """
    A glass-looking button rendered on a Pillow image and shown via a Label.
    Supports hover, press, disabled states. No jagged edges — drawn at 4x
    supersampling then downscaled.
    """
    def __init__(self, parent, text, command, width=200, height=52,
                 font=("Segoe UI", 12, "bold"), accent=False, **kw):
        super().__init__(parent, bg="#000000", bd=0, highlightthickness=0,
                         **kw)
        self._text = text
        self._command = command
        self._w = width
        self._h = height
        self._font = font
        self._accent = accent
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
        self._state = state
        self._render()

    def set_text(self, text):
        self._text = text
        self._render()

    def _render(self):
        S = 4  # supersample
        W, H = self._w * S, self._h * S
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        radius = H // 2  # pill

        # base tint depends on state
        if self._accent:
            base_a = 180 if self._hover else 150
            base_col = (34, 211, 238, base_a)
            edge_col = (220, 250, 255, 230)
        else:
            base_a = 120 if self._hover else 90
            base_col = (*GLASS_TINT, base_a)
            edge_col = (*GLASS_EDGE, 200 if self._hover else 150)
        if self._pressed:
            base_col = (*base_col[:3], min(255, base_col[3] + 40))
        if self._state != "normal":
            base_col = (150, 170, 190, 60)
            edge_col = (150, 170, 190, 100)

        # soft outer glow
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.rounded_rectangle([S*2, S*2, W-S*2, H-S*2], radius,
                             fill=(120, 200, 255, 40))
        glow = glow.filter(ImageFilter.GaussianBlur(S*3))
        img = Image.alpha_composite(img, glow)
        d = ImageDraw.Draw(img)

        # body
        d.rounded_rectangle([S, S, W-S, H-S], radius, fill=base_col)

        # top highlight
        hi = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hi)
        hd.rounded_rectangle([S*2, S*2, W-S*2, H//2], radius,
                             fill=(255, 255, 255, 45))
        hi = hi.filter(ImageFilter.GaussianBlur(S*2))
        img = Image.alpha_composite(img, hi)
        d = ImageDraw.Draw(img)

        # edge
        d.rounded_rectangle([S, S, W-S, H-S], radius,
                            outline=edge_col, width=max(1, S//2))

        img = img.resize((self._w, self._h), Image.LANCZOS)
        self._img = ImageTk.PhotoImage(img)
        self.configure(image=self._img, bg=BG_BOTTOM and "#06101e")
        # text drawn by tk so font rendering is crisp
        self.configure(text=self._text, compound="center",
                       fg=("#04121f" if self._accent else TEXT_MAIN),
                       font=self._font)


# ============================================================
#  WATERFALL BACKGROUND
# ============================================================
class Waterfall(tk.Canvas):
    """
    Smooth animated waterfall: layered translucent columns of falling water
    with mist and drifting spray. Drawn to a Pillow image each frame and
    shown via ImageTk, so edges are anti-aliased (no pixelation).
    """
    def __init__(self, parent, **kw):
        super().__init__(parent, bd=0, highlightthickness=0, **kw)
        self.w = 1; self.h = 1
        self.t = 0.0
        self._img = None
        self._photo = None
        self._running = True
        self._particles = []      # water streaks
        self._mist = []           # soft mist blobs
        self.bind("<Configure>", self._on_resize)
        self.after(50, self._tick)

    def _on_resize(self, e):
        self.w, self.h = e.width, e.height
        self._init_particles()

    def _init_particles(self):
        n = max(40, self.w // 12)
        self._particles = [self._new_streak(random_y=True) for _ in range(n)]
        self._mist = [
            {"x": random.uniform(0, self.w),
             "y": random.uniform(self.h*0.55, self.h*1.05),
             "r": random.uniform(50, 140),
             "a": random.uniform(20, 55),
             "dx": random.uniform(-8, 8),
             "dy": random.uniform(10, 24)}
            for _ in range(14)
        ]

    def _new_streak(self, random_y=False):
        return {
            "x": random.uniform(0, max(1, self.w)),
            "y": random.uniform(-self.h, 0) if not random_y
                 else random.uniform(0, self.h),
            "len": random.uniform(18, 70),
            "speed": random.uniform(260, 620),
            "width": random.uniform(1.0, 3.5),
            "alpha": random.uniform(40, 130),
        }

    def _tick(self):
        if not self._running:
            return
        self.t += 0.016
        self._draw()
        self.after(16, self._tick)

    def _draw(self):
        if self.w < 2 or self.h < 2:
            return
        W, H = self.w, self.h

        # --- vertical gradient (deep water -> black) ---
        grad = Image.new("RGB", (1, H))
        gpx = grad.load()
        for y in range(H):
            t = y / max(1, H - 1)
            r = int(BG_TOP[0]*(1-t) + BG_BOTTOM[0]*t)
            g = int(BG_TOP[1]*(1-t) + BG_BOTTOM[1]*t)
            b = int(BG_TOP[2]*(1-t) + BG_BOTTOM[2]*t)
            gpx[0, y] = (r, g, b)
        img = grad.resize((W, H)).convert("RGBA")

        # --- waterfall column (soft vertical band in center) ---
        col = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(col)
        cx = W // 2
        band_w = max(120, int(W * 0.42))
        # shimmering width
        shimmer = 6 * math.sin(self.t * 1.3)
        half = int(band_w / 2 + shimmer)
        for i in range(half, 0, -8):
            a = int(18 * (1 - i / half))
            cd.rectangle([cx - i, 0, cx + i, H],
                         fill=(*WATER_MID, a))
        col = col.filter(ImageFilter.GaussianBlur(24))
        img = Image.alpha_composite(img, col)

        # --- falling streaks ---
        streak_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(streak_layer)
        dt = 0.016
        for p in self._particles:
            p["y"] += p["speed"] * dt
            p["x"] += math.sin(self.t*2 + p["y"]*0.01) * 6 * dt
            if p["y"] > H + p["len"]:
                p.update(self._new_streak(random_y=False))
            x0 = p["x"]; y0 = p["y"]; y1 = p["y"] + p["len"]
            # color gets brighter toward center, fades at top
            edge = 1 - min(1, abs(x0 - cx) / max(1, half))
            a = int(p["alpha"] * (0.5 + 0.5*edge))
            c = WATER_HI if edge > 0.5 else WATER_MID
            sd.line([x0, y0, x0, y1], fill=(*c, a), width=max(1, int(p["width"])))
        streak_layer = streak_layer.filter(ImageFilter.GaussianBlur(0.8))
        img = Image.alpha_composite(img, streak_layer)

        # --- mist at bottom ---
        mist_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        md = ImageDraw.Draw(mist_layer)
        for m in self._mist:
            m["x"] += m["dx"] * dt
            m["y"] += m["dy"] * dt
            if m["y"] - m["r"] > H:
                m["y"] = H + m["r"] * 0.4
                m["x"] = random.uniform(0, W)
            if m["x"] < -m["r"] or m["x"] > W + m["r"]:
                m["x"] = random.uniform(0, W)
            md.ellipse([m["x"]-m["r"], m["y"]-m["r"]*0.5,
                        m["x"]+m["r"], m["y"]+m["r"]*0.5],
                       fill=(210, 240, 255, int(m["a"])))
        mist_layer = mist_layer.filter(ImageFilter.GaussianBlur(28))
        img = Image.alpha_composite(img, mist_layer)

        self._photo = ImageTk.PhotoImage(img)
        self.delete("all")
        self.create_image(0, 0, image=self._photo, anchor="nw")


# ============================================================
#  MAIN LAUNCHER WINDOW
# ============================================================
class HydroLauncher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} — {VERSION}")
        self.geometry("1100x720")
        self.minsize(960, 640)
        self.configure(bg="#06101e")

        self.cfg = self.load_config()
        self.selected_instance = self.cfg.get("last_instance")
        self.manifest = None
        self._installing = False

        os.makedirs(INSTANCES_DIR, exist_ok=True)

        # background canvas fills the whole window
        self.bg = Waterfall(self)
        self.bg.place(x=0, y=0, relwidth=1, relheight=1)

        self._build_overlay()
        self.refresh_instances()
        self.fetch_manifest_async()

        if self.cfg.get("account"):
            self.user_var.set(self.cfg["account"]["username"])
            self._show_signed_in(self.cfg["account"])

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

    # ---------- overlay UI (on top of waterfall) ----------
    def _build_overlay(self):
        # top bar: logo left, version right
        top = tk.Frame(self, bg="#06101e")
        top.place(x=24, y=18, relwidth=1.0, width=-48, height=46)

        tk.Label(top, text="💧", font=("Segoe UI Emoji", 22),
                 bg="#06101e", fg=ACCENT).pack(side="left")
        tb = tk.Frame(top, bg="#06101e"); tb.pack(side="left", padx=(8, 0))
        tk.Label(tb, text="HYDRO", font=("Segoe UI", 16, "bold"),
                 bg="#06101e", fg=TEXT_MAIN).pack(anchor="w")
        tk.Label(tb, text="CLIENT", font=("Segoe UI", 9, "bold"),
                 bg="#06101e", fg=ACCENT).pack(anchor="w")

        tk.Label(top, text=VERSION, font=("Segoe UI", 9),
                 bg="#06101e", fg=TEXT_MUTED).pack(side="right", anchor="s",
                                                    pady=8)

        # ---- CENTER column: instance + PLAY ----
        self.center = tk.Frame(self, bg="#06101e")
        self.center.place(relx=0.5, rely=0.5, anchor="center")

        self.big_title = tk.Label(self.center, text="No instance selected",
                                  font=("Segoe UI", 26, "bold"),
                                  bg="#06101e", fg=TEXT_MAIN)
        self.big_title.pack(pady=(0, 4))
        self.subtitle = tk.Label(self.center, text="Create or pick an instance.",
                                 font=("Segoe UI", 11),
                                 bg="#06101e", fg=TEXT_MUTED)
        self.subtitle.pack(pady=(0, 26))

        # PLAY button — dead center, glass + accent
        self.play_btn = GlassButton(
            self.center, "▶   PLAY", self.on_launch,
            width=280, height=72, font=("Segoe UI", 18, "bold"),
            accent=True)
        self.play_btn.pack()

        # status under Play
        self.status_var = tk.StringVar(value="Ready.")
        self.status_label = tk.Label(self.center, textvariable=self.status_var,
                                     font=("Segoe UI", 9),
                                     bg="#06101e", fg=TEXT_MUTED)
        self.status_label.pack(pady=(16, 0))

        # ---- LEFT panel: instances ----
        self.left = tk.Frame(self, bg="#06101e")
        self.left.place(x=24, y=86, width=250, relheight=1.0, height=-180)

        tk.Label(self.left, text="INSTANCES", font=("Segoe UI", 10, "bold"),
                 bg="#06101e", fg=ACCENT).pack(anchor="w", pady=(0, 2))
        tk.Label(self.left, text="Pick up where you left off.",
                 font=("Segoe UI", 8), bg="#06101e", fg=TEXT_MUTED).pack(
            anchor="w", pady=(0, 8))

        self.inst_list = tk.Listbox(
            self.left, bg="#0a1a30", fg=TEXT_MAIN,
            selectbackground=ACCENT, selectforeground="#04121f",
            relief="flat", font=("Segoe UI", 10),
            activestyle="none", highlightthickness=0, borderwidth=0)
        self.inst_list.pack(fill="both", expand=True, pady=(0, 8))
        self.inst_list.bind("<<ListboxSelect>>", self.on_instance_select)

        btns = tk.Frame(self.left, bg="#06101e")
        btns.pack(fill="x")
        GlassButton(btns, "＋ New", self.new_instance,
                    width=118, height=38,
                    font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        GlassButton(btns, "✕ Delete", self.delete_instance,
                    width=118, height=38,
                    font=("Segoe UI", 9, "bold")).pack(side="left")

        # ---- RIGHT panel: settings + auth ----
        self.right = tk.Frame(self, bg="#06101e")
        self.right.place(relx=1.0, x=-24, y=86, width=280,
                         anchor="ne", relheight=1.0, height=-180)

        tk.Label(self.right, text="SETTINGS", font=("Segoe UI", 10, "bold"),
                 bg="#06101e", fg=ACCENT).pack(anchor="w", pady=(0, 10))

        self.user_var = tk.StringVar(value=self.cfg["username"])
        self._field("Username", self.user_var)

        self.mem_var = tk.IntVar(value=self.cfg["memory_mb"])
        self._scale("Memory (MB)", self.mem_var, 512, 16384, 256)

        self.java_var = tk.StringVar(value=self.cfg["java_path"])
        self._field("Java path", self.java_var)

        GlassButton(self.right, "Save settings", self.on_save,
                    width=280, height=40,
                    font=("Segoe UI", 9, "bold")).pack(pady=(6, 14))

        tk.Frame(self.right, bg="#1b3a5c", height=1).pack(fill="x", pady=6)

        tk.Label(self.right, text="MICROSOFT ACCOUNT",
                 font=("Segoe UI", 10, "bold"),
                 bg="#06101e", fg=ACCENT).pack(anchor="w", pady=(6, 4))
        self.auth_status = tk.Label(
            self.right,
            text="Not signed in.\nYou need to own Minecraft: Java Edition.",
            font=("Segoe UI", 8), bg="#06101e", fg=TEXT_MUTED,
            justify="left")
        self.auth_status.pack(anchor="w", pady=(0, 8))
        self.signin_btn = GlassButton(
            self.right, "Sign in with Microsoft", self.start_sign_in,
            width=280, height=44, font=("Segoe UI", 10, "bold"))
        self.signin_btn.pack()

    def _field(self, label, var):
        tk.Label(self.right, text=label, font=("Segoe UI", 9),
                 bg="#06101e", fg=TEXT_MUTED).pack(anchor="w")
        tk.Entry(self.right, textvariable=var, bg="#0a1a30", fg=TEXT_MAIN,
                 insertbackground=ACCENT, relief="flat",
                 font=("Segoe UI", 9)).pack(fill="x", pady=(2, 10))

    def _scale(self, label, var, lo, hi, step):
        tk.Label(self.right, text=label, font=("Segoe UI", 9),
                 bg="#06101e", fg=TEXT_MUTED).pack(anchor="w")
        tk.Scale(self.right, from_=lo, to=hi, resolution=step,
                 orient="horizontal", variable=var,
                 bg="#06101e", fg=TEXT_MAIN, troughcolor="#0a1a30",
                 highlightthickness=0, showvalue=True,
                 activebackground=ACCENT).pack(fill="x", pady=(2, 10))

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
        dlg.configure(bg="#0a1a30")
        dlg.geometry("420x300")
        dlg.resizable(False, False)
        dlg.transient(self); dlg.grab_set()

        tk.Label(dlg, text="Create instance", font=("Segoe UI", 13, "bold"),
                 bg="#0a1a30", fg=TEXT_MAIN).pack(anchor="w", padx=20,
                                                 pady=(18, 4))
        tk.Label(dlg, text="Name", font=("Segoe UI", 9),
                 bg="#0a1a30", fg=TEXT_MUTED).pack(anchor="w", padx=20)
        name_var = tk.StringVar(value=f"Hydro-{len(self.cfg['instances'])+1}")
        tk.Entry(dlg, textvariable=name_var, bg="#06101e", fg=TEXT_MAIN,
                 insertbackground=ACCENT, relief="flat",
                 font=("Segoe UI", 10)).pack(fill="x", padx=20, pady=(4, 10))

        tk.Label(dlg, text="Minecraft version", font=("Segoe UI", 9),
                 bg="#0a1a30", fg=TEXT_MUTED).pack(anchor="w", padx=20)
        ver_var = tk.StringVar(value="1.21.4")
        versions = self.version_list() or [
            "1.21.4", "1.20.6", "1.20.4", "1.19.4", "1.18.2", "1.16.5"
        ]
        ttk.Combobox(dlg, textvariable=ver_var, values=versions,
                     state="readonly").pack(fill="x", padx=20, pady=(4, 10))

        tk.Label(dlg, text="Loader", font=("Segoe UI", 9),
                 bg="#0a1a30", fg=TEXT_MUTED).pack(anchor="w", padx=20)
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

        GlassButton(dlg, "Create", create, width=380, height=44,
                    font=("Segoe UI", 10, "bold")).pack(padx=20, pady=6)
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
            self.big_title.config(text="No instance selected")
            self.subtitle.config(text="Create or pick an instance.")
            return
        name = self.inst_list.get(sel[0])
        self.selected_instance = name
        self.cfg["last_instance"] = name
        inst = self.cfg["instances"][name]
        self.big_title.config(text=name)
        self.subtitle.config(
            text=f"{inst['loader']}  •  {inst['version']}  •  "
                 f"{len(inst['mods'])} mods  •  preset {inst['preset']}")
        self.preset_var.set(inst.get("preset", "Balanced"))

    # ---------- auth ----------
    def start_sign_in(self):
        if self._installing:
            return
        self.signin_btn.set_state("disabled")
        self.set_status("Starting Microsoft sign-in…", ACCENT)

        def worker():
            try:
                def on_code(user_code, uri, msg):
                    self.after(0, lambda: self._show_code(user_code, uri, msg))
                result = hydro_auth.full_sign_in(progress=on_code)
                self.cfg["account"] = result
                self.save_config()
                self.after(0, lambda: self._show_signed_in(result))
            except Exception as e:
                self.after(0, lambda: self._sign_in_failed(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _show_code(self, code, uri, msg):
        self.auth_status.config(
            text=f"Go to {uri}\nEnter code: {code}\nWaiting for sign-in…",
            fg=ACCENT)
        self.set_status("Waiting for Microsoft sign-in…", ACCENT)
        try:
            self.clipboard_clear(); self.clipboard_append(code)
        except Exception:
            pass

    def _show_signed_in(self, acct):
        self.user_var.set(acct["username"])
        self.auth_status.config(
            text=f"Signed in as {acct['username']}\nUUID: {acct['uuid']}",
            fg=SUCCESS)
        self.signin_btn.set_state("normal")
        self.signin_btn.set_text("Sign out")
        self.signin_btn._command = self.sign_out
        self.set_status(f"Signed in as {acct['username']}.", SUCCESS)

    def _sign_in_failed(self, err):
        self.auth_status.config(text=f"Sign-in failed:\n{err}", fg=DANGER)
        self.signin_btn.set_state("normal")
        self.set_status("Microsoft sign-in failed.", DANGER)

    def sign_out(self):
        self.cfg["account"] = None
        self.save_config()
        self.user_var.set("Player")
        self.auth_status.config(
            text="Not signed in.\nYou need to own Minecraft: Java Edition.",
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
            messagebox.showinfo("Hydro", "Create an instance first.")
            return
        if not self.cfg.get("account"):
            messagebox.showwarning(
                "Hydro", "Sign in with Microsoft first — online play needs it.")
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
                self.after(0, self.set_status,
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
            preset = self.preset_var.get() if hasattr(self, "preset_var") \
                     else "Balanced"
            base_jvm = [f"-Xmx{mem}M", f"-Xms{mem//2}M",
                        "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled",
                        "-XX:MaxGCPauseMillis=200"]
            if preset == "Ultra":
                base_jvm += ["-XX:+UseZGC"]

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
                       f"({len(self.manifest['versions'])} versions).", SUCCESS)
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
