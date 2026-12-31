"""Opérations de génération (3D, particules, fonds, titres 3D) exposées à l'UI et à l'IA."""
from __future__ import annotations

from typing import Callable

from ..core import media as media_mod
from ..core.editor import Editor, op
from ..core.events import bus
from ..core.jobs import jobs
from ..core.project import clip_end, clips_on_track, make_clip
from . import fx, scene3d


def _run_generator(ed: Editor, label: str, kind: str, spec: dict, fn: Callable[[dict, object], str],
                   add_to_timeline: bool, start: float | None, track: str, wait: bool) -> dict:
    s = ed.project["settings"]
    spec = dict(spec)
    spec.setdefault("width", s["width"])
    spec.setdefault("height", s["height"])
    spec.setdefault("fps", s["fps"])
    at = ed.playhead if start is None else float(start)

    def work(job):
        path = fn(spec, job)
        m = media_mod.describe(path, generated={"kind": kind, "spec": spec, "alpha": path.endswith(".webm")})
        m["name"] = f"{label} — {m['name']}"
        result = {"mediaId": m["id"], "path": path}
        with ed.lock:
            ed._push_undo()
            ed.project["media"][m["id"]] = m
            if add_to_timeline:
                if track == "background":
                    tr = next(t for t in reversed(ed.project["tracks"]) if t["kind"] == "video")
                    busy = any(not (c["start"] >= at + m["duration"] or clip_end(c) <= at)
                               for c in clips_on_track(ed.project, tr["id"]))
                    if busy:
                        tr = Editor.add_track(ed, "video", None, len([t for t in ed.project["tracks"]]))
                        # piste ajoutée sous les autres pistes vidéo
                        tracks = ed.project["tracks"]
                        tracks.remove(tr)
                        last_video = max(i for i, t in enumerate(tracks) if t["kind"] == "video")
                        tracks.insert(last_video + 1, tr)
                else:
                    tr = ed._pick_track("video", at, at + m["duration"])
                    vids = [t for t in ed.project["tracks"] if t["kind"] == "video"]
                    if tr is vids[-1] and any(c["trackId"] == tr["id"] for c in ed.project["clips"].values()):
                        tr = Editor.add_track(ed, "video")
                c = make_clip(type="video", mediaId=m["id"], trackId=tr["id"], start=round(at, 4),
                              duration=m["duration"], name=m["name"])
                ed.project["clips"][c["id"]] = c
                result["clipId"] = c["id"]
            ed._touch()
        ed._prepare_media(m["id"])
        bus.log("generator", f"{label} généré : {path}")
        bus.toast(f"{label} généré", "success")
        return result

    job = jobs.submit("generator", f"Génération : {label}", work, heavy=False)
    if wait:
        job.done_event.wait(3600)
        if job.status != "done":
            raise RuntimeError(job.error or "Génération interrompue")
        return job.result
    return {"jobId": job.id}


@op(category="génération")
def generate_3d(ed: Editor, scene: dict, add_to_timeline: bool = True, start: float | None = None,
                wait: bool = True) -> dict:
    """Génère une scène 3D animée (vidéo à fond transparent) et l'ajoute au projet.

    scene = {"duration": 5, "background": null|"#hex"|{"gradient": [c1, c2]},
             "camera": {"distance": 6, "height": 1.2, "fov": 45, "orbit": 20 (°/s)},
             "lights": [{"direction": [x,y,z], "color": "#fff", "intensity": 1}], "ambient": 0.22, "glow": false,
             "objects": [{"shape": "cube|sphere|torus|cylinder|cone|pyramid|plane|icosphere|torusknot|ring|model",
                          "path": "(pour model : .obj/.stl/.glb/.ply)", "color": "#7c5cff", "position": [x,y,z],
                          "rotation": [rx,ry,rz], "scale": 1, "spin": [°/s x,y,z], "bounce": 0.5, "float": 0.2,
                          "appear": 0.6 (s, apparition élastique), "metallic": 0.3, "wireframe": false}]}
    """
    return _run_generator(ed, "Scène 3D", "scene3d", scene, scene3d.render_scene, add_to_timeline, start,
                          "background" if scene.get("background") else "overlay", wait)


@op(category="génération")
def generate_particles(ed: Editor, type: str = "snow", duration: float = 5.0, count: int | None = None,
                       colors: list[str] | None = None, speed: float = 1.0, add_to_timeline: bool = True,
                       start: float | None = None, wait: bool = True) -> dict:
    """Génère un calque de particules transparent : snow, confetti, sparks, bokeh, stars, rain, fireflies, bubbles, dust."""
    spec = {"type": type, "duration": duration, "speed": speed}
    if count:
        spec["count"] = count
    if colors:
        spec["colors"] = colors
    return _run_generator(ed, f"Particules {type}", "particles", spec, fx.render_particles, add_to_timeline, start,
                          "overlay", wait)


@op(category="génération")
def generate_background(ed: Editor, type: str = "gradient", duration: float = 5.0, colors: list[str] | None = None,
                        speed: float = 1.0, add_to_timeline: bool = True, start: float | None = None,
                        wait: bool = True) -> dict:
    """Génère un fond animé : gradient, aurora, synthwave, plasma, starfield, waves (couleurs personnalisables)."""
    spec = {"type": type, "duration": duration, "speed": speed}
    if colors:
        spec["colors"] = colors
    return _run_generator(ed, f"Fond {type}", "background", spec, fx.render_background, add_to_timeline, start,
                          "background", wait)


@op(category="génération")
def generate_title3d(ed: Editor, text: str, duration: float = 4.0, color: str = "#ffffff", side_color: str = "#7c5cff",
                     font: str = "Impact", size: int = 200, depth: int = 24, animation: str = "rise",
                     add_to_timeline: bool = True, start: float | None = None, wait: bool = True) -> dict:
    """Génère un titre 3D extrudé animé (rise | zoom | none) sur fond transparent."""
    spec = {"text": text, "duration": duration, "color": color, "sideColor": side_color, "font": font,
            "size": size, "depth": depth, "animation": animation}
    return _run_generator(ed, "Titre 3D", "title3d", spec, fx.render_title3d, add_to_timeline, start, "overlay", wait)


@op(category="génération")
def list_generators(ed: Editor) -> dict:
    """Types disponibles pour les générateurs."""
    return {"particles": fx.PARTICLE_TYPES, "backgrounds": fx.BACKGROUND_TYPES,
            "shapes3d": ["cube", "sphere", "torus", "cylinder", "cone", "pyramid", "plane", "icosphere", "torusknot",
                         "ring", "model"], "title3dAnimations": ["rise", "zoom", "none"]}
