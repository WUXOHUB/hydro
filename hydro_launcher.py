# hydro_launcher.py
# Hydro Client — Frostium-style Minecraft: Java Edition launcher.
# Requires: hydro_versions.py, hydro_auth.py in the same folder.

import os, sys, json, threading, subprocess, shutil
import tkinter as tk
from tkinter import ttk, messagebox

from hydro_versions import (
    VersionInstaller, install_fabric, extract_natives, current_platform,
)
import hydro_auth

APP_NAME      = "Hydro Client"
VERSION       = "1.0.0-openbeta"
CONFIG_FILE   = "hydro_config.json"
BASE_DIR      = os.path.join(os.path.expanduser("~"), ".hydroclient")
INSTANCES_DIR = os.path.join(BASE_DIR, "instances")

# Frostium-like palette
BG       = "#0b1220"
PANEL    = "#111a2e"
PANEL2   = "#16233d"
ACCENT   = "#22d3ee"
ACCENT2  = "#0ea5e9"
TEXT     = "#e6f1ff"
MUTED    = "#7c8db5"
SUCCESS  = "#34d399"
DANGER   = "#f87171"
WARN     = "#fbbf24"

DEFAULT_CONFIG = {
    "java_path": "java",
    "username": "Player",
    "memory_mb": 2048,
    "last_instance": None,
    "instances": {},
    "fps_preset": "Balanced",
    "account": None,        # {username, uuid, access_token, refresh_token}
}


