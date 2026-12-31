"""Modèle de données d'un projet de montage (sérialisable en JSON).

Conventions :
  * temps en secondes (float) ;
  * `tracks` est ordonné de haut en bas comme dans la timeline ; les pistes visuelles
    sont composées de bas en haut (la piste la plus haute est affichée au premier plan) ;
  * un clip occupe [start, start + duration] sur la timeline et lit la source à partir de `in`
    à la vitesse `speed` (donc duration * speed secondes de source).
"""
from __future__ import annotations

import copy
import time
import uuid

from .effects import DEFAULT_TEXT

PROJECT_VERSION = 1


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def new_project(name: str = "Projet sans titre", width: int = 1920, height: int = 1080, fps: float = 30) -> dict:
    p = {
        "id": new_id("prj"),
        "version": PROJECT_VERSION,
        "name": name,
        "path": None,
        "created": time.time(),
        "modified": time.time(),
        "settings": {"width": width, "height": height, "fps": fps, "background": "#000000", "sampleRate": 48000},
        "media": {},
        "tracks": [],
        "clips": {},
        "markers": [],
        "inPoint": None,
        "outPoint": None,
    }
    p["tracks"] = [
        make_track("text", "Texte 1"),
        make_track("video", "Vidéo 2"),
        make_track("video", "Vidéo 1"),
        make_track("audio", "Audio 1"),
        make_track("audio", "Musique"),
    ]
    return p


def make_track(kind: str, name: str) -> dict:
    if kind not in ("video", "audio", "text"):
        raise ValueError("Type de piste invalide (video | audio | text)")
    return {"id": new_id("trk"), "kind": kind, "name": name, "muted": False, "hidden": False,
            "locked": False, "volume": 1.0, "height": 64 if kind != "text" else 44}


def make_clip(**kw) -> dict:
    clip = {
        "id": new_id("clp"),
        "trackId": None,
        "mediaId": None,
        "type": "video",          # video | image | audio | text | color
        "name": "",
        "start": 0.0,
        "duration": 5.0,
        "in": 0.0,
        "speed": 1.0,
        "volume": 1.0,
        "muted": False,
        "opacity": 1.0,
        "fit": "fit",             # fit | fill | stretch | none
        "transform": {"x": 0.0, "y": 0.0, "scale": 1.0, "rotation": 0.0},
        "crop": {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0},
        "effects": [],
        "transitionIn": None,     # {"type": "fade", "duration": 0.6}
        "fadeIn": 0.0,
        "fadeOut": 0.0,
        "audioFadeIn": 0.0,
        "audioFadeOut": 0.0,
        "keyframes": {},          # prop -> [{"t": local_t, "v": value, "ease": "linear|ease|hold"}]
        "color": "#1e1e2e",
        "text": None,
        "label": "",
    }
    for k, v in kw.items():
        if k in ("transform", "crop") and isinstance(v, dict):
            clip[k].update(v)
        else:
            clip[k] = v
    if clip["type"] == "text":
        t = copy.deepcopy(DEFAULT_TEXT)
        t.update(kw.get("text") or {})
        clip["text"] = t
    return clip


def clip_end(c: dict) -> float:
    return c["start"] + c["duration"]


def project_duration(p: dict) -> float:
    return max((clip_end(c) for c in p["clips"].values()), default=0.0)


def track_by_id(p: dict, tid: str) -> dict | None:
    return next((t for t in p["tracks"] if t["id"] == tid), None)


def clips_on_track(p: dict, tid: str) -> list[dict]:
    return sorted((c for c in p["clips"].values() if c["trackId"] == tid), key=lambda c: c["start"])


def visual_tracks_bottom_up(p: dict) -> list[dict]:
    return [t for t in reversed(p["tracks"]) if t["kind"] in ("video", "text")]


def summarize(p: dict) -> dict:
    """Résumé compact du projet, pratique pour l'IA."""
    tracks = []
    for t in p["tracks"]:
        clips = []
        for c in clips_on_track(p, t["id"]):
            m = p["media"].get(c.get("mediaId") or "", {})
            d = {"id": c["id"], "type": c["type"], "start": round(c["start"], 3), "end": round(clip_end(c), 3),
                 "duration": round(c["duration"], 3), "in": round(c["in"], 3), "speed": c["speed"]}
            if m:
                d["media"] = m.get("name")
                d["mediaId"] = m.get("id")
            if c["type"] == "text" and c.get("text"):
                d["text"] = c["text"]["content"][:80]
            if c["effects"]:
                d["effects"] = [e["type"] for e in c["effects"]]
            if c.get("transitionIn"):
                d["transitionIn"] = c["transitionIn"]
            if c.get("keyframes"):
                d["keyframes"] = list(c["keyframes"].keys())
            if c["volume"] != 1 or c["muted"]:
                d["volume"] = 0 if c["muted"] else c["volume"]
            clips.append(d)
        tracks.append({"id": t["id"], "name": t["name"], "kind": t["kind"], "muted": t["muted"],
                       "hidden": t["hidden"], "clips": clips})
    return {
        "name": p["name"], "path": p.get("path"), "settings": p["settings"],
        "duration": round(project_duration(p), 3),
        "media": [{"id": m["id"], "name": m["name"], "kind": m["kind"], "duration": round(m.get("duration", 0), 3),
                   "width": m.get("width"), "height": m.get("height"), "hasAudio": m.get("hasAudio"),
                   "analyzed": bool(m.get("analysis")), "transcribed": bool(m.get("transcript"))}
                  for m in p["media"].values()],
        "tracks": tracks,
        "markers": p["markers"],
    }


def migrate(p: dict) -> dict:
    """Complète un projet chargé avec les champs manquants (compatibilité ascendante)."""
    base = new_project()
    for k, v in base.items():
        p.setdefault(k, v)
    for k, v in base["settings"].items():
        p["settings"].setdefault(k, v)
    for c in p["clips"].values():
        ref = make_clip(type=c.get("type", "video"))
        for k, v in ref.items():
            if k not in c:
                c[k] = v
    for t in p["tracks"]:
        ref = make_track(t.get("kind", "video"), t.get("name", ""))
        for k, v in ref.items():
            t.setdefault(k, v)
    return p
