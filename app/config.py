"""Chemins, paramètres persistants et découverte des outils externes."""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
UI_DIR = ROOT_DIR / "ui"
PLUGINS_DIR = ROOT_DIR / "plugins"

# Remarque : le Python du Microsoft Store virtualise %APPDATA% (invisible pour FFmpeg) -> dossier personnel.
DATA_DIR = Path(os.environ.get("MONTAGEAI_HOME", Path.home() / ".montageai"))
CACHE_DIR = DATA_DIR / "cache"
GENERATED_DIR = DATA_DIR / "generated"
UPLOADS_DIR = DATA_DIR / "uploads"
PROJECTS_DIR = (DATA_DIR / "projets") if os.environ.get("MONTAGEAI_HOME") else Path.home() / "Documents" / "MontageAI Projets"
USER_PLUGINS_DIR = DATA_DIR / "plugins"
SETTINGS_FILE = DATA_DIR / "settings.json"
SESSION_FILE = DATA_DIR / "session.json"   # lu par le serveur MCP pour trouver l'application
AUTOSAVE_FILE = DATA_DIR / "autosave.mvproj"          # ancien emplacement (compatibilité)
AUTOSAVE_DIR = DATA_DIR / "autosaves"                  # une sauvegarde automatique par projet


def latest_autosave():
    """Sauvegarde automatique la plus récente (tous projets confondus), ou None."""
    files = list(AUTOSAVE_DIR.glob("*.mvproj")) if AUTOSAVE_DIR.exists() else []
    if AUTOSAVE_FILE.exists():
        files.append(AUTOSAVE_FILE)
    return max(files, key=lambda f: f.stat().st_mtime) if files else None
LOG_FILE = DATA_DIR / "montageai.log"

for _d in (DATA_DIR, CACHE_DIR, GENERATED_DIR, UPLOADS_DIR, PROJECTS_DIR, USER_PLUGINS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DEFAULT_SETTINGS = {
    "theme": "midnight",
    "accent": "#7c5cff",
    "animations": True,
    "autosave_seconds": 60,
    "proxies": True,
    "whisper_model": "small",
    "whisper_device": "auto",
    "hw_encoder": False,
    "rpc_port": 47800,
    "recent_projects": [],
    "timeline_snap": True,
    "preview_quality": "auto",
    "show_home": True,
    "assistant_docked": False,
    # ---- voix off (moteur Voicebox de Motion Studio)
    "voices_dir": str(Path(os.environ.get("APPDATA", Path.home())) / "Motion Studio" / "voix"),
    "voicebox_url": "http://127.0.0.1:17493",
    "voicebox_autostart": True,
    "voice_engine": "qwen",
    "voice_model_size": "0.6B",
    "voice_default_profile": "",
    # ---- IA locale
    "ai_engine": "ollama",                 # ollama | llamacpp
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "",
    "ollama_autostart": True,
    "llamacpp_url": "http://127.0.0.1:8080",
    "llamacpp_model": "",
    "llamacpp_api_key": "",
    "llm_temperature": 0.3,
    "llm_ctx": 8192,
    "llm_max_tokens": 2048,
    "llm_timeout": 300,
    "llm_json_mode": True,
    "llm_thinking": False,                 # réflexion des modèles « thinking » (Qwen3, DeepSeek-R1…) : plus lent
    # ---- Blender
    "blender_path": "",
    "blender_engine": "eevee",             # eevee | cycles | workbench
    "blender_samples": 32,
}


RUNTIME: dict = {}   # informations d'exécution (port du serveur local…)


class Settings:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.data = dict(DEFAULT_SETTINGS)
        try:
            if SETTINGS_FILE.exists():
                self.data.update(json.loads(SETTINGS_FILE.read_text("utf-8")))
        except Exception:
            pass

    def get(self, key, default=None):
        return self.data.get(key, default)

    def update(self, values: dict) -> dict:
        with self._lock:
            for k, v in values.items():
                if k in DEFAULT_SETTINGS:
                    self.data[k] = v
            self.save()
        return self.data

    def add_recent(self, path: str) -> None:
        with self._lock:
            rec = [p for p in self.data.get("recent_projects", []) if p != path]
            rec.insert(0, path)
            self.data["recent_projects"] = rec[:12]
            self.save()

    def save(self) -> None:
        try:
            SETTINGS_FILE.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), "utf-8")
        except Exception:
            pass


settings = Settings()


def _find_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    # Emplacements courants sous Windows
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / f"{name}.exe",
        Path("C:/ffmpeg/bin") / f"{name}.exe",
        Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "ffmpeg" / "bin" / f"{name}.exe",
        ROOT_DIR / "bin" / f"{name}.exe",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg  # type: ignore
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None
    return None


FFMPEG = _find_tool("ffmpeg")
FFPROBE = _find_tool("ffprobe")
if FFPROBE is None and FFMPEG:
    _cand = Path(FFMPEG).with_name("ffprobe.exe" if sys.platform == "win32" else "ffprobe")
    if _cand.exists():
        FFPROBE = str(_cand)

FONTS_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
FONT_FILES = {
    "Arial": ("arial.ttf", "arialbd.ttf"),
    "Segoe UI": ("segoeui.ttf", "segoeuib.ttf"),
    "Impact": ("impact.ttf", "impact.ttf"),
    "Georgia": ("georgia.ttf", "georgiab.ttf"),
    "Verdana": ("verdana.ttf", "verdanab.ttf"),
    "Times New Roman": ("times.ttf", "timesbd.ttf"),
    "Courier New": ("cour.ttf", "courbd.ttf"),
    "Comic Sans MS": ("comic.ttf", "comicbd.ttf"),
    "Trebuchet MS": ("trebuc.ttf", "trebucbd.ttf"),
    "Bahnschrift": ("bahnschrift.ttf", "bahnschrift.ttf"),
    "Consolas": ("consola.ttf", "consolab.ttf"),
    "Tahoma": ("tahoma.ttf", "tahomabd.ttf"),
}


def font_path(family: str, bold: bool = False) -> str:
    files = FONT_FILES.get(family, FONT_FILES["Arial"])
    p = FONTS_DIR / files[1 if bold else 0]
    if not p.exists():
        p = FONTS_DIR / files[0]
    if not p.exists():
        p = FONTS_DIR / "arial.ttf"
    return str(p)
