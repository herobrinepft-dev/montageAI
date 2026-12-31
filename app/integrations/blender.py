"""Pilotage de Blender installé localement (rendu en arrière-plan, sans interface)."""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from .. import config
from ..core import ffmpeg

SCRIPT = Path(__file__).with_name("blender_scene.py")


def _version_key(p: str):
    m = re.search(r"(\d+)\.(\d+)", p)
    return (int(m[1]), int(m[2])) if m else (0, 0)


def find_blender() -> str | None:
    p = config.settings.get("blender_path")
    if p and os.path.isfile(p):
        return p
    cands = []
    for base in (os.environ.get("ProgramFiles", "C:/Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        if base:
            cands += glob.glob(os.path.join(base, "Blender Foundation", "*", "blender.exe"))
    cands += glob.glob(os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Steam", "steamapps", "common", "Blender", "blender.exe"))
    cands += glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Blender*", "blender.exe"))
    w = shutil.which("blender")
    if w:
        cands.append(w)
    cands = [c for c in cands if os.path.isfile(c)]
    return sorted(cands, key=_version_key)[-1] if cands else None


def status() -> dict:
    exe = find_blender()
    if not exe:
        return {"found": False, "message": "Blender introuvable. Indiquez le chemin de blender.exe dans les réglages."}
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, timeout=60,
                             creationflags=ffmpeg.CREATE_NO_WINDOW).stdout.decode("utf-8", "replace")
        version = out.splitlines()[0].strip() if out else "?"
    except Exception as e:  # noqa: BLE001
        return {"found": True, "path": exe, "ok": False, "message": str(e)}
    return {"found": True, "ok": True, "path": exe, "version": version}


def render(spec: dict, job=None) -> dict:
    """Construit et rend la scène ; renvoie la vidéo (WebM alpha ou MP4) et le fichier .blend."""
    exe = find_blender()
    if not exe:
        raise RuntimeError("Blender introuvable. Réglez son chemin dans l'onglet Blender.")
    spec = dict(spec)
    spec.setdefault("engine", config.settings.get("blender_engine", "eevee"))
    spec.setdefault("samples", int(config.settings.get("blender_samples", 32)))
    name = "".join(ch for ch in str(spec.get("name", "blender")) if ch.isalnum() or ch in "-_")[:40] or "blender"
    work = config.GENERATED_DIR / f"blender_{name}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"
    frames_dir = work / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    spec_file = work / "scene.json"
    spec_file.write_text(json.dumps(spec, ensure_ascii=False, indent=1), "utf-8")
    fps = float(spec.get("fps", 30))
    total = max(1, int(round(float(spec.get("duration", 5)) * fps)))
    cmd = [exe, "-b", "--factory-startup", "-noaudio", "-P", str(SCRIPT), "--", str(spec_file), str(frames_dir)]
    if job:
        job.set_progress(0.02, "Démarrage de Blender")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=ffmpeg.CREATE_NO_WINDOW, cwd=str(work))
    if job:
        job.on_cancel(proc.kill)
    tail: list[str] = []
    logs: list[str] = []
    blend = None
    assert proc.stdout
    for raw in proc.stdout:
        line = raw.decode("utf-8", "replace").rstrip()
        tail.append(line)
        if len(tail) > 60:
            tail.pop(0)
        if line.startswith("MVFRAME"):
            parts = line.split()
            done = int(parts[1])
            if job:
                job.set_progress(0.05 + 0.85 * done / total, f"Rendu Blender {done}/{total}")
        elif line.startswith("MVLOG"):
            msg = line[6:]
            if msg.startswith("BLEND "):
                blend = msg[6:].strip()
            else:
                logs.append(msg)
        elif "Error" in line or "Traceback" in line:
            logs.append(line)
    proc.wait()
    if job and job.cancelled:
        raise RuntimeError("Annulé")
    frames = sorted(frames_dir.glob("frame_*.png"))
    if proc.returncode != 0 or not frames:
        raise RuntimeError("Le rendu Blender a échoué :\n" + "\n".join(tail[-25:]))
    if job:
        job.set_progress(0.92, "Encodage de la vidéo")
    transparent = bool(spec.get("transparent", True))
    out = work / ("rendu.webm" if transparent else "rendu.mp4")
    first = int(re.search(r"(\d+)", frames[0].stem.split("_")[-1])[1])
    enc = (["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "24", "-row-mt", "1",
            "-deadline", "good", "-cpu-used", "4", "-auto-alt-ref", "0"] if transparent else
           ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart"])
    ffmpeg.run(["-y", "-framerate", str(fps), "-start_number", str(first), "-i", str(frames_dir / "frame_%04d.png"),
                *enc, str(out)], timeout=3600)
    if not spec.get("keep_frames"):
        shutil.rmtree(frames_dir, ignore_errors=True)
    return {"path": str(out), "blend": blend, "frames": len(frames), "warnings": logs[-10:], "transparent": transparent}


def open_in_blender(blend_path: str) -> dict:
    exe = find_blender()
    if not exe:
        raise RuntimeError("Blender introuvable.")
    if not os.path.isfile(blend_path):
        raise FileNotFoundError(blend_path)
    subprocess.Popen([exe, blend_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"opened": blend_path}


SCENE_SCHEMA_DOC = """Schéma de scène Blender (JSON) :
{"name": str, "duration": s, "transparent": bool, "engine": "eevee|cycles|workbench",
 "world": {"color": "#hex", "strength": 1},
 "camera": {"position": [x,y,z], "target": [x,y,z], "lens": 50, "orbit": °/s},
 "lights": [{"type": "sun|point|area|spot", "position": [x,y,z], "energy": W, "color": "#hex", "size": m}],
 "objects": [{"type": "cube|sphere|icosphere|cylinder|cone|torus|ring|plane|monkey|text|model", "text": "…",
   "path": "fichier .obj/.glb/.fbx/.stl", "position": [x,y,z], "rotation": [°x,°y,°z], "scale": 1, "size": 1,
   "extrude": 0.15, "material": {"color": "#hex", "metallic": 0-1, "roughness": 0-1, "emission": 0-20, "transmission": 0-1},
   "subdivision": 0-3, "animation": {"spin": [°/s x,y,z], "bounce": m, "float": m, "appear": s},
   "keyframes": [{"time": s, "position": [...], "rotation": [...], "scale": n}]}],
 "script": "code Python bpy facultatif (variables disponibles : bpy, scene, math, make_material, add_object, fps, duration)"}
Repère Blender : Z vers le haut ; la caméra par défaut est en [0,-8,3] et regarde l'origine."""
