"""Serveur MCP (Model Context Protocol) de MontageAI Studio.

Permet à Claude (Claude Desktop, Claude Code…) de piloter le logiciel de montage EN DIRECT :
toutes les actions apparaissent immédiatement dans l'interface et sont annulables (Ctrl+Z).

Transport : stdio. Le serveur se connecte à l'application en cours d'exécution
(fichier ~/.montageai/session.json) et la démarre automatiquement si besoin.

Configuration Claude Code :
    claude mcp add montageai -- python "C:/chemin/vers/mcp_server.py"
Configuration Claude Desktop (claude_desktop_config.json) :
    {"mcpServers": {"montageai": {"command": "python", "args": ["C:/chemin/vers/mcp_server.py"]}}}
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

try:  # SDK MCP v2
    from mcp.server.mcpserver import Image, MCPServer as _Server
except ImportError:  # SDK MCP v1
    from mcp.server.fastmcp import FastMCP as _Server, Image  # type: ignore

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("MONTAGEAI_HOME", Path.home() / ".montageai"))
SESSION = DATA_DIR / "session.json"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

INSTRUCTIONS = """Tu pilotes MontageAI Studio, un logiciel de montage vidéo professionnel, en direct.
L'utilisateur voit chacune de tes actions dans l'interface ; tout est annulable (undo).

Méthode recommandée :
1. get_project pour connaître l'état (médias, pistes, clips, résolution).
2. import_media pour ajouter des fichiers ; view_media / analyze_media / find_best_moments / transcribe
   pour comprendre le contenu (view_media te montre des images horodatées).
3. Construis la timeline : add_clip (in_point/out_point pour choisir un passage), add_text, set_transition,
   add_effect / apply_look, set_keyframe / ken_burns, add_music, auto_subtitles…
   Ou délègue un premier jet à auto_edit puis affine.
4. Vérifie visuellement avec preview_frame (rend une image exacte de la composition).
5. export_video pour lancer le rendu FFmpeg.
Temps en secondes. Les clips d'une même piste peuvent se chevaucher pour les transitions.
Les pistes sont listées de haut en bas ; la piste vidéo la plus haute est au premier plan.
Les positions x/y des transformations sont en pixels du projet, relatives au centre ; scale 1 = ajusté au cadre.
"""

mcp = _Server("MontageAI Studio", instructions=INSTRUCTIONS)


# ============================================================================ connexion à l'application
def _session() -> dict | None:
    try:
        return json.loads(SESSION.read_text("utf-8"))
    except Exception:
        return None


def _ping(s: dict, timeout: float = 4) -> str:
    """'ok' si l'application répond, 'busy' si le port est ouvert mais lent, 'down' si personne n'écoute."""
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{s['port']}/api/ping?t={s['token']}")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return "ok" if r.status == 200 else "down"
    except urllib.error.HTTPError:
        return "down"           # autre application sur ce port / jeton périmé
    except (TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, ConnectionRefusedError) or "10061" in str(reason) or "refused" in str(reason).lower():
            return "down"
        return "busy"


def _pid_alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        if sys.platform == "win32":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259                                          # STILL_ACTIVE
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _port_open(port: int) -> bool:
    """Vrai si un processus écoute sur le port (application vivante, même très occupée)."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=3):
            return True
    except ConnectionRefusedError:
        return False
    except OSError:
        return True          # délai dépassé : quelqu'un écoute mais répond lentement


def _ensure_app() -> dict:
    s = _session()
    if s and _port_open(s["port"]):
        # Application vivante : on ne relance JAMAIS une seconde instance ; on attend qu'elle réponde.
        for _ in range(60):
            if _ping(s) == "ok":
                return s
            time.sleep(1)
            s = _session() or s
        return s
    headless = os.environ.get("MONTAGEAI_HEADLESS") == "1"
    args = [sys.executable, str(ROOT / "main.py")] + (["--headless"] if headless else [])
    subprocess.Popen(args, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW if headless else 0)
    for _ in range(120):
        time.sleep(0.5)
        s = _session()
        if s and _ping(s) == "ok":
            return s
    raise RuntimeError("Impossible de démarrer ou joindre MontageAI Studio (lancez python main.py).")


