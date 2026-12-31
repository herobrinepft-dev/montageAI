"""Éditeur : source de vérité du projet et API unique.

Toutes les actions — qu'elles viennent de l'interface (JavaScript), de l'IA via MCP
ou d'un plugin — passent par les opérations enregistrées ici (`@op`). Cela garantit
que Claude et l'utilisateur voient et modifient exactement le même projet, en direct,
avec annuler/rétablir.
"""
from __future__ import annotations

import copy
import inspect
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .. import config
from . import media as media_mod
from . import renderer
from .effects import (EFFECTS, LOOKS, TEXT_PRESETS, TRANSITIONS, catalog, effect_defaults)
from .events import bus
from .jobs import jobs
from .project import (clip_end, clips_on_track, make_clip, make_track, migrate, new_id, new_project,
                      project_duration, summarize, track_by_id)

OPS: dict[str, dict] = {}


def op(mutating: bool = False, name: str | None = None, category: str = "general"):
    """Déclare une opération publique de l'éditeur (UI, MCP, plugins)."""
    def deco(fn: Callable):
        OPS[name or fn.__name__] = {"fn": fn, "mutating": mutating, "category": category,
                                    "doc": inspect.getdoc(fn) or "", "signature": str(inspect.signature(fn))}
        fn._op_mutating = mutating
        return fn
    return deco


def _deep_merge(dst: dict, src: dict) -> dict:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst


