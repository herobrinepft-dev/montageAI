"""Opérations : voix off, serveurs d'IA locale (Ollama, llama.cpp) et Blender."""
from __future__ import annotations

import os
import time

from .. import config
from ..core import media as media_mod
from ..core.editor import Editor, op
from ..core.events import bus
from ..core.jobs import jobs
from ..core.project import clip_end, clips_on_track, make_clip
from . import blender, llm, voices


# =========================================================================== voix off
def _find_profile(name_or_id: str | None) -> dict:
    inv = voices.scan()
    profiles = inv.get("profiles", [])
    if not profiles:
        raise ValueError(f"Aucune voix trouvée dans {inv.get('dir')}.")
    key = (name_or_id or config.settings.get("voice_default_profile") or "").strip().lower()
    if key:
        for p in profiles:
            if key in (p["id"].lower(), p["name"].lower()):
                return p
        for p in profiles:
            if p["name"].lower().startswith(key):
                return p
        raise ValueError(f"Voix « {name_or_id} » introuvable. Voix : {', '.join(p['name'] for p in profiles)}")
    return next((p for p in profiles if p["language"] == "fr"), profiles[0])


def _voice_track(ed: Editor) -> dict:
    t = next((t for t in ed.project["tracks"] if t["kind"] == "audio" and t["name"] == "Voix off"), None)
    if not t:
        t = Editor.add_track(ed, "audio", "Voix off")
        tracks = ed.project["tracks"]
        tracks.remove(t)
        first_audio = next((i for i, x in enumerate(tracks) if x["kind"] == "audio"), len(tracks))
        tracks.insert(first_audio, t)
    return t


def _place_audio(ed: Editor, path: str, name: str, start: float | None, add_to_timeline: bool,
                 generated: dict | None = None) -> dict:
    m = media_mod.describe(path, generated=generated)
    m["name"] = name
    out = {"mediaId": m["id"], "path": path, "duration": round(m.get("duration", 0), 3)}
    with ed.lock:
        ed._push_undo()
        ed.project["media"][m["id"]] = m
        if add_to_timeline:
            t = _voice_track(ed)
            st = ed.playhead if start is None else float(start)
            # évite les chevauchements sur la piste voix off
            for c in clips_on_track(ed.project, t["id"]):
                if c["start"] < st + m["duration"] and clip_end(c) > st:
                    st = clip_end(c) + 0.15
            c = make_clip(type="audio", mediaId=m["id"], trackId=t["id"], start=round(st, 4),
                          duration=m["duration"], name=name)
            ed.project["clips"][c["id"]] = c
            out["clipId"], out["start"] = c["id"], c["start"]
        ed._touch()
    ed._prepare_media(m["id"])
    return out


@op(category="voix")
def list_voices(ed: Editor) -> dict:
    """Voix off disponibles (dossier Motion Studio/voix) : profils de voix, générations existantes, état du moteur."""
    inv = voices.scan()
    h = voices.health()
    inv["engineRunning"] = bool(h)
    inv["engineInfo"] = h
    inv["sapi"] = voices.sapi_voices()
    inv["default"] = config.settings.get("voice_default_profile", "")
    return inv


@op(category="voix")
def start_voice_engine(ed: Editor) -> dict:
    """Démarre (ou vérifie) le moteur de voix Voicebox."""
    return voices.ensure_server()


@op(category="voix")
def generate_voiceover(ed: Editor, text: str, voice: str | None = None, language: str | None = None,
                       start: float | None = None, add_to_timeline: bool = True, instruct: str | None = None,
                       seed: int | None = None, wait: bool = False) -> dict:
    """Synthétise une voix off avec une voix du dossier (par nom : Camille, Hugo, Nora…) et la place sur la piste « Voix off ».
    instruct : consigne de style (ex. « ton enthousiaste », « chuchoté ») ; start : position (défaut : tête de lecture)."""
    if voice and voice.lower().startswith("sapi:"):
        def work_sapi(job):
            r = voices.generate_sapi(text, voice[5:])
            return _place_audio(ed, r["path"], f"Voix off (Windows) — {text[:40]}", start, add_to_timeline)
        job = jobs.submit("voix", "Voix off (Windows)", work_sapi)
    else:
        prof = _find_profile(voice)
        lang = language or prof.get("language") or "fr"

        def work(job):
            r = voices.generate(text, prof["id"], lang, instruct, seed, job=job)
            out = _place_audio(ed, r["path"], f"Voix {prof['name']} — {text[:40]}", start, add_to_timeline,
                               generated={"kind": "voiceover", "spec": {"voice": prof["name"], "text": text,
                                                                         "language": lang, "instruct": instruct}})
            bus.log("voix", f"Voix off « {prof['name']} » générée ({out['duration']} s)")
            return out
        job = jobs.submit("voix", f"Voix off — {prof['name']}", work)
    if wait:
        job.done_event.wait(3600)
        if job.status != "done":
            raise RuntimeError(job.error or "Génération interrompue")
        return job.result
    return {"jobId": job.id}