def rpc(method: str, **params) -> Any:
    s = _ensure_app()
    params = {k: v for k, v in params.items() if v is not None}
    data = json.dumps({"method": method, "params": params}).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{s['port']}/rpc", data=data, method="POST",
                                 headers={"Content-Type": "application/json", "X-Token": s["token"]})
    with urllib.request.urlopen(req, timeout=3600) as r:
        resp = json.loads(r.read().decode("utf-8"))
    if not resp.get("ok"):
        raise RuntimeError(resp.get("error") or "Erreur inconnue")
    return resp.get("result")


def _image(path: str) -> Image:
    return Image(path=path)


# ============================================================================ projet
@mcp.tool()
def get_project() -> dict:
    """État du projet : réglages (résolution, fps), durée, médias importés (id, durée, analysé ?),
    pistes et clips (id, type, start/end sur la timeline, in = point d'entrée source, effets, transitions)."""
    return rpc("get_summary")


@mcp.tool()
def get_catalog() -> dict:
    """Catalogue : effets (et leurs paramètres), looks d'étalonnage, transitions, animations et préréglages de texte,
    polices, préréglages d'export."""
    c = rpc("get_catalog")
    c.pop("textPresetsFull", None)
    return c


@mcp.tool()
def new_project(name: str = "Projet IA", width: int = 1920, height: int = 1080, fps: float = 30) -> dict:
    """Crée un nouveau projet vide. Vertical (TikTok/Reels) : width=1080, height=1920. Carré : 1080x1080."""
    return rpc("new_project", name=name, width=width, height=height, fps=fps)


@mcp.tool()
def open_project(path: str) -> dict:
    """Ouvre un projet .mvproj."""
    return rpc("open_project", path=path)


@mcp.tool()
def save_project(path: str | None = None) -> dict:
    """Enregistre le projet (chemin .mvproj facultatif)."""
    return rpc("save_project", path=path)


@mcp.tool()
def set_project_settings(width: int | None = None, height: int | None = None, fps: float | None = None,
                         background: str | None = None, name: str | None = None) -> dict:
    """Change résolution, fréquence d'images, couleur de fond (#hex) ou nom du projet."""
    return rpc("set_project_settings", width=width, height=height, fps=fps, background=background, name=name)


@mcp.tool()
def undo() -> dict:
    """Annule la dernière action."""
    return rpc("undo")


@mcp.tool()
def redo() -> dict:
    """Rétablit la dernière action annulée."""
    return rpc("redo")


@mcp.tool()
def get_user_selection() -> dict:
    """Position de la tête de lecture et clips actuellement sélectionnés par l'utilisateur dans l'interface."""
    return rpc("get_ui_state")


# ============================================================================ médias & analyse
@mcp.tool()
def import_media(paths: list[str], add_to_timeline: bool = False) -> dict:
    """Importe des fichiers (vidéos, images, sons) ou des dossiers entiers. Retourne les ids des médias."""
    return rpc("import_media", paths=paths, add_to_timeline=add_to_timeline)


@mcp.tool()
def list_media() -> list:
    """Liste les médias du projet (id, nom, type, durée, résolution, audio)."""
    return rpc("list_media")


@mcp.tool()
def view_media(media_id: str, count: int = 12):
    """Montre une planche contact d'un média : `count` images réparties sur sa durée, horodatées (mm:ss).
    Utile pour comprendre le contenu d'une vidéo avant de la monter."""
    r = rpc("contact_sheet", media_id=media_id, count=count)
    return [f"Planche contact (durée {r.get('duration')} s)", _image(r["path"])]