class Editor:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.project = new_project()
        self.undo_stack: list[str] = []
        self.redo_stack: list[str] = []
        self.dirty = False
        self.playhead = 0.0
        self.selection: list[str] = []
        self.extra_ops: dict[str, dict] = {}   # opérations ajoutées par plugins
        self._emit_scheduled = False
        threading.Thread(target=self._autosave_loop, daemon=True).start()

    # ================================================================== infrastructure
    def call(self, method: str, params: dict | None = None, source: str = "ui") -> Any:
        params = params or {}
        spec = OPS.get(method) or self.extra_ops.get(method)
        if not spec:
            raise ValueError(f"Opération inconnue : {method}")
        fn = spec["fn"]
        if source == "mcp":
            bus.log("mcp", f"{method}({_short(params)})")
        if spec["mutating"]:
            with self.lock:
                self._push_undo()
                try:
                    result = fn(self, **params)
                except Exception:
                    # annule la capture si l'opération échoue
                    snap = self.undo_stack.pop()
                    self.project = json.loads(snap)
                    raise
                self._touch()
            return result
        return fn(self, **params)

    def _push_undo(self) -> None:
        self.undo_stack.append(json.dumps(self.project))
        if len(self.undo_stack) > 150:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def _touch(self, emit: bool = True) -> None:
        self.project["modified"] = time.time()
        self.dirty = True
        if emit:
            self.emit_project()

    def emit_project(self) -> None:
        bus.emit("project", self.state())

    def state(self) -> dict:
        return {"project": self.project, "canUndo": bool(self.undo_stack), "canRedo": bool(self.redo_stack),
                "dirty": self.dirty, "duration": project_duration(self.project)}

    def mutate_bg(self, fn: Callable[[dict], Any]) -> Any:
        """Mutation depuis une tâche de fond (sans entrée d'annulation)."""
        with self.lock:
            r = fn(self.project)
            self._touch()
            return r

    def _clip(self, clip_id: str) -> dict:
        c = self.project["clips"].get(clip_id)
        if not c:
            raise ValueError(f"Clip introuvable : {clip_id}")
        return c

    def _media(self, media_id: str) -> dict:
        m = self.project["media"].get(media_id)
        if not m:
            # tolérance : accepter un nom de fichier
            m = next((x for x in self.project["media"].values() if x["name"] == media_id), None)
        if not m:
            raise ValueError(f"Média introuvable : {media_id}")
        return m

    def _track(self, track_id: str) -> dict:
        t = track_by_id(self.project, track_id)
        if not t:
            t = next((x for x in self.project["tracks"] if x["name"] == track_id), None)
        if not t:
            raise ValueError(f"Piste introuvable : {track_id}")
        return t

    def _fps(self) -> float:
        return float(self.project["settings"]["fps"])

    def _snap_t(self, t: float) -> float:
        fps = self._fps()
        return round(max(0.0, float(t)) * fps) / fps

    def _autosave_loop(self) -> None:
        while True:
            time.sleep(max(15, int(config.settings.get("autosave_seconds", 60))))
            if self.dirty and self.project["clips"]:
                try:
                    with self.lock:
                        data = json.dumps(self.project, ensure_ascii=False)
                    config.AUTOSAVE_DIR.mkdir(parents=True, exist_ok=True)
                    (config.AUTOSAVE_DIR / f"{self.project['id']}.mvproj").write_text(data, "utf-8")
                    for old in sorted(config.AUTOSAVE_DIR.glob("*.mvproj"), key=lambda f: f.stat().st_mtime)[:-10]:
                        old.unlink(missing_ok=True)      # garde les 10 plus récentes
                except Exception:
                    pass

    # ================================================================== projet
    @op(category="projet")
    def get_state(self) -> dict:
        """État complet du projet (pour l'interface)."""
        return self.state()

    @op(category="projet")
    def get_summary(self) -> dict:
        """Résumé lisible du projet : réglages, médias, pistes et clips avec leurs temps."""
        return summarize(self.project)

    @op(category="projet")
    def get_catalog(self) -> dict:
        """Catalogue des effets, looks, transitions, animations de texte et préréglages d'export."""
        c = catalog()
        c["exportPresets"] = renderer.EXPORT_PRESETS
        c["textPresetsFull"] = TEXT_PRESETS
        return c

    @op(mutating=True, category="projet")
    def new_project(self, name: str = "Projet sans titre", width: int = 1920, height: int = 1080, fps: float = 30) -> dict:
        """Crée un nouveau projet vide (la résolution et les FPS peuvent être choisis)."""
        self.project = new_project(name, int(width), int(height), float(fps))
        self.undo_stack.clear()
        self.dirty = False
        return {"id": self.project["id"]}

    @op(category="projet")
    def open_project(self, path: str) -> dict:
        """Ouvre un fichier projet .mvproj."""
        data = json.loads(Path(path).read_text("utf-8"))
        with self.lock:
            self.project = migrate(data)
            self.project["path"] = str(Path(path).resolve())
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.dirty = False
        if config.DATA_DIR.resolve() not in Path(self.project["path"]).resolve().parents:
            config.settings.add_recent(self.project["path"])     # pas les sauvegardes automatiques
        # Regénère les éléments de cache manquants (vignettes, ondes…)
        for m in list(self.project["media"].values()):
            if not os.path.exists(m["path"]):
                m["status"] = "missing"
            else:
                self._prepare_media(m["id"])
        self.emit_project()
        return {"path": self.project["path"], "name": self.project["name"]}

    @op(category="projet")
    def recover_autosave(self) -> dict:
        """Restaure la dernière sauvegarde automatique."""
        auto = config.latest_autosave()
        if not auto:
            raise ValueError("Aucune sauvegarde automatique disponible.")
        r = self.open_project(str(auto))
        self.project["path"] = None
        self.dirty = True
        self.emit_project()
        return r

    @op(category="projet")
    def save_project(self, path: str | None = None) -> dict:
        """Enregistre le projet (chemin facultatif si déjà enregistré)."""
        with self.lock:
            target = path or self.project.get("path")
            if not target:
                safe = "".join(ch for ch in self.project["name"] if ch.isalnum() or ch in " -_") or "projet"
                target = str(config.PROJECTS_DIR / f"{safe}.mvproj")
            if not target.lower().endswith(".mvproj"):
                target += ".mvproj"
            self.project["path"] = os.path.abspath(target)
            if self.project["name"] == "Projet sans titre":
                self.project["name"] = Path(target).stem
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target).write_text(json.dumps(self.project, ensure_ascii=False, indent=1), "utf-8")
            self.dirty = False
        config.settings.add_recent(self.project["path"])
        self.emit_project()
        bus.toast(f"Projet enregistré : {Path(target).name}", "success")
        try:
            from ..ai.features import make_project_thumb
            make_project_thumb(self)
        except Exception:
            pass
        return {"path": self.project["path"]}

    @op(mutating=True, category="projet")
    def set_project_settings(self, width: int | None = None, height: int | None = None, fps: float | None = None,
                             background: str | None = None, name: str | None = None) -> dict:
        """Modifie la résolution (ex: 1920x1080, 1080x1920 vertical), les FPS, la couleur de fond ou le nom."""
        s = self.project["settings"]
        if width:
            s["width"] = int(width) - int(width) % 2
        if height:
            s["height"] = int(height) - int(height) % 2
        if fps:
            s["fps"] = float(fps)
        if background:
            s["background"] = background
        if name:
            self.project["name"] = name
        return s

    @op(category="projet")
    def undo(self) -> dict:
        """Annule la dernière opération."""
        with self.lock:
            if not self.undo_stack:
                return {"ok": False}
            self.redo_stack.append(json.dumps(self.project))
            self.project = json.loads(self.undo_stack.pop())
            self._touch()
        return {"ok": True}

    @op(category="projet")
    def redo(self) -> dict:
        """Rétablit la dernière opération annulée."""
        with self.lock:
            if not self.redo_stack:
                return {"ok": False}
            self.undo_stack.append(json.dumps(self.project))
            self.project = json.loads(self.redo_stack.pop())
            self._touch()
        return {"ok": True}

    @op(category="projet")
    def list_operations(self) -> list[dict]:
        """Liste toutes les opérations disponibles (y compris celles des plugins)."""
        out = []
        for name, spec in {**OPS, **self.extra_ops}.items():
            out.append({"name": name, "category": spec["category"], "mutating": spec["mutating"],
                        "signature": spec["signature"], "doc": spec["doc"].split("\n")[0]})
        return out

    @op(category="projet")
    def set_playhead(self, time: float) -> dict:
        """Déplace la tête de lecture (synchronisé avec l'interface)."""
        self.playhead = max(0.0, float(time))
        bus.emit("playhead", {"time": self.playhead})
        return {"time": self.playhead}

    @op(category="projet")
    def report_ui_state(self, playhead: float = 0.0, selection: list | None = None) -> dict:
        """(Interne) L'interface signale la tête de lecture et la sélection courantes."""
        self.playhead = float(playhead)
        self.selection = list(selection or [])
        return {"ok": True}

    @op(category="projet")
    def get_ui_state(self) -> dict:
        """Tête de lecture et clips sélectionnés par l'utilisateur dans l'interface."""
        return {"playhead": self.playhead, "selection": self.selection}

    # ================================================================== médias
    @op(category="médias")
    def import_media(self, paths: list[str] | str, add_to_timeline: bool = False, track_id: str | None = None) -> dict:
        """Importe des fichiers vidéo, image ou audio dans le projet. Retourne les identifiants des médias."""
        if isinstance(paths, str):
            paths = [paths]
        ids, errors = [], []
        for p in paths:
            p = os.path.abspath(os.path.expanduser(str(p)))
            if os.path.isdir(p):
                inner = [os.path.join(p, f) for f in sorted(os.listdir(p))
                         if Path(f).suffix.lower() in media_mod.ALL_EXT]
                r = self.import_media(inner, add_to_timeline, track_id)
                ids += r["mediaIds"]
                errors += r["errors"]
                continue
            existing = next((m for m in self.project["media"].values() if m["path"] == p), None)
            if existing:
                ids.append(existing["id"])
                continue
            try:
                m = media_mod.describe(p)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{Path(p).name} : {e}")
                continue
            m["status"] = "processing"
            with self.lock:
                self._push_undo()
                self.project["media"][m["id"]] = m
                self._touch()
            ids.append(m["id"])
            self._prepare_media(m["id"])
        if add_to_timeline:
            for mid in ids:
                self.call("add_clip", {"media_id": mid, "track_id": track_id})
        if errors:
            bus.toast("Import impossible : " + "; ".join(errors), "error")
        return {"mediaIds": ids, "errors": errors}

    def _prepare_media(self, media_id: str) -> None:
        m = self.project["media"].get(media_id)
        if not m:
            return
        snapshot = dict(m)

        def work(job):
            upd: dict = {}
            job.set_progress(0.05, "Vignette")
            upd["thumb"] = media_mod.make_thumb(snapshot)
            job.set_progress(0.2, "Forme d'onde")
            upd["waveform"] = media_mod.make_waveform(snapshot)
            job.set_progress(0.35, "Pellicule")
            upd["strip"] = media_mod.make_strip(snapshot)
            if config.settings.get("proxies", True) and media_mod.needs_proxy(snapshot):
                upd["proxy"] = media_mod.make_proxy(snapshot, job)
            upd["status"] = "ready"
            d = media_mod.media_cache_dir(snapshot["key"])
            upd["analysis"] = (d / "analysis.json").exists() or None
            upd["transcript"] = (d / "transcript.json").exists() or None

            def apply(p):
                if media_id in p["media"]:
                    p["media"][media_id].update(upd)
            self.mutate_bg(apply)
            return upd

        jobs.submit("import", f"Préparation de {m['name']}", work)

    @op(mutating=True, category="médias")
    def remove_media(self, media_id: str) -> dict:
        """Retire un média du projet ainsi que tous ses clips."""
        m = self._media(media_id)
        removed = [cid for cid, c in self.project["clips"].items() if c.get("mediaId") == m["id"]]
        for cid in removed:
            del self.project["clips"][cid]
        del self.project["media"][m["id"]]
        return {"removedClips": removed}

    @op(mutating=True, category="médias")
    def rename_media(self, media_id: str, name: str) -> dict:
        """Renomme un média."""
        self._media(media_id)["name"] = name
        return {"ok": True}

    @op(category="médias")
    def get_media(self, media_id: str) -> dict:
        """Métadonnées détaillées d'un média (durée, résolution, codecs, analyse disponible…)."""
        m = dict(self._media(media_id))
        return m

    @op(category="médias")
    def list_media(self) -> list[dict]:
        """Liste les médias du projet."""
        return summarize(self.project)["media"]

    # ================================================================== pistes
    @op(mutating=True, category="pistes")
    def add_track(self, kind: str = "video", name: str | None = None, index: int | None = None) -> dict:
        """Ajoute une piste (video | audio | text). Les pistes vidéo sont insérées au-dessus des autres."""
        count = sum(1 for t in self.project["tracks"] if t["kind"] == kind) + 1
        label = {"video": "Vidéo", "audio": "Audio", "text": "Texte"}[kind]
        t = make_track(kind, name or f"{label} {count}")
        tracks = self.project["tracks"]
        if index is None:
            if kind == "audio":
                index = len(tracks)
            elif kind == "text":
                index = 0
            else:
                first_video = next((i for i, x in enumerate(tracks) if x["kind"] == "video"), len(tracks))
                index = first_video
        tracks.insert(max(0, min(int(index), len(tracks))), t)
        return t

    @op(mutating=True, category="pistes")
    def remove_track(self, track_id: str) -> dict:
        """Supprime une piste et ses clips."""
        t = self._track(track_id)
        self.project["tracks"].remove(t)
        for cid in [cid for cid, c in self.project["clips"].items() if c["trackId"] == t["id"]]:
            del self.project["clips"][cid]
        return {"ok": True}

    @op(mutating=True, category="pistes")
    def update_track(self, track_id: str, props: dict) -> dict:
        """Modifie une piste : name, muted, hidden, locked, volume, height."""
        t = self._track(track_id)
        for k in ("name", "muted", "hidden", "locked", "volume", "height"):
            if k in props:
                t[k] = props[k]
        return t

    @op(mutating=True, category="pistes")
    def move_track(self, track_id: str, index: int) -> dict:
        """Change l'ordre d'une piste (0 = tout en haut)."""
        t = self._track(track_id)
        self.project["tracks"].remove(t)
        self.project["tracks"].insert(max(0, min(int(index), len(self.project["tracks"]))), t)
        return {"ok": True}

    def _pick_track(self, kind: str, start: float, end: float, preferred: str | None = None) -> dict:
        if preferred:
            return self._track(preferred)
        wanted = "audio" if kind == "audio" else ("text" if kind == "text" else "video")
        candidates = [t for t in self.project["tracks"] if t["kind"] == wanted]
        if wanted == "video":
            candidates = list(reversed(candidates))   # Vidéo 1 (la plus basse) d'abord
        for t in candidates:
            if t.get("locked"):
                continue
            if all(c["start"] >= end - 1e-6 or clip_end(c) <= start + 1e-6 for c in clips_on_track(self.project, t["id"])):
                return t
        return self.add_track(wanted)

    def _track_end(self, track_id: str) -> float:
        return max((clip_end(c) for c in clips_on_track(self.project, track_id)), default=0.0)

    # ================================================================== clips
    @op(mutating=True, category="clips")
    def add_clip(self, media_id: str, track_id: str | None = None, start: float | None = None,
                 in_point: float = 0.0, duration: float | None = None, out_point: float | None = None,
                 props: dict | None = None) -> dict:
        """Place un média sur la timeline.

        - start : position sur la timeline (par défaut : à la fin de la piste choisie)
        - in_point / out_point : portion de la source à utiliser (secondes)
        - duration : durée sur la timeline (images : 5 s par défaut)
        - props : propriétés supplémentaires (volume, speed, transform, effects, …)
        """
        m = self._media(media_id)
        ctype = {"image": "image", "audio": "audio"}.get(m["kind"], "video")
        speed = float((props or {}).get("speed", 1.0))
        in_point = max(0.0, float(in_point or 0))
        if ctype == "image":
            dur = float(duration or 5.0)
        else:
            src_len = max(0.04, float(m.get("duration") or 0))
            out = float(out_point) if out_point is not None else src_len
            out = min(out, src_len)
            dur = float(duration) if duration else max(0.04, (out - in_point) / speed)
            dur = min(dur, max(0.04, (src_len - in_point) / speed))
        if track_id:
            t = self._track(track_id)
            st = self._track_end(t["id"]) if start is None else float(start)
        else:
            if start is None:
                cands = [x for x in self.project["tracks"] if x["kind"] == ("audio" if ctype == "audio" else "video")]
                t = (list(reversed(cands))[0] if ctype != "audio" else cands[0]) if cands else self.add_track(
                    "audio" if ctype == "audio" else "video")
                st = self._track_end(t["id"])
            else:
                st = float(start)
                t = self._pick_track("audio" if ctype == "audio" else "video", st, st + dur)
        if (t["kind"] == "audio") != (ctype == "audio"):
            raise ValueError("Type de piste incompatible avec ce média (audio sur piste audio, visuel sur piste vidéo).")
        c = make_clip(type=ctype, mediaId=m["id"], trackId=t["id"], start=self._snap_t(st), duration=dur,
                      name=m["name"])
        c["in"] = in_point
        if props:
            _deep_merge(c, copy.deepcopy(props))
        self.project["clips"][c["id"]] = c
        return {"clipId": c["id"], "trackId": t["id"], "start": c["start"], "duration": c["duration"]}

    @op(mutating=True, category="clips")
    def add_text(self, content: str, start: float | None = None, duration: float = 4.0, track_id: str | None = None,
                 preset: str | None = None, style: dict | None = None) -> dict:
        """Ajoute un texte/titre/sous-titre.

        style : font, size (px en résolution projet), bold, color (#hex), stroke, strokeColor, shadow, bg,
        bgOpacity, align (left|center|right), x/y (0..1, centre du bloc), anim (none|fade|slideup|slidedown|pop|typewriter),
        animDuration, glow. preset : title | subtitle | lowerthird | caption | credits | neon.
        """
        text: dict = {}
        if preset:
            if preset not in TEXT_PRESETS:
                raise ValueError(f"Préréglage inconnu. Choix : {', '.join(TEXT_PRESETS)}")
            text.update(copy.deepcopy(TEXT_PRESETS[preset]["text"]))
        text.update(style or {})
        text["content"] = content
        st = self.playhead if start is None else float(start)
        dur = float(duration)
        if track_id:
            t = self._track(track_id)
        else:
            t = self._pick_track("text", st, st + dur)
        c = make_clip(type="text", trackId=t["id"], start=self._snap_t(st), duration=dur, text=text,
                      name=content.split("\n")[0][:40])
        self.project["clips"][c["id"]] = c
        return {"clipId": c["id"], "trackId": t["id"]}

    @op(mutating=True, category="clips")
    def add_color(self, color: str = "#000000", start: float | None = None, duration: float = 3.0,
                  track_id: str | None = None) -> dict:
        """Ajoute un plan de couleur unie (fond, écran noir, carton)."""
        st = self.playhead if start is None else float(start)
        t = self._track(track_id) if track_id else self._pick_track("video", st, st + float(duration))
        c = make_clip(type="color", trackId=t["id"], start=self._snap_t(st), duration=float(duration), color=color,
                      name=f"Couleur {color}")
        self.project["clips"][c["id"]] = c
        return {"clipId": c["id"], "trackId": t["id"]}

    @op(mutating=True, category="clips")
    def update_clip(self, clip_id: str, props: dict) -> dict:
        """Modifie les propriétés d'un clip (fusion profonde).

        Exemples : {"volume": 0.5}, {"speed": 2}, {"opacity": 0.8}, {"transform": {"scale": 1.2, "x": 100}},
        {"fit": "fill"}, {"fadeIn": 0.5, "fadeOut": 1}, {"audioFadeOut": 2}, {"text": {"content": "…", "color": "#ff0"}},
        {"crop": {"left": 0.1}}, {"muted": true}, {"color": "#222"}.
        """
        c = self._clip(clip_id)
        props = dict(props)
        if "speed" in props:
            new_speed = max(0.05, float(props["speed"]))
            old = float(c.get("speed") or 1)
            if "duration" not in props and c["type"] in ("video", "audio"):
                props["duration"] = c["duration"] * old / new_speed
            props["speed"] = new_speed
        for k in ("id",):
            props.pop(k, None)
        _deep_merge(c, props)
        if "start" in props:
            c["start"] = self._snap_t(c["start"])
        c["duration"] = max(1.0 / self._fps(), float(c["duration"]))
        return c

    @op(mutating=True, category="clips")
    def update_clips(self, clip_ids: list[str], props: dict) -> dict:
        """Applique les mêmes propriétés à plusieurs clips."""
        for cid in clip_ids:
            Editor.update_clip(self, cid, props)
        return {"count": len(clip_ids)}

    @op(mutating=True, category="clips")
    def move_clip(self, clip_id: str, start: float, track_id: str | None = None) -> dict:
        """Déplace un clip dans le temps et/ou vers une autre piste compatible."""
        c = self._clip(clip_id)
        if track_id and track_id != c["trackId"]:
            t = self._track(track_id)
            visual = c["type"] != "audio"
            if (t["kind"] == "audio") == visual:
                raise ValueError("Piste incompatible avec ce type de clip.")
            c["trackId"] = t["id"]
        c["start"] = self._snap_t(start)
        return {"clipId": c["id"], "start": c["start"], "trackId": c["trackId"]}

    @op(mutating=True, category="clips")
    def move_clips(self, moves: list[dict]) -> dict:
        """Déplace plusieurs clips : [{"clip_id", "start", "track_id"?}, …]."""
        for mv in moves:
            Editor.move_clip(self, mv["clip_id"], mv["start"], mv.get("track_id"))
        return {"count": len(moves)}

    @op(mutating=True, category="clips")
    def trim_clip(self, clip_id: str, start: float | None = None, end: float | None = None) -> dict:
        """Rogne un clip en fixant ses nouvelles bornes sur la timeline (le point d'entrée source suit)."""
        c = self._clip(clip_id)
        m = self.project["media"].get(c.get("mediaId") or "")
        speed = float(c.get("speed") or 1)
        old_start, old_end = c["start"], clip_end(c)
        ns = self._snap_t(old_start if start is None else start)
        ne = self._snap_t(old_end if end is None else end)
        if c["type"] in ("video", "audio") and m:
            # Limites de la source
            min_start = old_start - c["in"] / speed
            ns = max(ns, min_start)
            max_end = ns + (m["duration"] - (c["in"] + (ns - old_start) * speed)) / speed
            ne = min(ne, max_end)
            c["in"] = max(0.0, c["in"] + (ns - old_start) * speed)
        if ne - ns < 1.0 / self._fps():
            raise ValueError("Durée trop courte.")
        c["start"], c["duration"] = ns, ne - ns
        # Les keyframes restent ancrées au contenu
        shift = ns - old_start
        if abs(shift) > 1e-9:
            for kfs in c.get("keyframes", {}).values():
                for k in kfs:
                    k["t"] = k["t"] - shift
        return {"clipId": c["id"], "start": c["start"], "duration": c["duration"], "in": c["in"]}

    @op(mutating=True, category="clips")
    def split_clip(self, clip_id: str, time: float) -> dict:
        """Coupe un clip en deux au temps donné (temps de la timeline). Renvoie l'id du second morceau."""
        c = self._clip(clip_id)
        t = self._snap_t(time)
        if not (c["start"] + 1e-3 < t < clip_end(c) - 1e-3):
            raise ValueError("Le temps de coupe doit être à l'intérieur du clip.")
        left = t - c["start"]
        right = copy.deepcopy(c)
        right["id"] = new_id("clp")
        right["start"] = t
        right["duration"] = c["duration"] - left
        right["in"] = c["in"] + left * float(c.get("speed") or 1)
        right["transitionIn"] = None
        right["fadeIn"] = 0.0
        right["audioFadeIn"] = 0.0
        c["duration"] = left
        c["fadeOut"] = 0.0
        c["audioFadeOut"] = 0.0
        for kfs in right.get("keyframes", {}).values():
            for k in kfs:
                k["t"] -= left
        self.project["clips"][right["id"]] = right
        return {"left": c["id"], "right": right["id"]}

    @op(mutating=True, category="clips")
    def split_at(self, time: float, track_ids: list[str] | None = None) -> dict:
        """Coupe tous les clips (ou ceux des pistes données) traversés par le temps donné."""
        out = []
        for c in list(self.project["clips"].values()):
            if track_ids and c["trackId"] not in track_ids:
                continue
            t = track_by_id(self.project, c["trackId"])
            if t and t.get("locked"):
                continue
            if c["start"] + 1e-3 < time < clip_end(c) - 1e-3:
                out.append(Editor.split_clip(self, c["id"], time))
        return {"splits": out}

    @op(mutating=True, category="clips")
    def delete_clips(self, clip_ids: list[str] | str, ripple: bool = False) -> dict:
        """Supprime des clips. ripple=true referme l'espace laissé sur la piste."""
        if isinstance(clip_ids, str):
            clip_ids = [clip_ids]
        for cid in clip_ids:
            c = self.project["clips"].pop(cid, None)
            if c and ripple:
                gap = c["duration"]
                for o in self.project["clips"].values():
                    if o["trackId"] == c["trackId"] and o["start"] >= c["start"] - 1e-6:
                        o["start"] = self._snap_t(o["start"] - gap)
        return {"deleted": clip_ids}

    @op(mutating=True, category="clips")
    def duplicate_clip(self, clip_id: str, start: float | None = None) -> dict:
        """Duplique un clip (placé juste après par défaut)."""
        c = self._clip(clip_id)
        d = copy.deepcopy(c)
        d["id"] = new_id("clp")
        d["start"] = self._snap_t(clip_end(c) if start is None else start)
        self.project["clips"][d["id"]] = d
        return {"clipId": d["id"]}

    @op(mutating=True, category="clips")
    def close_gaps(self, track_id: str | None = None) -> dict:
        """Supprime les espaces vides entre les clips (une piste ou toutes)."""
        tracks = [self._track(track_id)] if track_id else self.project["tracks"]
        for t in tracks:
            pos = 0.0
            for c in clips_on_track(self.project, t["id"]):
                overlap = c["start"] < pos - 1e-6 or (c.get("transitionIn") and c["start"] < pos + 1e-6)
                if c.get("transitionIn") and pos > 0:
                    td = float(c["transitionIn"].get("duration", 0))
                    c["start"] = self._snap_t(max(0.0, pos - td))
                elif not overlap:
                    c["start"] = self._snap_t(pos)
                pos = clip_end(c)
        return {"ok": True}

    @op(mutating=True, category="clips")
    def detach_audio(self, clip_id: str) -> dict:
        """Sépare l'audio d'un clip vidéo sur une piste audio (la vidéo est rendue muette)."""
        c = self._clip(clip_id)
        m = self.project["media"].get(c.get("mediaId") or "")
        if c["type"] != "video" or not m or not m.get("hasAudio"):
            raise ValueError("Ce clip ne contient pas d'audio détachable.")
        t = self._pick_track("audio", c["start"], clip_end(c))
        a = make_clip(type="audio", mediaId=m["id"], trackId=t["id"], start=c["start"], duration=c["duration"],
                      name=m["name"] + " (audio)")
        a["in"], a["speed"], a["volume"] = c["in"], c["speed"], c["volume"]
        self.project["clips"][a["id"]] = a
        c["muted"] = True
        return {"audioClipId": a["id"]}

    @op(category="clips")
    def get_clip(self, clip_id: str) -> dict:
        """Toutes les propriétés d'un clip."""
        return self._clip(clip_id)

    @op(category="clips")
    def clips_at(self, time: float) -> list[dict]:
        """Clips présents au temps donné."""
        return [c for c in self.project["clips"].values() if c["start"] <= time < clip_end(c)]

    @op(mutating=True, category="clips")
    def clear_timeline(self) -> dict:
        """Supprime tous les clips de la timeline (les médias restent importés)."""
        n = len(self.project["clips"])
        self.project["clips"] = {}
        self.project["markers"] = []
        return {"deleted": n}

    # ================================================================== effets & transitions
    @op(mutating=True, category="effets")
    def add_effect(self, clip_ids: list[str] | str, effect: str, params: dict | None = None) -> dict:
        """Ajoute un effet à un ou plusieurs clips. Voir get_catalog() pour la liste des effets et paramètres."""
        if isinstance(clip_ids, str):
            clip_ids = [clip_ids]
        base = effect_defaults(effect)
        base.update(params or {})
        for cid in clip_ids:
            c = self._clip(cid)
            existing = next((e for e in c["effects"] if e["type"] == effect), None)
            if existing:
                existing["params"] = dict(base)
            else:
                c["effects"].append({"id": new_id("fx"), "type": effect, "params": dict(base), "enabled": True})
        return {"ok": True}

    @op(mutating=True, category="effets")
    def update_effect(self, clip_id: str, effect_id: str, params: dict | None = None, enabled: bool | None = None) -> dict:
        """Modifie les paramètres d'un effet existant d'un clip (effect_id ou type d'effet)."""
        c = self._clip(clip_id)
        e = next((e for e in c["effects"] if e["id"] == effect_id or e["type"] == effect_id), None)
        if not e:
            raise ValueError("Effet introuvable sur ce clip.")
        if params:
            e["params"].update(params)
        if enabled is not None:
            e["enabled"] = bool(enabled)
        return e

    @op(mutating=True, category="effets")
    def remove_effect(self, clip_id: str, effect_id: str) -> dict:
        """Retire un effet d'un clip (effect_id ou type d'effet)."""
        c = self._clip(clip_id)
        c["effects"] = [e for e in c["effects"] if e["id"] != effect_id and e["type"] != effect_id]
        return {"ok": True}

    @op(mutating=True, category="effets")
    def reorder_effect(self, clip_id: str, effect_id: str, index: int) -> dict:
        """Change l'ordre d'application d'un effet."""
        c = self._clip(clip_id)
        e = next(e for e in c["effects"] if e["id"] == effect_id)
        c["effects"].remove(e)
        c["effects"].insert(int(index), e)
        return {"ok": True}

    @op(mutating=True, category="effets")
    def apply_look(self, clip_ids: list[str] | str, look: str) -> dict:
        """Applique un « look » d'étalonnage (cinematic, warm, cold, vintage, noir, vivid, dream, cyber)."""
        if look not in LOOKS:
            raise ValueError(f"Look inconnu. Choix : {', '.join(LOOKS)}")
        if isinstance(clip_ids, str):
            clip_ids = [clip_ids]
        for cid in clip_ids:
            for eff, params in LOOKS[look]["effects"]:
                Editor.add_effect(self, [cid], eff, params)
        return {"ok": True}

    @op(mutating=True, category="effets")
    def set_transition(self, clip_id: str, type: str | None = "fade", duration: float = 0.6, overlap: bool = True) -> dict:
        """Définit la transition d'entrée d'un clip (None pour la retirer).

        Types : fade, slideleft, slideright, slideup, slidedown, wipeleft, wiperight, wipeup, wipedown, zoomin, circle.
        Si overlap=true et que le clip précédent de la piste est collé, le clip (et la suite de la piste)
        est avancé de `duration` pour créer un vrai fondu enchaîné entre les deux plans.
        """
        c = self._clip(clip_id)
        if not type or type == "none":
            c["transitionIn"] = None
            return {"ok": True}
        if type not in TRANSITIONS:
            raise ValueError(f"Transition inconnue. Choix : {', '.join(TRANSITIONS)}")
        duration = max(0.05, float(duration))
        shift = 0.0
        if overlap and not c.get("transitionIn"):
            prev = [o for o in clips_on_track(self.project, c["trackId"])
                    if o["id"] != c["id"] and abs(clip_end(o) - c["start"]) < 1.5 / self._fps()]
            if prev:
                p = prev[-1]
                shift = min(duration, p["duration"] * 0.5, c["duration"] * 0.5)
                for o in self.project["clips"].values():
                    if o["trackId"] == c["trackId"] and o["start"] >= c["start"] - 1e-6:
                        o["start"] = self._snap_t(o["start"] - shift)
        c["transitionIn"] = {"type": type, "duration": duration}
        return {"ok": True, "shift": shift}

    @op(mutating=True, category="effets")
    def set_keyframe(self, clip_id: str, prop: str, time: float, value: float, ease: str = "ease") -> dict:
        """Ajoute/modifie une keyframe d'animation.

        prop : opacity | x | y | scale | rotation | volume ; time : temps LOCAL au clip (0 = début du clip) ;
        ease : linear | ease | easein | easeout | hold. Les positions x/y sont en pixels (résolution projet)
        relatives au centre ; scale 1 = taille ajustée au cadre.
        """
        if prop not in ("opacity", "x", "y", "scale", "rotation", "volume"):
            raise ValueError("Propriété animable : opacity, x, y, scale, rotation, volume")
        c = self._clip(clip_id)
        kfs = c.setdefault("keyframes", {}).setdefault(prop, [])
        t = round(float(time), 4)
        for k in kfs:
            if abs(k["t"] - t) < 1e-3:
                k["v"], k["ease"] = float(value), ease
                break
        else:
            kfs.append({"t": t, "v": float(value), "ease": ease})
        kfs.sort(key=lambda k: k["t"])
        return {"keyframes": kfs}

    @op(mutating=True, category="effets")
    def remove_keyframe(self, clip_id: str, prop: str, time: float | None = None) -> dict:
        """Supprime une keyframe (ou toutes celles d'une propriété si time est omis)."""
        c = self._clip(clip_id)
        kf = c.setdefault("keyframes", {})
        if time is None:
            kf.pop(prop, None)
        else:
            kf[prop] = [k for k in kf.get(prop, []) if abs(k["t"] - float(time)) > 1e-3]
            if not kf[prop]:
                kf.pop(prop)
        return {"ok": True}

    @op(mutating=True, category="effets")
    def ken_burns(self, clip_id: str, zoom_from: float = 1.0, zoom_to: float = 1.25, pan_x: float = 0.0,
                  pan_y: float = 0.0) -> dict:
        """Animation « Ken Burns » (zoom/panoramique lent) sur toute la durée du clip."""
        c = self._clip(clip_id)
        d = c["duration"]
        c.setdefault("keyframes", {})
        c["keyframes"]["scale"] = [{"t": 0, "v": zoom_from, "ease": "linear"}, {"t": d, "v": zoom_to, "ease": "linear"}]
        if pan_x or pan_y:
            c["keyframes"]["x"] = [{"t": 0, "v": 0, "ease": "linear"}, {"t": d, "v": pan_x, "ease": "linear"}]
            c["keyframes"]["y"] = [{"t": 0, "v": 0, "ease": "linear"}, {"t": d, "v": pan_y, "ease": "linear"}]
        return {"ok": True}

    # ================================================================== marqueurs
    @op(mutating=True, category="marqueurs")
    def add_marker(self, time: float, label: str = "", color: str = "#ffb400") -> dict:
        """Ajoute un marqueur sur la timeline."""
        m = {"id": new_id("mk"), "t": self._snap_t(time), "label": label, "color": color}
        self.project["markers"].append(m)
        self.project["markers"].sort(key=lambda x: x["t"])
        return m

    @op(mutating=True, category="marqueurs")
    def remove_marker(self, marker_id: str) -> dict:
        """Supprime un marqueur."""
        self.project["markers"] = [m for m in self.project["markers"] if m["id"] != marker_id]
        return {"ok": True}

    @op(mutating=True, category="marqueurs")
    def set_in_out(self, in_point: float | None = None, out_point: float | None = None) -> dict:
        """Définit la zone de travail (points d'entrée/sortie) utilisée pour l'export partiel."""
        self.project["inPoint"] = None if in_point is None else self._snap_t(in_point)
        self.project["outPoint"] = None if out_point is None else self._snap_t(out_point)
        return {"in": self.project["inPoint"], "out": self.project["outPoint"]}

    # ================================================================== rendu
    @op(category="rendu")
    def export(self, path: str | None = None, preset: str | None = "youtube1080", options: dict | None = None,
               range: str = "all") -> dict:
        """Lance l'exportation FFmpeg en arrière-plan. Retourne l'id de tâche (voir get_job).

        preset : youtube1080 | youtube4k | hevc1080 | vertical | square | prores | webm | gif | mp3 | wav
        options : container, vcodec (h264|h265|h264_nvenc|prores|vp9|gif|none), width, height (0 = projet),
                  fps (0 = projet), quality (max|high|medium|low) ou crf, preset (ultrafast…veryslow), abitrate.
        range : all | inout
        """
        opts = dict(renderer.EXPORT_PRESETS.get(preset or "", {})) if preset else {}
        opts.pop("name", None)
        opts.update(options or {})
        if not opts.get("width") and not opts.get("height"):
            opts["width"], opts["height"] = 0, 0
        if opts.get("fps") in (0, None):
            opts["fps"] = self.project["settings"]["fps"]
        if range == "inout" and self.project.get("inPoint") is not None:
            opts["start"] = self.project["inPoint"]
            if self.project.get("outPoint") is not None:
                opts["end"] = self.project["outPoint"]
        ext = {"mp4": ".mp4", "mov": ".mov", "mkv": ".mkv", "webm": ".webm", "gif": ".gif", "mp3": ".mp3",
               "wav": ".wav", "m4a": ".m4a"}.get(opts.get("container", "mp4"), ".mp4")
        if not path:
            safe = "".join(ch for ch in self.project["name"] if ch.isalnum() or ch in " -_") or "export"
            path = str(Path.home() / "Videos" / f"{safe}{ext}")
        if not Path(path).suffix:
            path += ext
        with self.lock:
            snap = copy.deepcopy(self.project)

        def work(job):
            out = renderer.export(snap, opts, path, job)
            bus.toast(f"Export terminé : {Path(out).name}", "success")
            bus.log("render", f"Export terminé → {out}")
            return out

        job = jobs.submit("export", f"Export {Path(path).name}", work, heavy=True)
        bus.log("render", f"Export lancé ({preset or 'personnalisé'}) → {path}")
        return {"jobId": job.id, "path": path}

    @op(category="rendu")
    def snapshot(self, time: float | None = None, width: int = 960) -> dict:
        """Rend une image de la composition finale au temps donné et renvoie le chemin du fichier JPG."""
        t = self.playhead if time is None else float(time)
        out = config.CACHE_DIR / f"snapshot_{int(t * 1000)}_{int(time_mod())}.jpg"
        with self.lock:
            snap = copy.deepcopy(self.project)
        renderer.snapshot(snap, t, str(out), int(width))
        return {"path": str(out), "time": t}

    @op(category="tâches")
    def get_job(self, job_id: str) -> dict:
        """État d'une tâche de fond (progression, statut, résultat)."""
        j = jobs.get(job_id)
        if not j:
            raise ValueError("Tâche introuvable")
        return j.to_dict()

    @op(category="tâches")
    def wait_job(self, job_id: str, timeout: float = 600) -> dict:
        """Attend la fin d'une tâche (max timeout secondes) et renvoie son état."""
        j = jobs.get(job_id)
        if not j:
            raise ValueError("Tâche introuvable")
        j.done_event.wait(timeout=float(timeout))
        return j.to_dict()

    @op(category="tâches")
    def list_jobs(self) -> list[dict]:
        """Liste les tâches récentes."""
        return jobs.list()

    @op(category="tâches")
    def cancel_job(self, job_id: str) -> dict:
        """Annule une tâche en cours."""
        return {"cancelled": jobs.cancel(job_id)}

    # ================================================================== réglages
    @op(category="réglages")
    def get_settings(self) -> dict:
        """Réglages de l'application."""
        return {**config.settings.data, "ffmpeg": config.FFMPEG, "ffprobe": config.FFPROBE,
                "version": __import__("app").__version__, "rootDir": str(config.ROOT_DIR)}

    @op(category="réglages")
    def update_settings(self, values: dict) -> dict:
        """Met à jour les réglages (thème, accent, proxys, modèle Whisper…)."""
        data = config.settings.update(values)
        bus.emit("settings", data)
        return data

    @op(category="réglages")
    def get_activity(self) -> list[dict]:
        """Journal d'activité (actions IA/MCP, rendus, erreurs)."""
        return bus.activity[-200:]


def time_mod() -> float:
    return time.time() * 1000 % 1e9


def _short(params: dict) -> str:
    s = json.dumps(params, ensure_ascii=False, default=str)
    return s if len(s) < 160 else s[:157] + "…"


editor = Editor()