@op(category="voix")
def voiceover_script(ed: Editor, script: str | list, voice: str | None = None, start: float | None = None,
                     gap: float = 0.35, language: str | None = None, wait: bool = False) -> dict:
    """Génère une narration complète : un script (paragraphes séparés par une ligne vide) ou une liste
    [{"text", "voice"?, "start"?}] ; chaque réplique est placée à la suite sur la piste « Voix off »."""
    if isinstance(script, str):
        parts = [{"text": s.strip()} for s in script.replace("\r", "").split("\n\n") if s.strip()]
    else:
        parts = [dict(p) for p in script if str(p.get("text", "")).strip()]
    if not parts:
        raise ValueError("Script vide.")
    t0 = ed.playhead if start is None else float(start)

    def work(job):
        pos = t0
        placed = []
        for i, p in enumerate(parts):
            prof = _find_profile(p.get("voice") or voice)
            job.set_progress(i / len(parts), f"Réplique {i + 1}/{len(parts)} — {prof['name']}")
            r = voices.generate(p["text"], prof["id"], p.get("language") or language or prof.get("language"),
                                p.get("instruct"))
            at = float(p["start"]) if p.get("start") is not None else pos
            out = _place_audio(ed, r["path"], f"Voix {prof['name']} — {p['text'][:40]}", at, True,
                               generated={"kind": "voiceover", "spec": {"voice": prof["name"], "text": p["text"]}})
            placed.append(out)
            pos = out["start"] + out["duration"] + float(gap)
        bus.toast(f"Narration générée : {len(placed)} répliques", "success")
        return {"clips": placed, "end": round(pos, 3)}

    job = jobs.submit("voix", f"Narration ({len(parts)} répliques)", work)
    if wait:
        job.done_event.wait(7200)
        if job.status != "done":
            raise RuntimeError(job.error or "Interrompu")
        return job.result
    return {"jobId": job.id}


@op(category="voix")
def use_voice_file(ed: Editor, path: str, start: float | None = None) -> dict:
    """Ajoute une voix off existante (générations du dossier de voix ou fichier audio) sur la piste « Voix off »."""
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    return _place_audio(ed, path, f"Voix off — {os.path.basename(path)}", start, True)


@op(category="voix")
def set_default_voice(ed: Editor, voice: str) -> dict:
    """Définit la voix off par défaut (nom ou identifiant)."""
    prof = _find_profile(voice)
    config.settings.update({"voice_default_profile": prof["id"]})
    return {"default": prof["name"]}


# =========================================================================== IA locale
@op(category="ia-locale")
def ai_engine_status(ed: Editor) -> dict:
    """Moteur d'IA locale actif et sa configuration (Ollama / llama.cpp)."""
    s = config.settings
    return {"engine": s.get("ai_engine"), "ollama": {"url": s.get("ollama_url"), "model": s.get("ollama_model")},
            "llamacpp": {"url": s.get("llamacpp_url"), "model": s.get("llamacpp_model"), "hasKey": bool(s.get("llamacpp_api_key"))},
            "params": {k: s.get(k) for k in ("llm_temperature", "llm_ctx", "llm_max_tokens", "llm_timeout", "llm_json_mode")}}


@op(category="ia-locale")
def ai_test_connection(ed: Editor, engine: str | None = None, url: str | None = None, model: str | None = None,
                       api_key: str | None = None) -> dict:
    """Teste un serveur d'IA (sans enregistrer) : joignabilité, modèles disponibles et réponse réelle du modèle."""
    engine = engine or config.settings.get("ai_engine", "ollama")
    try:
        if engine == "ollama":
            r = llm.Ollama(url, model).test()
        elif engine == "llamacpp":
            r = llm.LlamaCpp(url, model, api_key).test()
        else:
            raise llm.LLMError("Moteur inconnu")
        bus.log("ia-locale", f"Test {r['engine']} réussi : modèle {r['model']} ({r['latency']} s)")
        return r
    except llm.LLMError as e:
        return {"ok": False, "engine": engine, "error": str(e)}