@mcp.tool()
def analyze_media(media_ids: list[str] | None = None, force: bool = False) -> dict:
    """Analyse en profondeur (attend la fin) : changements de plan, mouvement, netteté, visages, silences,
    volume sonore, tempo des musiques. Sans media_ids : tous les médias."""
    rpc("analyze_media", media_ids=media_ids, force=force, wait=True)
    ids = media_ids or [m["id"] for m in rpc("list_media") if m["kind"] != "image"]
    return {mid: rpc("get_analysis", media_id=mid) for mid in ids}


@mcp.tool()
def get_analysis(media_id: str, detail: bool = False) -> dict:
    """Résultats d'analyse d'un média. detail=true : courbes de score/mouvement/volume (pas de 0,5 s)."""
    return rpc("get_analysis", media_id=media_id, detail=detail)


@mcp.tool()
def find_best_moments(media_id: str, count: int = 5, length: float = 3.0) -> list:
    """Les meilleurs passages d'une vidéo (score combinant mouvement, netteté, visages, énergie audio),
    sans couper à travers un changement de plan. Retourne [{start, end, score}] en temps source."""
    return rpc("find_best_moments", media_id=media_id, count=count, length=length)


@mcp.tool()
def transcribe(media_id: str, language: str | None = None) -> dict:
    """Transcrit la parole d'un média (Whisper, horodatage). language : 'fr', 'en'… (auto si omis)."""
    return rpc("transcribe_media", media_id=media_id, language=language, wait=True)


@mcp.tool()
def detect_beats(media_id: str) -> dict:
    """Tempo (BPM) et temps d'une musique, pour caler les coupes sur le rythme."""
    return rpc("detect_beats", media_id=media_id)


# ============================================================================ timeline
@mcp.tool()
def add_clip(media_id: str, start: float | None = None, in_point: float = 0.0, out_point: float | None = None,
             duration: float | None = None, track_id: str | None = None, props: dict | None = None) -> dict:
    """Place un média sur la timeline. start = position (défaut : fin de piste). in_point/out_point = passage de la
    source. duration pour les images (5 s par défaut). props : {volume, speed, opacity, fit, transform:{x,y,scale,rotation},
    fadeIn, fadeOut, muted…}."""
    return rpc("add_clip", media_id=media_id, track_id=track_id, start=start, in_point=in_point,
               out_point=out_point, duration=duration, props=props)


@mcp.tool()
def add_text(content: str, start: float | None = None, duration: float = 4.0, preset: str | None = None,
             style: dict | None = None, track_id: str | None = None) -> dict:
    """Ajoute un texte. preset : title | subtitle | lowerthird | caption | credits | neon.
    style : font, size, bold, color, stroke, strokeColor, shadow, bg, bgOpacity, align, x, y (0..1, centre du bloc),
    anim (none|fade|slideup|slidedown|pop|typewriter), animDuration, glow."""
    return rpc("add_text", content=content, start=start, duration=duration, preset=preset, style=style,
               track_id=track_id)


@mcp.tool()
def add_color(color: str = "#000000", start: float | None = None, duration: float = 3.0) -> dict:
    """Ajoute un plan de couleur unie (carton, fond)."""
    return rpc("add_color", color=color, start=start, duration=duration)


@mcp.tool()
def update_clip(clip_id: str, props: dict) -> dict:
    """Modifie un clip (fusion) : volume, speed, opacity, muted, fit (fit|fill|stretch|none), transform{x,y,scale,rotation},
    crop{left,right,top,bottom 0..1}, fadeIn, fadeOut, audioFadeIn, audioFadeOut, text{…}, color, start, duration, in."""
    return rpc("update_clip", clip_id=clip_id, props=props)


@mcp.tool()
def move_clip(clip_id: str, start: float, track_id: str | None = None) -> dict:
    """Déplace un clip (et éventuellement vers une autre piste compatible)."""
    return rpc("move_clip", clip_id=clip_id, start=start, track_id=track_id)


@mcp.tool()
def trim_clip(clip_id: str, start: float | None = None, end: float | None = None) -> dict:
    """Rogne un clip en donnant ses nouvelles bornes de timeline (le point d'entrée source suit)."""
    return rpc("trim_clip", clip_id=clip_id, start=start, end=end)


