"""Voix off : détection des voix du dossier Motion Studio et génération via le moteur Voicebox.

Le dossier `voix` (par défaut %APPDATA%/Motion Studio/voix) contient :
  * moteur/voicebox-server.exe   — serveur de synthèse vocale (API REST, clonage de voix Qwen3-TTS…)
  * donnees/voicebox.db          — profils de voix (nom, langue) + échantillons de référence
  * donnees/profiles/<id>/*.wav  — échantillons des voix (pré-écoute)
  * donnees/generations/*.wav    — voix off déjà générées (réutilisables)
  * modeles/                     — modèles téléchargés (HF_HOME)
Le serveur est démarré automatiquement si nécessaire (et s'arrête avec l'application).
Repli hors-ligne : voix Windows (SAPI) si Voicebox est indisponible.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .. import config
from ..core import ffmpeg

AUDIO_EXT = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus"}
_server_proc: subprocess.Popen | None = None
_lock = threading.Lock()


def voices_dir() -> Path:
    return Path(config.settings.get("voices_dir") or "")


def base_url() -> str:
    return str(config.settings.get("voicebox_url") or "http://127.0.0.1:17493").rstrip("/")


# ------------------------------------------------------------------ HTTP
def _req(method: str, path: str, body: dict | None = None, timeout: float = 30, raw: bool = False):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base_url() + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = r.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Voicebox {e.code} : {detail}") from None
    return payload if raw else json.loads(payload.decode("utf-8") or "null")


def health() -> dict | None:
    try:
        return _req("GET", "/health", timeout=3)
    except Exception:
        return None


def ensure_server(timeout: float = 90) -> dict:
    """Vérifie que Voicebox répond ; sinon démarre le serveur du dossier de voix."""
    global _server_proc
    h = health()
    if h:
        return h
    with _lock:
        h = health()
        if h:
            return h
        if not config.settings.get("voicebox_autostart", True):
            raise RuntimeError("Le serveur de voix Voicebox ne répond pas (démarrage automatique désactivé).")
        exe = voices_dir() / "moteur" / "voicebox-server.exe"
        if not exe.exists():
            raise RuntimeError(f"Moteur de voix introuvable : {exe}")
        port = base_url().rsplit(":", 1)[-1].split("/")[0]
        env = dict(os.environ, HF_HOME=str(voices_dir() / "modeles"))
        log = open(config.DATA_DIR / "voicebox.log", "ab")
        _server_proc = subprocess.Popen(
            [str(exe), "--host", "127.0.0.1", "--port", port, "--data-dir", str(voices_dir() / "donnees"),
             "--parent-pid", str(os.getpid())],
            cwd=str(exe.parent), env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
            creationflags=ffmpeg.CREATE_NO_WINDOW)
    t0 = time.time()
    while time.time() - t0 < timeout:
        if _server_proc.poll() is not None:
            raise RuntimeError("Le serveur Voicebox s'est arrêté au démarrage (voir ~/.montageai/voicebox.log).")
        h = health()
        if h:
            return h
        time.sleep(1)
    raise RuntimeError("Le serveur Voicebox ne démarre pas (délai dépassé).")


def stop_server() -> None:
    if _server_proc and _server_proc.poll() is None:
        try:
            _server_proc.terminate()
        except Exception:
            pass


# ------------------------------------------------------------------ détection des voix
def _genders() -> dict:
    try:
        return json.loads((voices_dir().parent / "voix-genres.json").read_text("utf-8"))
    except Exception:
        return {}


def scan() -> dict:
    """Inventaire des voix disponibles (lecture seule, sans démarrer le moteur)."""
    root = voices_dir()
    out: dict = {"dir": str(root), "exists": root.exists(), "engine": None, "profiles": [], "generations": [],
                 "files": []}
    if not root.exists():
        return out
    exe = root / "moteur" / "voicebox-server.exe"
    if exe.exists():
        ver = None
        try:
            ver = json.loads((root / "moteur" / "version.json").read_text("utf-8")).get("version")
        except Exception:
            pass
        out["engine"] = {"name": "Voicebox", "version": ver, "path": str(exe)}
    db = root / "donnees" / "voicebox.db"
    genders = _genders()
    if db.exists():
        try:
            con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
            con.row_factory = sqlite3.Row
            samples: dict[str, list] = {}
            for r in con.execute("select profile_id, audio_path, reference_text from profile_samples"):
                p = Path(r["audio_path"])
                if not p.is_absolute():
                    p = root / "donnees" / p
                samples.setdefault(r["profile_id"], []).append({"path": str(p), "text": r["reference_text"]})
            for r in con.execute("select id, name, description, language, voice_type, default_engine, preset_engine "
                                 "from profiles order by name"):
                out["profiles"].append({
                    "id": r["id"], "name": r["name"], "language": r["language"] or "fr", "type": r["voice_type"],
                    "engine": r["default_engine"] or r["preset_engine"] or "qwen",
                    "gender": genders.get(f"vb-{r['id']}"), "description": r["description"],
                    "samples": samples.get(r["id"], []),
                })
            for r in con.execute("select g.id, g.text, g.language, g.audio_path, g.duration, g.created_at, p.name "
                                 "from generations g left join profiles p on p.id = g.profile_id "
                                 "where g.status = 'completed' order by g.created_at desc limit 200"):
                p = Path(r["audio_path"] or "")
                if not p.is_absolute():
                    p = root / "donnees" / p
                if p.exists():
                    out["generations"].append({"id": r["id"], "text": r["text"], "voice": r["name"],
                                               "language": r["language"], "duration": r["duration"],
                                               "path": str(p), "created": r["created_at"]})
            con.close()
        except Exception as e:  # noqa: BLE001
            out["error"] = f"Lecture de voicebox.db impossible : {e}"
    # fichiers audio libres (voix off déjà enregistrées) hors données internes du moteur
    for p in root.rglob("*"):
        if p.suffix.lower() in AUDIO_EXT and "donnees" not in p.parts and "modeles" not in p.parts:
            out["files"].append({"name": p.name, "path": str(p)})
    return out


# ------------------------------------------------------------------ synthèse
def generate(text: str, profile_id: str, language: str | None = None, instruct: str | None = None,
             seed: int | None = None, model_size: str | None = None, engine: str | None = None,
             job=None) -> dict:
    if not text.strip():
        raise ValueError("Texte vide.")
    if job:
        job.set_progress(0.03, "Connexion au moteur de voix")
    ensure_server()
    body = {"profile_id": profile_id, "text": text, "language": language or "fr",
            "model_size": model_size or config.settings.get("voice_model_size", "0.6B"),
            "engine": engine or config.settings.get("voice_engine", "qwen")}
    if instruct:
        body["instruct"] = instruct[:500]
    if seed is not None:
        body["seed"] = int(seed)
    g = _req("POST", "/generate", body, timeout=60)
    gid = g["id"]
    if job:
        job.on_cancel(lambda: _safe(lambda: _req("POST", f"/generate/{gid}/cancel", {}, timeout=5)))
    t0 = time.time()
    labels = {"loading_model": "Chargement du modèle vocal", "generating": "Synthèse de la voix", "queued": "En file d'attente"}
    est = 4 + len(text) * 0.12
    while True:
        st = _req("GET", f"/history/{gid}", timeout=15)
        status = st.get("status")
        if status == "completed":
            break
        if status in ("failed", "error", "cancelled"):
            raise RuntimeError(f"Génération vocale échouée : {st.get('error') or status}")
        if job:
            if job.cancelled:
                raise RuntimeError("Annulé")
            job.set_progress(min(0.95, 0.05 + (time.time() - t0) / (est * 3)), labels.get(status, status))
        if time.time() - t0 > float(config.settings.get("llm_timeout", 300)) * 3:
            raise RuntimeError("Délai de génération vocale dépassé.")
        time.sleep(1.0)
    audio = _req("GET", f"/audio/{gid}", timeout=60, raw=True)
    out = config.GENERATED_DIR / f"voixoff_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}.wav"
    out.write_bytes(audio)
    return {"path": str(out), "duration": st.get("duration"), "generationId": gid}


def generate_sapi(text: str, voice_name: str | None = None, rate: int = 0) -> dict:
    """Repli hors-ligne : voix Windows (SAPI) via pyttsx3."""
    import pyttsx3  # type: ignore
    eng = pyttsx3.init()
    if voice_name:
        for v in eng.getProperty("voices"):
            if voice_name.lower() in (v.name or "").lower():
                eng.setProperty("voice", v.id)
                break
    if rate:
        eng.setProperty("rate", eng.getProperty("rate") + int(rate))
    out = config.GENERATED_DIR / f"voixoff_sapi_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}.wav"
    eng.save_to_file(text, str(out))
    eng.runAndWait()
    return {"path": str(out)}


def sapi_voices() -> list[dict]:
    try:
        import pyttsx3  # type: ignore
        eng = pyttsx3.init()
        return [{"name": v.name, "id": v.id} for v in eng.getProperty("voices")]
    except Exception:
        return []


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None
