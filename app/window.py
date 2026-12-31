"""Fenêtre principale : Tkinter sans bordure (pas de barre de titre Windows) + TkWebView (WebView2).

La barre de titre, les boutons de fenêtre, le déplacement et le redimensionnement sont
entièrement dessinés en HTML/CSS et pilotés depuis JavaScript via les fonctions liées ici.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import filedialog

from . import APP_NAME, config
from .core.media import AUDIO_EXT, IMAGE_EXT, VIDEO_EXT

IS_WIN = sys.platform == "win32"
if IS_WIN:
    user32 = ctypes.windll.user32
    GWL_STYLE, GWL_EXSTYLE = -16, -20
    WS_EX_APPWINDOW, WS_EX_TOOLWINDOW = 0x00040000, 0x00000080
    WS_MINIMIZEBOX, WS_SYSMENU = 0x00020000, 0x00080000
    WM_NCLBUTTONDOWN, HTCAPTION = 0x00A1, 2
    SW_MINIMIZE = 6

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]


def _make_icon() -> str | None:
    ico = config.ROOT_DIR / "ui" / "assets" / "icon.ico"
    if ico.exists():
        return str(ico)
    try:
        from PIL import Image, ImageDraw
        im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([8, 8, 248, 248], 56, fill=(124, 92, 255, 255))
        d.rounded_rectangle([8, 128, 248, 248], 56, fill=(0, 196, 255, 255))
        d.rectangle([8, 128, 248, 190], fill=(0, 196, 255, 255))
        d.polygon([(98, 74), (98, 182), (186, 128)], fill=(255, 255, 255, 255))
        ico.parent.mkdir(parents=True, exist_ok=True)
        im.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        im.save(ico.with_suffix(".png"))
        return str(ico)
    except Exception:
        return None


class MainWindow:
    def __init__(self, url: str, on_close) -> None:
        if IS_WIN:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass
        self.url = url
        self.on_close = on_close
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.configure(bg="#0b0b12")
        icon = _make_icon()
        if icon:
            try:
                self.root.iconbitmap(icon)
            except Exception:
                pass
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = int(sw * 0.86), int(sh * 0.86)
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
        self.root.minsize(1100, 680)
        self.maximized = False
        self.normal_geometry = self.root.geometry()
        self._resize_origin = None
        self.root.overrideredirect(True)          # pas de barre de titre Windows
        self.root.update_idletasks()
        if IS_WIN:
            self._taskbar_fix()
        self.web = None

    # ------------------------------------------------------------------ Win32
    @property
    def hwnd(self) -> int:
        return user32.GetParent(self.root.winfo_id()) if IS_WIN else 0

    def _taskbar_fix(self) -> None:
        """Une fenêtre overrideredirect n'apparaît pas dans la barre des tâches : on rétablit WS_EX_APPWINDOW."""
        hwnd = self.hwnd
        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ex = (ex & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)
        st = user32.GetWindowLongW(hwnd, GWL_STYLE)
        user32.SetWindowLongW(hwnd, GWL_STYLE, st | WS_MINIMIZEBOX | WS_SYSMENU)
        self.root.withdraw()
        self.root.after(10, self.root.deiconify)

    def _work_area(self):
        if not IS_WIN:
            return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        mon = user32.MonitorFromWindow(self.hwnd, 2)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(mon, ctypes.byref(mi))
        r = mi.rcWork
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    # ------------------------------------------------------------------ actions fenêtre (appelées depuis JS)
    def minimize(self, *_):
        if IS_WIN:
            user32.ShowWindow(self.hwnd, SW_MINIMIZE)
        else:
            self.root.iconify()
        return True

    def toggle_maximize(self, *_):
        if self.maximized:
            self.root.geometry(self.normal_geometry)
            self.maximized = False
        else:
            self.normal_geometry = self.root.geometry()
            x, y, w, h = self._work_area()
            self.root.geometry(f"{w}x{h}+{x}+{y}")
            self.maximized = True
        self._notify_state()
        return self.maximized

    def start_drag(self, *_):
        if self.maximized:
            # on « détache » la fenêtre maximisée en gardant le curseur proche
            px, py = self.root.winfo_pointerx(), self.root.winfo_pointery()
            g = self.normal_geometry.split("+")[0]
            w, h = (int(v) for v in g.split("x"))
            self.root.geometry(f"{w}x{h}+{px - w // 2}+{max(0, py - 16)}")
            self.maximized = False
            self._notify_state()
        if IS_WIN:
            user32.ReleaseCapture()
            user32.SendMessageW(self.hwnd, WM_NCLBUTTONDOWN, HTCAPTION, 0)
        return True

    def resize_start(self, edge: str, *_):
        self._resize_origin = (edge, self.root.winfo_pointerx(), self.root.winfo_pointery(),
                               self.root.winfo_x(), self.root.winfo_y(), self.root.winfo_width(), self.root.winfo_height())
        return True

    def resize_move(self, *_):
        if not self._resize_origin:
            return False
        edge, px, py, x, y, w, h = self._resize_origin
        dx, dy = self.root.winfo_pointerx() - px, self.root.winfo_pointery() - py
        mw, mh = 1100, 680
        nx, ny, nw, nh = x, y, w, h
        if "e" in edge:
            nw = max(mw, w + dx)
        if "s" in edge:
            nh = max(mh, h + dy)
        if "w" in edge:
            nw = max(mw, w - dx)
            nx = x + (w - nw)
        if "n" in edge:
            nh = max(mh, h - dy)
            ny = y + (h - nh)
        self.root.geometry(f"{nw}x{nh}+{nx}+{ny}")
        self.maximized = False
        return True

    def resize_end(self, *_):
        self._resize_origin = None
        return True

    def close(self, *_):
        self.root.after(10, self._do_close)
        return True

    def _do_close(self):
        try:
            self.on_close()
        finally:
            try:
                self.root.destroy()
            finally:
                os._exit(0)

    def _notify_state(self):
        if self.web:
            try:
                self.web.eval(f"window.__winState && window.__winState({json.dumps({'maximized': self.maximized})})")
            except Exception:
                pass

    # ------------------------------------------------------------------ boîtes de dialogue natives (asynchrones)
    def dialog(self, returner, kind: str, options: dict | None = None):
        options = options or {}

        def run():
            res = None
            try:
                if kind == "open_media":
                    exts = " ".join(f"*{e}" for e in sorted(VIDEO_EXT | IMAGE_EXT | AUDIO_EXT))
                    res = list(filedialog.askopenfilenames(
                        parent=self.root, title="Importer des médias",
                        filetypes=[("Médias", exts), ("Vidéos", " ".join(f"*{e}" for e in VIDEO_EXT)),
                                   ("Images", " ".join(f"*{e}" for e in IMAGE_EXT)),
                                   ("Audio", " ".join(f"*{e}" for e in AUDIO_EXT)), ("Tous", "*.*")]))
                elif kind == "open_project":
                    res = filedialog.askopenfilename(parent=self.root, title="Ouvrir un projet",
                                                     initialdir=str(config.PROJECTS_DIR),
                                                     filetypes=[("Projet MontageAI", "*.mvproj"), ("Tous", "*.*")])
                elif kind == "save_project":
                    res = filedialog.asksaveasfilename(parent=self.root, title="Enregistrer le projet",
                                                       initialdir=str(config.PROJECTS_DIR),
                                                       initialfile=options.get("name", "projet") + ".mvproj",
                                                       defaultextension=".mvproj",
                                                       filetypes=[("Projet MontageAI", "*.mvproj")])
                elif kind == "save_export":
                    ext = options.get("ext", ".mp4")
                    res = filedialog.asksaveasfilename(parent=self.root, title="Exporter la vidéo",
                                                       initialdir=str(Path.home() / "Videos"),
                                                       initialfile=options.get("name", "export") + ext,
                                                       defaultextension=ext, filetypes=[("Fichier", f"*{ext}")])
                elif kind == "open_model":
                    res = filedialog.askopenfilename(parent=self.root, title="Modèle 3D",
                                                     filetypes=[("Modèles 3D", "*.obj *.stl *.glb *.gltf *.ply *.off"),
                                                                ("Tous", "*.*")])
                elif kind == "save_srt":
                    res = filedialog.asksaveasfilename(parent=self.root, title="Exporter les sous-titres",
                                                       defaultextension=".srt", filetypes=[("SubRip", "*.srt")])
                elif kind == "reveal":
                    p = options.get("path")
                    if p and os.path.exists(p):
                        os.system(f'explorer /select,"{os.path.normpath(p)}"')
                    res = True
            except Exception as e:  # noqa: BLE001
                res = {"error": str(e)}
            returner(res or None)

        self.root.after(1, run)

    # ------------------------------------------------------------------ boucle
    def run(self) -> None:
        try:
            from tkwebview import TkWebview  # type: ignore
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"TkWebView indisponible : {e}")
        self.web = TkWebview(self.root)
        self.web.pack(fill="both", expand=True)
        b = self.web.bindjs
        b("win_minimize", self.minimize)
        b("win_maximize", self.toggle_maximize)
        b("win_close", self.close)
        b("win_drag", self.start_drag)
        b("win_resize_start", self.resize_start)
        b("win_resize_move", self.resize_move)
        b("win_resize_end", self.resize_end)
        b("win_dialog", self.dialog, is_async_return=True)
        self.web.init("window.__HOST__ = 'tkwebview';")
        self.web.navigate(self.url)
        self.root.mainloop()