@mcp.tool()
def split_clip(clip_id: str, time: float) -> dict:
    """Coupe un clip au temps de timeline donné."""
    return rpc("split_clip", clip_id=clip_id, time=time)


@mcp.tool()
def delete_clips(clip_ids: list[str], ripple: bool = False) -> dict:
    """Supprime des clips ; ripple=true referme le trou."""
    return rpc("delete_clips", clip_ids=clip_ids, ripple=ripple)


@mcp.tool()
def duplicate_clip(clip_id: str, start: float | None = None) -> dict:
    """Duplique un clip."""
    return rpc("duplicate_clip", clip_id=clip_id, start=start)


@mcp.tool()
def close_gaps(track_id: str | None = None) -> dict:
    """Supprime les espaces vides entre les clips."""
    return rpc("close_gaps", track_id=track_id)


@mcp.tool()
def clear_timeline() -> dict:
    """Vide la timeline (les médias restent importés)."""
    return rpc("clear_timeline")


@mcp.tool()
def add_track(kind: str = "video", name: str | None = None) -> dict:
    """Ajoute une piste : video | audio | text."""
    return rpc("add_track", kind=kind, name=name)


@mcp.tool()
def update_track(track_id: str, props: dict) -> dict:
    """Modifie une piste : name, muted, hidden, locked, volume."""
    return rpc("update_track", track_id=track_id, props=props)


@mcp.tool()
def detach_audio(clip_id: str) -> dict:
    """Sépare l'audio d'un clip vidéo sur une piste audio."""
    return rpc("detach_audio", clip_id=clip_id)


@mcp.tool()
def add_marker(time: float, label: str = "") -> dict:
    """Ajoute un marqueur nommé sur la timeline."""
    return rpc("add_marker", time=time, label=label)


# ============================================================================ effets, transitions, animation
@mcp.tool()
def add_effect(clip_ids: list[str], effect: str, params: dict | None = None) -> dict:
    """Ajoute un effet : brightness, contrast, saturation, gamma, hue, temperature, grayscale, sepia, invert, blur,
    sharpen, vignette, grain, pixelate, glow, hflip, vflip, chromakey… (voir get_catalog pour les paramètres)."""
    return rpc("add_effect", clip_ids=clip_ids, effect=effect, params=params)


@mcp.tool()
def remove_effect(clip_id: str, effect: str) -> dict:
    """Retire un effet (id ou type) d'un clip."""
    return rpc("remove_effect", clip_id=clip_id, effect_id=effect)


@mcp.tool()
def apply_look(clip_ids: list[str], look: str) -> dict:
    """Étalonnage prêt à l'emploi : cinematic, warm, cold, vintage, noir, vivid, dream, cyber."""
    return rpc("apply_look", clip_ids=clip_ids, look=look)


@mcp.tool()
def set_transition(clip_id: str, type: str = "fade", duration: float = 0.6, overlap: bool = True) -> dict:
    """Transition d'entrée d'un clip : fade, slideleft, slideright, slideup, slidedown, wipeleft, wiperight, wipeup,
    wipedown, zoomin, circle ('none' pour retirer). overlap=true crée un vrai enchaînement avec le clip précédent."""
    return rpc("set_transition", clip_id=clip_id, type=type, duration=duration, overlap=overlap)


@mcp.tool()
def set_keyframe(clip_id: str, prop: str, time: float, value: float, ease: str = "ease") -> dict:
    """Keyframe d'animation. prop : opacity | x | y | scale | rotation | volume. time : temps LOCAL au clip.
    ease : linear | ease | easein | easeout | hold."""
    return rpc("set_keyframe", clip_id=clip_id, prop=prop, time=time, value=value, ease=ease)


@mcp.tool()
def remove_keyframes(clip_id: str, prop: str, time: float | None = None) -> dict:
    """Supprime une keyframe (ou toutes celles de la propriété)."""
    return rpc("remove_keyframe", clip_id=clip_id, prop=prop, time=time)