@op(category="ia-locale")
def ai_list_models(ed: Editor, engine: str | None = None, url: str | None = None, api_key: str | None = None) -> list:
    """Modèles disponibles sur le serveur d'IA (Ollama : modèles installés ; llama.cpp : modèle chargé)."""
    engine = engine or config.settings.get("ai_engine", "ollama")
    try:
        return (llm.Ollama(url).list_models() if engine == "ollama" else llm.LlamaCpp(url, None, api_key).list_models())
    except llm.LLMError as e:
        raise ValueError(str(e)) from None


@op(category="ia-locale")
def ai_configure(ed: Editor, engine: str | None = None, ollama_url: str | None = None, ollama_model: str | None = None,
                 llamacpp_url: str | None = None, llamacpp_model: str | None = None, llamacpp_api_key: str | None = None,
                 temperature: float | None = None, ctx: int | None = None, max_tokens: int | None = None,
                 timeout: int | None = None, json_mode: bool | None = None) -> dict:
    """Configure le moteur d'IA locale (engine = ollama | llamacpp) et ses paramètres de connexion."""
    vals = {"ai_engine": engine, "ollama_url": ollama_url, "ollama_model": ollama_model, "llamacpp_url": llamacpp_url,
            "llamacpp_model": llamacpp_model, "llamacpp_api_key": llamacpp_api_key, "llm_temperature": temperature,
            "llm_ctx": ctx, "llm_max_tokens": max_tokens, "llm_timeout": timeout, "llm_json_mode": json_mode}
    vals = {k: v for k, v in vals.items() if v is not None}
    if "ai_engine" in vals and vals["ai_engine"] not in ("ollama", "llamacpp"):
        raise ValueError("engine : ollama | llamacpp")
    data = config.settings.update(vals)
    bus.emit("settings", data)
    return ai_engine_status(ed)


# =========================================================================== Blender
@op(category="blender")
def blender_status(ed: Editor) -> dict:
    """Blender installé : chemin et version."""
    return blender.status()


@op(category="blender")
def blender_set_path(ed: Editor, path: str) -> dict:
    """Définit le chemin de blender.exe."""
    if path and not os.path.isfile(path):
        raise FileNotFoundError(path)
    config.settings.update({"blender_path": path})
    return blender.status()


@op(category="blender")
def blender_render_scene(ed: Editor, scene: dict, add_to_timeline: bool = True, start: float | None = None,
                         wait: bool = False) -> dict:
    """Crée et rend une scène 3D avec Blender (objets, texte 3D, modèles importés, matériaux, lumières, caméra,
    animations, script bpy facultatif), puis l'ajoute au projet (vidéo transparente par défaut)."""
    from ..generators.ops import _run_generator

    def fn(spec, job):
        r = blender.render(spec, job)
        spec["blend"] = r["blend"]
        for w in r.get("warnings") or []:
            bus.log("blender", w, "warning")
        return r["path"]
    scene = dict(scene)
    if scene.get("transparent", True):
        scene.pop("background", None)
    return _run_generator(ed, "Blender", "blender", scene, fn, add_to_timeline, start,
                          "overlay" if scene.get("transparent", True) else "background", wait)


@op(category="blender")
def blender_run_script(ed: Editor, script: str, duration: float = 5.0, transparent: bool = True,
                       add_to_timeline: bool = True, start: float | None = None, wait: bool = False) -> dict:
    """Exécute un script Python bpy dans Blender (génération de modèles, matériaux, animations…) puis rend l'animation.
    Variables disponibles : bpy, scene, math, make_material(spec,name), add_object(spec,i), fps, duration.
    La caméra (cadrage automatique) et l'éclairage par défaut sont ajoutés si le script n'en crée pas."""
    return blender_render_scene(ed, {"name": "script", "duration": duration, "transparent": transparent,
                                     "objects": [], "script": script}, add_to_timeline, start, wait)


@op(category="blender")
def blender_open(ed: Editor, media_id: str | None = None, path: str | None = None) -> dict:
    """Ouvre dans Blender la scène (.blend) d'un rendu Blender du projet, pour la retoucher."""
    if media_id:
        m = ed._media(media_id)
        path = ((m.get("generated") or {}).get("spec") or {}).get("blend")
        if not path:
            raise ValueError("Ce média n'a pas de scène Blender associée.")
    return blender.open_in_blender(path or "")
