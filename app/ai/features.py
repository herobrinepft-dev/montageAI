"""Fonctionnalités avancées : recadrage intelligent, voix claire, marqueurs de tempo,
page d'accueil (projets récents, état des moteurs), miniatures de projets."""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

import numpy as np

from .. import __version__, config
from ..core import ffmpeg, renderer
from ..core.editor import Editor, op
from ..core.events import bus
from ..core.jobs import jobs
from ..core.project import clip_end, project_duration
from . import analysis

ASPECTS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "16:9": (1920, 1080)}


# =========================================================================== recadrage intelligent
def _face_track(m: dict, t0: float, t1: float, step: float = 0.5) -> list[tuple[float, float]]:
    """Position horizontale (0..1) du sujet principal (visages, sinon mouvement) entre t0 et t1 (temps source)."""
    import cv2  # type: ignore
    w, h = 480, 270
    dur = max(step, t1 - t0)
    args = [config.FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}",
            "-i", m["path"], "-vf", f"fps={1 / step},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(args, capture_output=True, creationflags=ffmpeg.CREATE_NO_WINDOW).stdout
    n = len(raw) // (w * h)
    cascade = None
    try:   # OpenCV 4 ; absent d'OpenCV 5 (module objdetect déplacé) -> suivi par saillance
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    except Exception:
        cascade = None
    cols = np.arange(w, dtype=np.float64)
    out, prev = [], None
    for i in range(n):
        g = np.frombuffer(raw[i * w * h:(i + 1) * w * h], np.uint8).reshape(h, w)
        x = None
        if cascade is not None:
            faces = cascade.detectMultiScale(g, 1.12, 5, minSize=(20, 20))
            if len(faces):
                fx, fy, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                x = (fx + fw / 2) / w
        if x is None:
            gf = g.astype(np.float32)
            # saillance : mouvement (fort poids) + détails (gradients), pondérés vers le centre vertical
            energy = np.abs(np.diff(gf, axis=1, prepend=gf[:, :1])) + np.abs(np.diff(gf, axis=0, prepend=gf[:1, :]))
            if prev is not None:
                energy = energy + 3.0 * np.abs(gf - prev.astype(np.float32))
            prof = energy.sum(axis=0).astype(np.float64)
            prof = np.convolve(prof, np.ones(31) / 31, mode="same")
            prof = np.maximum(prof - np.percentile(prof, 40), 0)
            if prof.sum() > 1e-6:
                x = float((cols * prof).sum() / prof.sum()) / w
        prev = g
        out.append((t0 + i * step, x))
    # interpolation des trous + lissage
    xs = np.array([x if x is not None else np.nan for _, x in out], dtype=float)
    if np.all(np.isnan(xs)):
        return [(t, 0.5) for t, _ in out]
    idx = np.arange(len(xs))
    good = ~np.isnan(xs)
    xs = np.interp(idx, idx[good], xs[good])
    k = 5
    if len(xs) > k:
        xs = np.convolve(np.pad(xs, (k // 2, k // 2), mode="edge"), np.ones(k) / k, mode="valid")
    return [(out[i][0], float(xs[i])) for i in range(len(out))]


@op(mutating=False, category="ia")
def smart_reframe(ed: Editor, aspect: str = "9:16", clip_ids: list[str] | None = None, wait: bool = False) -> dict:
    """Recadrage intelligent : passe le projet en vertical (9:16), carré (1:1) ou 4:5 et anime le cadrage de chaque
    plan vidéo pour suivre les visages / le sujet en mouvement (keyframes de position)."""
    if aspect not in ASPECTS:
        raise ValueError(f"Format : {', '.join(ASPECTS)}")
    W, H = ASPECTS[aspect]
    targets = [ed._clip(c) for c in clip_ids] if clip_ids else \
        [c for c in ed.project["clips"].values() if c["type"] == "video"]

    def work(job):
        tracks: dict[str, list] = {}
        for i, c in enumerate(targets):
            m = ed.project["media"].get(c.get("mediaId") or "")
            if not m or m["kind"] != "video":
                continue
            job.set_progress(i / max(1, len(targets)), f"Suivi du sujet : {m['name']}")
            speed = float(c.get("speed") or 1)
            tracks[c["id"]] = _face_track(m, c["in"], c["in"] + c["duration"] * speed)
        with ed.lock:
            ed._push_undo()
            ed.project["settings"]["width"], ed.project["settings"]["height"] = W, H
            n = 0
            for c in targets:
                tr = tracks.get(c["id"])
                if not tr:
                    continue
                m = ed.project["media"][c["mediaId"]]
                mw, mh = float(m.get("width") or 1920), float(m.get("height") or 1080)
                scale = max(W / mw, H / mh)               # remplissage du cadre
                over = max(0.0, mw * scale - W)            # largeur débordante (pixels projet)
                speed = float(c.get("speed") or 1)
                kfs = []
                for t, x in tr:
                    off = (0.5 - x) * mw * scale           # recentre le sujet
                    off = max(-over / 2, min(over / 2, off))
                    kfs.append({"t": round((t - c["in"]) / speed, 3), "v": round(off, 1), "ease": "linear"})
                # simplification : garde les points utiles
                simp = [kfs[0]] + [k for a, k in zip(kfs, kfs[1:]) if abs(k["v"] - a["v"]) > W * 0.01] if kfs else []
                c["fit"] = "fill"
                c["transform"]["x"] = 0.0
                c.setdefault("keyframes", {})["x"] = simp if len(simp) >= 2 else []
                if len(simp) == 1:
                    c["transform"]["x"] = simp[0]["v"]
                    c["keyframes"].pop("x", None)
                n += 1
            ed._touch()
        bus.toast(f"Recadrage {aspect} terminé ({n} plans)", "success")
        return {"aspect": aspect, "clips": n}

    job = jobs.submit("ia", f"Recadrage intelligent {aspect}", work)
    if wait:
        job.done_event.wait(3600)
        return job.result or {"error": job.error}
    return {"jobId": job.id}


# =========================================================================== audio
@op(mutating=True, category="audio")
def enhance_voice(ed: Editor, clip_ids: list[str] | str, denoise: bool = True, voice: bool = True,
                  bass: bool = False) -> dict:
    """Améliore la voix des clips : réduction de bruit, voix claire (filtrage + compression + présence), basses."""
    if isinstance(clip_ids, str):
        clip_ids = [clip_ids]
    for cid in clip_ids:
        c = ed._clip(cid)
        fx = [f for f in (("denoise", denoise), ("voice", voice), ("bass", bass)) if f[1]]
        c["audioFx"] = [f[0] for f in fx]
    return {"clips": len(clip_ids)}


@op(mutating=True, category="ia")
def add_beat_markers(ed: Editor, media_id: str, every: int = 4, start: float | None = None) -> dict:
    """Place des marqueurs sur les temps forts d'une musique (tous les `every` temps), pour caler les coupes."""
    m = ed._media(media_id)
    res = analysis.detect_beats(m["path"])
    beats = res["beats"]
    if not beats:
        raise ValueError("Aucun rythme détecté.")
    clip = next((c for c in ed.project["clips"].values() if c.get("mediaId") == m["id"]), None)
    offset = float(start) if start is not None else (clip["start"] - clip["in"] if clip else 0.0)
    marks = beats[::max(1, int(every))]
    for i, b in enumerate(marks):
        Editor.add_marker(ed, offset + b, "" if i % 4 else f"♪ {i // 4 + 1}", "#3bceac")
    return {"bpm": res["bpm"], "markers": len(marks)}


# =========================================================================== page d'accueil
def _quick_get(url: str, timeout: float = 0.6) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def project_thumb_path(path: str) -> Path:
    import hashlib
    return config.CACHE_DIR / "projects" / (hashlib.sha1(os.path.abspath(path).lower().encode()).hexdigest()[:16] + ".jpg")


def make_project_thumb(ed: Editor) -> None:
    """Miniature du projet (image à 1/3 de la durée), générée en arrière-plan à l'enregistrement."""
    p = ed.project
    if not p.get("path") or project_duration(p) <= 0:
        return
    import copy
    snap = copy.deepcopy(p)
    out = project_thumb_path(p["path"])
    out.parent.mkdir(parents=True, exist_ok=True)

    def work(job):
        renderer.snapshot(snap, project_duration(snap) / 3, str(out), 480)
        return str(out)
    jobs.submit("thumb", "Miniature du projet", work)


@op(category="accueil")
def get_home(ed: Editor) -> dict:
    """Données de la page d'accueil : projets récents (avec miniature), sauvegarde auto, état des moteurs."""
    recents = []
    for pth in config.settings.get("recent_projects", [])[:12]:
        if not os.path.isfile(pth):
            continue
        info = {"path": pth, "name": Path(pth).stem, "modified": os.path.getmtime(pth)}
        try:
            d = json.loads(Path(pth).read_text("utf-8"))
            info["name"] = d.get("name") or info["name"]
            s = d.get("settings", {})
            info["format"] = f"{s.get('width')}×{s.get('height')}"
            info["clips"] = len(d.get("clips", {}))
            info["duration"] = round(max((c["start"] + c["duration"] for c in d.get("clips", {}).values()), default=0), 1)
        except Exception:
            pass
        th = project_thumb_path(pth)
        if th.exists():
            info["thumb"] = str(th)
        recents.append(info)
    auto = None
    la = config.latest_autosave()
    if la:
        auto = {"modified": os.path.getmtime(la)}
    s = config.settings
    from ..integrations import blender
    engines = {
        "ffmpeg": bool(config.FFMPEG),
        "ollama": _quick_get(str(s.get("ollama_url", "")).rstrip("/") + "/api/version"),
        "llamacpp": _quick_get(str(s.get("llamacpp_url", "")).rstrip("/") + "/health"),
        "voicebox": (Path(s.get("voices_dir", "")) / "moteur" / "voicebox-server.exe").exists(),
        "blender": bool(blender.find_blender()),
        "aiEngine": s.get("ai_engine"),
    }
    return {"version": __version__, "recents": recents, "autosave": auto, "engines": engines,
            "showHome": s.get("show_home", True), "hasContent": bool(ed.project["clips"]) or bool(ed.project["media"])}


@op(category="accueil")
def new_project_from_template(ed: Editor, template: str = "youtube", name: str | None = None) -> dict:
    """Nouveau projet à partir d'un modèle : youtube, short (9:16), square (1:1), cinema (21:9), 4k, podcast."""
    t = {"youtube": (1920, 1080, 30, "Vidéo YouTube"), "short": (1080, 1920, 30, "Short vertical"),
         "square": (1080, 1080, 30, "Post carré"), "cinema": (2560, 1080, 24, "Film 21:9"),
         "4k": (3840, 2160, 30, "Projet 4K"), "podcast": (1920, 1080, 30, "Podcast vidéo")}.get(template)
    if not t:
        raise ValueError("Modèle inconnu")
    r = ed.call("new_project", {"name": name or t[3], "width": t[0], "height": t[1], "fps": t[2]})
    if template == "podcast":
        ed.call("add_track", {"kind": "audio", "name": "Invité"})
    return r