@mcp.tool()
def ken_burns(clip_id: str, zoom_from: float = 1.0, zoom_to: float = 1.25, pan_x: float = 0, pan_y: float = 0) -> dict:
    """Zoom/panoramique lent sur toute la durée d'un clip (photos, plans fixes)."""
    return rpc("ken_burns", clip_id=clip_id, zoom_from=zoom_from, zoom_to=zoom_to, pan_x=pan_x, pan_y=pan_y)


# ============================================================================ IA de montage
@mcp.tool()
def auto_edit(media_ids: list[str] | None = None, target_duration: float = 30, style: str = "dynamic",
              music_media_id: str | None = None, title: str | None = None, subtitles: bool = False,
              look: str = "auto", aspect: str | None = None, clear: bool = True, order: str = "chronological") -> dict:
    """Montage automatique complet : analyse, sélection des meilleurs passages, assemblage, transitions, étalonnage,
    titre, musique calée sur le rythme (atténuée sous la parole), sous-titres.
    style : dynamic | cinematic | vlog | social | documentary ; aspect : 16:9 | 9:16 | 1:1 ; order : chronological | score."""
    return rpc("auto_edit", media_ids=media_ids, target_duration=target_duration, style=style,
               music_media_id=music_media_id, title=title, subtitles=subtitles, look=look, aspect=aspect,
               clear=clear, order=order, wait=True)


@mcp.tool()
def auto_subtitles(clip_ids: list[str] | None = None, style: str = "classic", language: str | None = None) -> dict:
    """Sous-titres automatiques (transcription Whisper) : classic | social | boxed | yellow."""
    return rpc("auto_subtitles", clip_ids=clip_ids, style=style, language=language)


@mcp.tool()
def add_music(media_id: str, start: float = 0.0, duration: float | None = None, volume: float = 0.6,
              fade_in: float = 1.0, fade_out: float = 2.5, duck_under_speech: bool = True) -> dict:
    """Musique de fond ajustée (bouclée si trop courte) avec fondus et atténuation automatique sous la parole."""
    return rpc("add_music", media_id=media_id, start=start, duration=duration, volume=volume, fade_in=fade_in,
               fade_out=fade_out, duck_under_speech=duck_under_speech)


@mcp.tool()
def remove_silences(clip_id: str, noise_db: float = -35.0, min_silence: float = 0.5) -> dict:
    """Supprime les silences d'un clip (jump cuts) et resserre la piste."""
    return rpc("remove_silences", clip_id=clip_id, noise_db=noise_db, min_silence=min_silence)


@mcp.tool()
def split_at_scenes(clip_id: str) -> dict:
    """Coupe un clip à chaque changement de plan détecté."""
    return rpc("split_at_scenes", clip_id=clip_id)


@mcp.tool()
def cut_to_beats(music_media_id: str, beats_per_cut: int = 2, track_id: str | None = None) -> dict:
    """Recale la durée des plans de la piste vidéo principale sur les temps de la musique."""
    return rpc("cut_to_beats", music_media_id=music_media_id, beats_per_cut=beats_per_cut, track_id=track_id)


# ============================================================================ génération 3D / VFX
@mcp.tool()
def generate_3d_scene(scene: dict, add_to_timeline: bool = True, start: float | None = None) -> dict:
    """Génère une scène 3D animée (fond transparent par défaut) et la place sur la timeline.
    scene = {duration, background (null|#hex|{gradient:[c1,c2]}), camera:{distance, height, fov, orbit °/s},
    lights:[{direction:[x,y,z], color, intensity}], ambient, glow,
    objects:[{shape: cube|sphere|torus|cylinder|cone|pyramid|plane|icosphere|torusknot|ring|model, path (.obj/.glb/.stl),
              color, position:[x,y,z], rotation:[°], scale, spin:[°/s], bounce, float, appear (s), metallic, wireframe}]}"""
    return rpc("generate_3d", scene=scene, add_to_timeline=add_to_timeline, start=start, wait=True)