class HydroLauncher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} — {VERSION}")
        self.geometry("1000x660")
        self.minsize(940, 620)
        self.configure(bg=BG)

        self.cfg = self.load_config()
        self.selected_instance = self.cfg.get("last_instance")
        self.manifest = None
        self._installing = False

        os.makedirs(INSTANCES_DIR, exist_ok=True)
        self.build_ui()
        self.refresh_instances()
        self.fetch_manifest_async()

        if self.cfg.get("account"):
            self.user_var.set(self.cfg["account"]["username"])
            self.set_status(f"Signed in as {self.cfg['account']['username']}.",
                            SUCCESS)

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

    # ---------- UI ----------
    def build_ui(self):
        header = tk.Frame(self, bg=BG, height=84)
        header.pack(fill="x", padx=22, pady=(16, 6))
        tk.Label(header, text="💧", font=("Segoe UI Emoji", 32),
                 bg=BG, fg=ACCENT).pack(side="left")
        tb = tk.Frame(header, bg=BG); tb.pack(side="left", padx=(10, 0))
        tk.Label(tb, text="HYDRO", font=("Segoe UI", 24, "bold"),
                 bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(tb, text="CLIENT", font=("Segoe UI", 11, "bold"),
                 bg=BG, fg=ACCENT).pack(anchor="w")
        tk.Label(header, text=VERSION, font=("Segoe UI", 9),
                 bg=BG, fg=MUTED).pack(side="right", anchor="s", pady=10)
        tk.Frame(self, bg=PANEL2, height=1).pack(fill="x", padx=22)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=14)

        left = tk.Frame(body, bg=PANEL, highlightbackground=PANEL2,
                        highlightthickness=1, width=270)
        left.pack(side="left", fill="y", padx=(0, 8))
        left.pack_propagate(False)
        self.build_left(left)

        center = tk.Frame(body, bg=PANEL, highlightbackground=PANEL2,
                          highlightthickness=1)
        center.pack(side="left", fill="both", expand=True, padx=8)
        self.build_center(center)

        right = tk.Frame(body, bg=PANEL, highlightbackground=PANEL2,
                         highlightthickness=1, width=300)
        right.pack(side="right", fill="y", padx=(8, 0))
        right.pack_propagate(False)
        self.build_right(right)

        self.status_var = tk.StringVar(value="Ready.")
        status = tk.Frame(self, bg=PANEL, height=30)
        status.pack(fill="x", side="bottom")
        self.status_label = tk.Label(status, textvariable=self.status_var,
                                     bg=PANEL, fg=MUTED,
                                     font=("Segoe UI", 9), anchor="w")
        self.status_label.pack(fill="x", padx=22, pady=6)

    # ========== LEFT ==========
    def build_left(self, parent):
        tk.Label(parent, text="INSTANCES", font=("Segoe UI", 10, "bold"),
                 bg=PANEL, fg=ACCENT).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(parent, text="Pick up where you left off.",
                 font=("Segoe UI", 8), bg=PANEL, fg=MUTED).pack(
            anchor="w", padx=16, pady=(0, 8))

        self.inst_list = tk.Listbox(
            parent, bg="#0a1526", fg=TEXT, selectbackground=ACCENT2,
            selectforeground="#04121f", relief="flat",
            font=("Segoe UI", 10), activestyle="none", highlightthickness=0,
            borderwidth=0)
        self.inst_list.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.inst_list.bind("<<ListboxSelect>>", self.on_instance_select)

        btns = tk.Frame(parent, bg=PANEL)
        btns.pack(fill="x", padx=12, pady=(0, 14))
        self.mkbtn(btns, "＋ New", self.new_instance).pack(
            side="left", expand=True, fill="x", padx=(0, 4))
        self.mkbtn(btns, "✕ Delete", self.delete_instance,
                   danger=True).pack(side="left", expand=True, fill="x")

    def mkbtn(self, parent, text, cmd, danger=False):
        bg = "#3b1420" if danger else PANEL2
        fg = DANGER if danger else TEXT
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                         activebackground=ACCENT2, activeforeground="#04121f",
                         relief="flat", bd=0, cursor="hand2",
                         font=("Segoe UI", 9, "bold"), padx=8, pady=6)

    # ========== CENTER ==========
    def build_center(self, parent):
        self.big_title = tk.Label(parent, text="No instance selected",
                                  font=("Segoe UI", 20, "bold"),
                                  bg=PANEL, fg=TEXT)
        self.big_title.pack(anchor="w", padx=22, pady=(20, 2))
        self.subtitle = tk.Label(parent, text="Create or pick an instance.",
                                 font=("Segoe UI", 10),
                                 bg=PANEL, fg=MUTED)
        self.subtitle.pack(anchor="w", padx=22, pady=(0, 16))

        self.launch_btn = tk.Button(
            parent, text="▶  PLAY", font=("Segoe UI", 15, "bold"),
            bg=ACCENT, fg="#04121f", activebackground=ACCENT2,
            activeforeground="#04121f", relief="flat", bd=0,
            cursor="hand2", command=self.on_launch)
        self.launch_btn.pack(fill="x", padx=22, pady=(0, 16), ipady=12)

        tk.Label(parent, text="FPS Booster preset",
                 font=("Segoe UI", 9, "bold"), bg=PANEL, fg=MUTED).pack(
            anchor="w", padx=22)
        preset_row = tk.Frame(parent, bg=PANEL)
        preset_row.pack(fill="x", padx=22, pady=(6, 14))
        self.preset_var = tk.StringVar(value=self.cfg["fps_preset"])
        for label in ("Off", "Balanced", "Ultra", "Auto"):
            tk.Radiobutton(
                preset_row, text=label, variable=self.preset_var, value=label,
                bg=PANEL, fg=TEXT, selectcolor="#0a1526",
                activebackground=PANEL, activeforeground=ACCENT,
                font=("Segoe UI", 9), highlightthickness=0
            ).pack(side="left", padx=(0, 14))

        tk.Label(parent, text="MODS", font=("Segoe UI", 9, "bold"),
                 bg=PANEL, fg=MUTED).pack(anchor="w", padx=22, pady=(4, 4))
        self.mods_frame = tk.Frame(parent, bg=PANEL)
        self.mods_frame.pack(fill="both", expand=True, padx=22, pady=(0, 10))
        tk.Label(self.mods_frame,
                 text="Select an instance to manage its mods.",
                 font=("Segoe UI", 9), bg=PANEL, fg=MUTED).pack(anchor="w")

    # ========== RIGHT ==========
    def build_right(self, parent):
        tk.Label(parent, text="SETTINGS", font=("Segoe UI", 10, "bold"),
                 bg=PANEL, fg=ACCENT).pack(anchor="w", padx=18, pady=(14, 10))

        tk.Label(parent, text="Username", font=("Segoe UI", 9),
                 bg=PANEL, fg=MUTED).pack(anchor="w", padx=18)
        self.user_var = tk.StringVar(value=self.cfg["username"])
        tk.Entry(parent, textvariable=self.user_var, bg="#0a1526",
                 fg=TEXT, insertbackground=ACCENT, relief="flat",
                 font=("Segoe UI", 9)).pack(fill="x", padx=18, pady=(4, 12))

        tk.Label(parent, text="Memory (MB)", font=("Segoe UI", 9),
                 bg=PANEL, fg=MUTED).pack(anchor="w", padx=18)
        self.mem_var = tk.IntVar(value=self.cfg["memory_mb"])
        tk.Scale(parent, from_=512, to=16384, resolution=256,
                 orient="horizontal", variable=self.mem_var,
                 bg=PANEL, fg=TEXT, troughcolor="#0a1526",
                 highlightthickness=0, showvalue=True,
                 activebackground=ACCENT).pack(fill="x", padx=18, pady=(2, 12))

        tk.Label(parent, text="Java path", font=("Segoe UI", 9),
                 bg=PANEL, fg=MUTED).pack(anchor="w", padx=18)
        self.java_var = tk.StringVar(value=self.cfg["java_path"])
        tk.Entry(parent, textvariable=self.java_var, bg="#0a1526",
                 fg=TEXT, insertbackground=ACCENT, relief="flat",
                 font=("Segoe UI", 9)).pack(fill="x", padx=18, pady=(4, 12))

        self.mkbtn(parent, "Save settings", self.on_save).pack(
            fill="x", padx=18, pady=(4, 10))

        tk.Frame(parent, bg=PANEL2, height=1).pack(fill="x", padx=18, pady=10)

        tk.Label(parent, text="MICROSOFT ACCOUNT",
                 font=("Segoe UI", 9, "bold"), bg=PANEL, fg=MUTED).pack(
            anchor="w", padx=18)
        self.auth_status = tk.Label(
            parent,
            text=("Not signed in.\nYou need to own Minecraft: Java Edition."),
            font=("Segoe UI", 8), bg=PANEL, fg=MUTED, justify="left")
        self.auth_status.pack(anchor="w", padx=18, pady=(2, 8))
        self.signin_btn = self.mkbtn(
            parent, "Sign in with Microsoft", self.start_sign_in)
        self.signin_btn.pack(fill="x", padx=18, pady=(0, 14))

    # ========== instance management ==========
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
        dlg.configure(bg=BG)
        dlg.geometry("440x300")
        dlg.resizable(False, False)
        dlg.transient(self); dlg.grab_set()

        tk.Label(dlg, text="Create instance", font=("Segoe UI", 13, "bold"),
                 bg=BG, fg=TEXT).pack(anchor="w", padx=20, pady=(18, 4))
        tk.Label(dlg, text="Name", font=("Segoe UI", 9),
                 bg=BG, fg=MUTED).pack(anchor="w", padx=20)
        name_var = tk.StringVar(value=f"Hydro-{len(self.cfg['instances'])+1}")
        tk.Entry(dlg, textvariable=name_var, bg="#0a1526", fg=TEXT,
                 insertbackground=ACCENT, relief="flat",
                 font=("Segoe UI", 10)).pack(fill="x", padx=20, pady=(4, 10))

        tk.Label(dlg, text="Minecraft version", font=("Segoe UI", 9),
                 bg=BG, fg=MUTED).pack(anchor="w", padx=20)
        ver_var = tk.StringVar(value="1.21.4")
        versions = self.version_list() or [
            "1.21.4", "1.20.6", "1.20.4", "1.19.4", "1.18.2", "1.16.5"
        ]
        ttk.Combobox(dlg, textvariable=ver_var, values=versions,
                     state="readonly").pack(fill="x", padx=20, pady=(4, 10))

        tk.Label(dlg, text="Loader", font=("Segoe UI", 9),
                 bg=BG, fg=MUTED).pack(anchor="w", padx=20)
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

        self.mkbtn(dlg, "Create", create).pack(fill="x", padx=20)
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx()+260}+{self.winfo_rooty()+160}")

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
        self.render_mods()

    # ========== mods ==========
    def render_mods(self):
        for w in self.mods_frame.winfo_children():
            w.destroy()
        if not self.selected_instance:
            tk.Label(self.mods_frame,
                     text="Select an instance to manage its mods.",
                     font=("Segoe UI", 9), bg=PANEL, fg=MUTED).pack(anchor="w")
            return
        inst = self.cfg["instances"][self.selected_instance]
        if not inst["mods"]:
            tk.Label(self.mods_frame,
                     text="No mods yet. Hydro ships with performance mods\n"
                          "like Sodium, Lithium, FerriteCore, Iris.",
                     font=("Segoe UI", 9), bg=PANEL, fg=MUTED,
                     justify="left").pack(anchor="w")
            self.mkbtn(self.mods_frame, "＋ Add default performance mods",
                       self.add_default_mods).pack(anchor="w", pady=(8, 0))
            return
        for m in inst["mods"]:
            row = tk.Frame(self.mods_frame, bg=PANEL)
            row.pack(fill="x", pady=2)
            var = tk.BooleanVar(value=m.get("enabled", True))
            def toggle(m=m, var=var):
                m["enabled"] = var.get()
                self.save_config()
            tk.Checkbutton(row, text=m["name"], variable=var,
                           command=toggle, bg=PANEL, fg=TEXT,
                           selectcolor="#0a1526", activebackground=PANEL,
                           activeforeground=ACCENT,
                           highlightthickness=0, font=("Segoe UI", 9)).pack(
                side="left")

    def add_default_mods(self):
        if not self.selected_instance:
            return
        self.cfg["instances"][self.selected_instance]["mods"] = [
            {"name": "Sodium", "enabled": True},
            {"name": "Lithium", "enabled": True},
            {"name": "FerriteCore", "enabled": True},
            {"name": "ImmediatelyFast", "enabled": True},
            {"name": "EntityCulling", "enabled": True},
            {"name": "Dynamic FPS", "enabled": True},
            {"name": "Iris (shaders)", "enabled": False},
        ]
        self.save_config()
        self.render_mods()
        self.on_instance_select()
        self.set_status("Added default performance mods.", SUCCESS)

    # ========== auth ==========
    def start_sign_in(self):
        if self._installing:
            return
        self.signin_btn.configure(state="disabled")
        self.set_status("Starting Microsoft sign-in…", ACCENT)

        def worker():
            try:
                def on_code(user_code, uri, msg):
                    self.after(0, lambda: self._show_code(user_code, uri, msg))
                result = hydro_auth.full_sign_in(progress=on_code)
                self.cfg["account"] = result
                self.save_config()
                self.after(0, lambda: self._signed_in(result))
            except Exception as e:
                self.after(0, lambda: self._sign_in_failed(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _show_code(self, code, uri, msg):
        self.auth_status.config(
            text=f"Go to {uri}\nEnter code: {code}\nWaiting for sign-in…",
            fg=ACCENT)
        self.set_status("Waiting for Microsoft sign-in…", ACCENT)
        try:
            self.clipboard_clear()
            self.clipboard_append(code)
        except Exception:
            pass

    def _signed_in(self, acct):
        self.user_var.set(acct["username"])
        self.auth_status.config(
            text=f"Signed in as {acct['username']}\nUUID: {acct['uuid']}",
            fg=SUCCESS)
        self.signin_btn.configure(state="normal", text="Sign out",
                                  command=self.sign_out)
        self.set_status(f"Signed in as {acct['username']}.", SUCCESS)

    def _sign_in_failed(self, err):
        self.auth_status.config(text=f"Sign-in failed:\n{err}", fg=DANGER)
        self.signin_btn.configure(state="normal")
        self.set_status("Microsoft sign-in failed.", DANGER)

    def sign_out(self):
        self.cfg["account"] = None
        self.save_config()
        self.user_var.set("Player")
        self.auth_status.config(
            text="Not signed in.\nYou need to own Minecraft: Java Edition.",
            fg=MUTED)
        self.signin_btn.configure(state="normal", text="Sign in with Microsoft",
                                  command=self.start_sign_in)
        self.set_status("Signed out.")

    # ========== launch ==========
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
        self.launch_btn.configure(state="disabled", text="⏳  LAUNCHING…")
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
                           MUTED)

            self.after(0, self.set_status, "Installing base version…", ACCENT)
            base_vj = VersionInstaller(inst_dir, inst["version"]).install(prog)

            # Fabric overlay
            vj = base_vj
            if inst["loader"] == "Fabric":
                self.after(0, self.set_status, "Installing Fabric loader…",
                           ACCENT)
                fabric_vj = install_fabric(inst_dir, inst["version"],
                                           "latest", prog)
                merged = json.loads(json.dumps(base_vj))
                merged["mainClass"] = fabric_vj["mainClass"]
                merged["libraries"] = (
                    base_vj.get("libraries", []) +
                    fabric_vj.get("libraries", [])
                )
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
            cp.append(os.path.join(inst_dir, "versions",
                                   inst["version"],
                                   f"{inst['version']}.jar"))
            classpath = os.pathsep.join(cp)

            run_dir = os.path.join(inst_dir, "run")
            os.makedirs(run_dir, exist_ok=True)
            assets_dir = os.path.join(inst_dir, "assets")
            asset_index = vj["assetIndex"]["id"]

            subs = {
                "auth_player_name":  acct["username"],
                "version_name":      inst["version"],
                "game_directory":    run_dir,
                "assets_root":       assets_dir,
                "assets_index_name": asset_index,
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
            preset = self.preset_var.get()
            base_jvm = [f"-Xmx{mem}M", f"-Xms{mem//2}M",
                        "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled",
                        "-XX:MaxGCPauseMillis=200"]
            if preset == "Ultra":
                base_jvm += ["-XX:+UseZGC"]

            main_class = vj["mainClass"]
            cmd = ([self.java_var.get()] + base_jvm +
                   jvm_args + [main_class] + game_args)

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
            self.after(0, lambda: self.launch_btn.configure(
                state="normal", text="▶  PLAY"))

    # ========== manifest ==========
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

    # ========== helpers ==========
    def on_save(self):
        self.cfg["username"] = self.user_var.get().strip() or "Player"
        self.cfg["memory_mb"] = int(self.mem_var.get())
        self.cfg["java_path"] = self.java_var.get()
        self.cfg["fps_preset"] = self.preset_var.get()
        if self.selected_instance:
            self.cfg["instances"][self.selected_instance]["preset"] = \
                self.preset_var.get()
        self.save_config()
        self.set_status("Settings saved.", SUCCESS)

    def set_status(self, msg, color=MUTED):
        self.status_var.set(msg)
        self.status_label.configure(fg=color)


if __name__ == "__main__":
    app = HydroLauncher()
    app.mainloop()