@mcp.tool()
def generate_particles(type: str = "snow", duration: float = 5.0, count: int | None = None,
                       colors: list[str] | None = None, speed: float = 1.0, start: float | None = None) -> dict:
    """Calque de particules : snow, confetti, sparks, bokeh, stars, rain, fireflies, bubbles, dust."""
    return rpc("generate_particles", type=type, duration=duration, count=count, colors=colors, speed=speed,
               start=start, wait=True)


@mcp.tool()
def generate_background(type: str = "gradient", duration: float = 5.0, colors: list[str] | None = None,
                        speed: float = 1.0, start: float | None = None) -> dict:
    """Fond animé : gradient, aurora, synthwave, plasma, starfield, waves."""
    return rpc("generate_background", type=type, duration=duration, colors=colors, speed=speed, start=start, wait=True)


@mcp.tool()
def generate_title3d(text: str, duration: float = 4.0, color: str = "#ffffff", side_color: str = "#7c5cff",
                     font: str = "Impact", size: int = 200, animation: str = "rise", start: float | None = None) -> dict:
    """Titre 3D extrudé animé (rise | zoom | none) sur fond transparent."""
    return rpc("generate_title3d", text=text, duration=duration, color=color, side_color=side_color, font=font,
               size=size, animation=animation, start=start, wait=True)


# ============================================================================ voix off
@mcp.tool()
def list_voices() -> dict:
    """Voix off disponibles (dossier Motion Studio/voix, moteur Voicebox) : nom, langue, genre, échantillons ;
    voix off déjà générées ; voix Windows de secours (préfixe « sapi: »)."""
    r = rpc("list_voices")
    return {"engine": r.get("engine"), "running": r.get("engineRunning"), "default": r.get("default"),
            "voices": [{k: v[k] for k in ("id", "name", "language", "gender")} for v in r.get("profiles", [])],
            "windows_voices": [v["name"] for v in r.get("sapi", [])],
            "previous_generations": [{k: g[k] for k in ("text", "voice", "duration", "path")} for g in r.get("generations", [])[:30]]}


@mcp.tool()
def generate_voiceover(text: str, voice: str | None = None, start: float | None = None, language: str | None = None,
                       instruct: str | None = None) -> dict:
    """Synthétise une voix off (voix clonée par nom : Camille, Hugo, Nora… ; ou « sapi:Hortense ») et la place sur la
    piste « Voix off » à `start` (défaut : tête de lecture). instruct : consigne de ton (« enthousiaste », « calme »…)."""
    return rpc("generate_voiceover", text=text, voice=voice, start=start, language=language, instruct=instruct, wait=True)


@mcp.tool()
def voiceover_script(script: str | list, voice: str | None = None, start: float | None = None, gap: float = 0.35) -> dict:
    """Narration complète : texte (paragraphes séparés par une ligne vide) ou liste [{"text", "voice"?, "start"?}].
    Les répliques sont générées et placées à la suite ; renvoie leurs positions (utile pour caler images et sous-titres)."""
    return rpc("voiceover_script", script=script, voice=voice, start=start, gap=gap, wait=True)


@mcp.tool()
def use_voice_file(path: str, start: float | None = None) -> dict:
    """Place une voix off existante (fichier audio ou génération précédente) sur la piste « Voix off »."""
    return rpc("use_voice_file", path=path, start=start)


# ============================================================================ Blender
@mcp.tool()
def blender_status() -> dict:
    """Blender installé localement : chemin et version."""
    return rpc("blender_status")


@mcp.tool()
def blender_render_scene(scene: dict, start: float | None = None, add_to_timeline: bool = True) -> dict:
    """Crée et rend une scène 3D avec Blender puis l'ajoute au montage (fond transparent par défaut).
    scene = {name, duration, transparent, engine: eevee|cycles|workbench, world:{color, strength},
     camera:{position, target, lens, orbit °/s} (omise = cadrage automatique),
     lights:[{type: sun|point|area|spot, position, energy, color, size}],
     objects:[{type: cube|sphere|icosphere|cylinder|cone|torus|ring|plane|monkey|text|model, text, path (.obj/.glb/.fbx/.stl/.ply),
               position, rotation (°), scale, size, extrude, bevel, subdivision,
               material:{color, metallic, roughness, emission, transmission, alpha},
               animation:{spin:[°/s], bounce, float, appear (s)}, keyframes:[{time, position, rotation, scale}]}],
     script: code bpy facultatif}. Repère : Z vers le haut."""
    return rpc("blender_render_scene", scene=scene, start=start, add_to_timeline=add_to_timeline, wait=True)


@mcp.tool()
def blender_run_script(script: str, duration: float = 5.0, transparent: bool = True, start: float | None = None) -> dict:
    """Exécute un script Python bpy dans Blender (modélisation procédurale, matériaux, animations…) puis rend
    l'animation et l'ajoute au montage. Disponibles : bpy, scene, math, make_material(spec, name), add_object(spec, i),
    fps, duration, frame_end. Caméra (cadrage auto) et lumières ajoutées si le script n'en crée pas."""
    return rpc("blender_run_script", script=script, duration=duration, transparent=transparent, start=start, wait=True)


@mcp.tool()
def blender_open(media_id: str) -> dict:
    """Ouvre dans Blender (interface) la scène .blend d'un rendu Blender du projet, pour retouche manuelle."""
    return rpc("blender_open", media_id=media_id)


# ============================================================================ IA locale
@mcp.tool()
def local_ai(message: str, apply: bool = True) -> dict:
    """Délègue une tâche de montage à l'IA locale configurée (Ollama ou llama.cpp). apply=false : simple proposition."""
    return rpc("ai_chat", message=message, apply=apply, wait=True)


# ============================================================================ montage automatique
@mcp.tool()
def autopilot(path: str | None = None, media_id: str | None = None, platform: str = "youtube", duration: str = "auto",
              music: str = "auto", mood: str = "auto", subtitles: bool = True, motion: bool = True, zooms: bool = True,
              audio_clean: bool = True, cut_fillers: bool = True, language: str | None = None) -> dict:
    """Montage AUTOMATIQUE de A à Z d'une vidéo pour une plateforme (youtube | shorts | tiktok | reels | instagram | square) :
    analyse, transcription, sélection des meilleurs passages, coupe des silences et hésitations, recadrage au format,
    zooms dynamiques, transitions, étalonnage, motion design (accroche + outro), sous-titres synchronisés, nettoyage audio,
    musique générée (mood : energetic | corporate | chill | cinematic | ambient), finitions et aperçu rendu.
    Crée et enregistre un nouveau projet. duration : « auto » (limite de la plateforme) ou secondes."""
    return rpc("autopilot", path=path, media_id=media_id, platform=platform, duration=duration, music=music, mood=mood,
               subtitles=subtitles, motion=motion, zooms=zooms, audio_clean=audio_clean, cut_fillers=cut_fillers,
               language=language, wait=True)


# ============================================================================ motion design
@mcp.tool()
def motion_templates() -> dict:
    """Modèles d'animation motion design « High-End SaaS / TROISCOUPS » et leurs propriétés (props)."""
    return rpc("motion_templates")


@mcp.tool()
def motion_storyboard(brief: str, duration: float = 15.0, tone: str | None = None) -> dict:
    """Storyboard au format du skill motion design : concept, segments de 2-4 s (visuel, texte avec pills,
    voix off, modèle d'animation + props), prompt anglais pour Runway/Kling/Luma/Pika, variations.
    Tu peux aussi écrire toi-même le storyboard et le passer à motion_video."""
    return rpc("motion_storyboard", brief=brief, duration=duration, tone=tone)


@mcp.tool()
def motion_video(brief: str | None = None, storyboard: dict | None = None, duration: float = 15.0, voice: str | None = None,
                 background: str = "style", start: float | None = None) -> dict:
    """Crée une vidéo motion design premium (fond nuit, cartes UI glass, pills lumineuses, mot par mot) :
    storyboard (brief → IA locale, ou storyboard fourni : {concept, segments:[{start, end, visual, text, voiceover,
    template, props}], prompt_en, variations}) → rendu → voix off (nom de voix, facultatif) → ajout au montage."""
    return rpc("motion_video", brief=brief, storyboard=storyboard, duration=duration, voice=voice, background=background,
               start=start, wait=True)


@mcp.tool()
def motion_render(scenes: list[dict], background: str = "style", start: float | None = None) -> dict:
    """Rend une séquence d'animations motion design et l'ajoute au montage.
    scenes = [{"template": "hook|statement|quote|ui_cards|progress|timeline|counter|checklist|toggles|chart|phone|outro|lower_third",
    "duration": 2-4 s, "props": {…}, "transition": "float|zoom|slide"}]. Mots clés en pill : **mot**.
    background : style (fond nuit animé) | transparent (incrustation)."""
    return rpc("motion_render", scenes=scenes, background=background, start=start, wait=True)


# ============================================================================ outils avancés
@mcp.tool()
def smart_reframe(aspect: str = "9:16") -> dict:
    """Recadrage intelligent pour les réseaux sociaux : passe le projet en 9:16, 1:1 ou 4:5 et anime le cadrage
    de chaque plan pour suivre les visages / le sujet."""
    return rpc("smart_reframe", aspect=aspect, wait=True)


@mcp.tool()
def enhance_voice(clip_ids: list[str], denoise: bool = True, voice: bool = True, bass: bool = False) -> dict:
    """Améliore la voix de clips : réduction de bruit, voix claire, basses."""
    return rpc("enhance_voice", clip_ids=clip_ids, denoise=denoise, voice=voice, bass=bass)


@mcp.tool()
def add_beat_markers(media_id: str, every: int = 4) -> dict:
    """Ajoute des marqueurs sur les temps de la musique (tous les `every` temps)."""
    return rpc("add_beat_markers", media_id=media_id, every=every)


# ============================================================================ rendu
@mcp.tool()
def preview_frame(time: float, width: int = 960):
    """Rend l'image EXACTE de la composition finale au temps donné (effets, textes, transitions inclus)."""
    r = rpc("snapshot", time=time, width=width)
    return [f"Composition à t={r['time']:.2f} s", _image(r["path"])]


@mcp.tool()
def export_video(path: str | None = None, preset: str = "youtube1080", options: dict | None = None,
                 range: str = "all", wait: bool = True) -> dict:
    """Exporte avec FFmpeg. preset : youtube1080 | youtube4k | hevc1080 | vertical | square | prores | webm | gif | mp3 | wav.
    options : {container, vcodec (h264|h265|h264_nvenc|prores|vp9|gif), width, height, fps, quality (max|high|medium|low),
    crf, preset (ultrafast…veryslow), abitrate, normalize (true = volume normalisé à -14 LUFS)}. range : all | inout. wait=true attend la fin du rendu."""
    r = rpc("export", path=path, preset=preset, options=options, range=range)
    if wait:
        st = rpc("wait_job", job_id=r["jobId"], timeout=3600)
        return {"path": r["path"], "status": st["status"], "error": st.get("error")}
    return r


@mcp.tool()
def job_status(job_id: str | None = None) -> Any:
    """État d'une tâche de fond (ou liste des tâches récentes si job_id est omis)."""
    return rpc("get_job", job_id=job_id) if job_id else rpc("list_jobs")


# ============================================================================ extensibilité
@mcp.tool()
def list_operations() -> list:
    """Toutes les opérations de l'éditeur, y compris celles ajoutées par des plugins."""
    return rpc("list_operations")


@mcp.tool()
def run_operation(method: str, params: dict | None = None) -> Any:
    """Appelle n'importe quelle opération de l'éditeur par son nom (voir list_operations), ex. opérations de plugins."""
    return rpc(method, **(params or {}))


if __name__ == "__main__":
    mcp.run("stdio")
