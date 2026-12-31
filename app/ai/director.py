"""Directeur de montage piloté par une IA locale (Ollama / llama.cpp).

Boucle agent : l'IA reçoit l'état du projet (médias, analyses, timeline), répond en JSON
{"message", "actions": [{"op", "args"}], "done"} ; les actions sont exécutées via l'éditeur
(annulables), leurs résultats sont renvoyés à l'IA qui peut enchaîner, jusqu'à `done`.
Mode « proposer » : l'IA ne fait que suggérer ; l'utilisateur applique le plan d'un clic.
"""
from __future__ import annotations

import inspect
import json
import re
import threading
import time

from .. import config
from ..core.editor import OPS, Editor, op
from ..core.events import bus
from ..core.jobs import jobs
from ..core.project import clip_end, project_duration
from ..integrations import llm
from . import analysis, transcribe

MAX_STEPS = 6

# Actions autorisées pour l'IA locale (sous-ensemble documenté de l'API de l'éditeur)
ACTIONS = {
    "get_summary": "() état détaillé du projet",
    "find_best_moments": "(media_id, count=5, length=3) meilleurs passages [{start,end,score}] en temps source",
    "get_transcript": "(media_id) texte parlé horodaté (si transcrit)",
    "add_clip": "(media_id, start?, in_point?, out_point?, duration?) place un média ; start par défaut = fin de piste",
    "add_text": "(content, start, duration=4, preset?=title|subtitle|lowerthird|caption|credits|neon, style?)",
    "add_color": "(color='#000000', start, duration=3) carton de couleur",
    "set_transition": "(clip_id, type=fade|slideleft|slideright|slideup|slidedown|wipeleft|wiperight|zoomin|circle, duration=0.6)",
    "apply_look": "(clip_ids:[…], look=cinematic|warm|cold|vintage|noir|vivid|dream|cyber)",
    "add_effect": "(clip_ids:[…], effect, params?) effets : brightness, contrast, saturation, blur, vignette, grain, glow, sepia, grayscale…",
    "update_clip": "(clip_id, props) ex. {volume:0.5, speed:2, fadeIn:0.5, fadeOut:1, opacity:0.8, transform:{scale:1.2}}",
    "move_clip": "(clip_id, start)",
    "trim_clip": "(clip_id, start?, end?) nouvelles bornes sur la timeline",
    "split_clip": "(clip_id, time)",
    "delete_clips": "(clip_ids:[…], ripple=false)",
    "ken_burns": "(clip_id) zoom lent",
    "close_gaps": "() supprime les trous",
    "clear_timeline": "() vide la timeline",
    "set_project_settings": "(width?, height?, fps?) ex. vertical 1080x1920",
    "add_music": "(media_id, volume=0.6) musique de fond ajustée + atténuation sous la parole",
    "auto_subtitles": "(style=classic|social|boxed|yellow) sous-titres automatiques",
    "remove_silences": "(clip_id) supprime les silences",
    "split_at_scenes": "(clip_id) coupe aux changements de plan",
    "auto_edit": "(target_duration=30, style=dynamic|cinematic|vlog|social|documentary, music_media_id?, title?, aspect?) montage auto complet",
    "generate_voiceover": "(text, voice?, start?) voix off synthétisée (voix disponibles listées plus bas)",
    "generate_particles": "(type=snow|confetti|sparks|bokeh|stars|rain|fireflies|bubbles|dust, duration=5, start?)",
    "generate_background": "(type=gradient|aurora|synthwave|plasma|starfield|waves, duration=5, start?)",
    "generate_title3d": "(text, duration=4, start?)",
    "blender_render_scene": "(scene, start?) scène 3D rendue par Blender (schéma ci-dessous)",
    "add_marker": "(time, label)",
    "motion_video": "(brief, duration=15, voice?, background='style'|'transparent') vidéo motion design premium (storyboard + animations + voix off)",
    "motion_render": "(scenes:[{template, duration, props}], background='style') séquence motion design ; modèles : hook, statement, quote, ui_cards, progress, timeline, counter, checklist, toggles, chart, phone, outro, lower_third",
    "autopilot": "(media_id, platform='youtube'|'shorts'|'tiktok'|'reels'|'instagram'|'square', duration='auto') montage COMPLET automatique d'une vidéo (crée un nouveau projet)",
    "smart_reframe": "(aspect='9:16') recadrage intelligent qui suit les visages (vertical/carré)",
    "enhance_voice": "(clip_ids:[…]) réduction de bruit + voix claire",
    "add_beat_markers": "(media_id, every=4) marqueurs sur les temps de la musique",
}
INFO_ACTIONS = {"get_summary", "find_best_moments", "get_transcript"}
WAIT_ACTIONS = {"autopilot", "motion_video", "motion_render", "generate_particles", "generate_background", "generate_title3d", "blender_render_scene",
                "generate_voiceover", "auto_edit"}

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "message": {"type": "string"},
        "actions": {"type": "array", "items": {"type": "object", "properties": {
            "op": {"type": "string", "enum": list(ACTIONS)}, "args": {"type": "object"}}, "required": ["op", "args"]}},
        "done": {"type": "boolean"},
    },
    "required": ["message", "actions", "done"],
}

_history: list[dict] = []
_hist_lock = threading.Lock()


def _project_context(ed: Editor) -> str:
    p = ed.project
    s = p["settings"]
    lines = [f"Projet « {p['name']} » {s['width']}x{s['height']} {s['fps']} i/s, durée {project_duration(p):.2f} s, "
             f"tête de lecture {ed.playhead:.2f} s."]
    lines.append("MÉDIAS :")
    for m in list(p["media"].values())[:40]:
        d = f"- {m['id']} « {m['name']} » {m['kind']}"
        if m["kind"] != "image":
            d += f" {m.get('duration', 0):.1f}s"
        if m.get("width"):
            d += f" {m['width']}x{m['height']}"
        if m.get("hasAudio") and m["kind"] == "video":
            d += " (avec son)"
        res = analysis.get_analysis(m) if m.get("analysis") else None
        if res:
            sm = res.get("summary") or {}
            d += f" | plans:{sm.get('sceneCount')} mouvement:{sm.get('avgMotion')} visages:{sm.get('faceRatio')}"
            if sm.get("bpm"):
                d += f" BPM:{sm['bpm']}"
        if m.get("aiDescription"):
            d += f" | contenu : {m['aiDescription'][:220]}"
        if m.get("transcript"):
            t = transcribe.get_transcript(m)
            if t:
                d += f" | paroles : « {t.get('text', '')[:160]} »"
        lines.append(d)
    lines.append("TIMELINE (pistes de haut en bas) :")
    for t in p["tracks"]:
        clips = sorted((c for c in p["clips"].values() if c["trackId"] == t["id"]), key=lambda c: c["start"])
        desc = ", ".join(
            f"{c['id']}[{c['type']} {c['start']:.2f}-{clip_end(c):.2f}"
            + (f" «{(c.get('text') or {}).get('content', '')[:30]}»" if c["type"] == "text" else
               f" {p['media'].get(c.get('mediaId') or '', {}).get('name', '')}")
            + (f" transition:{c['transitionIn']['type']}" if c.get("transitionIn") else "")
            + (f" effets:{'/'.join(e['type'] for e in c['effects'])}" if c.get("effects") else " sans effet" if c["type"] in ("video", "image") else "")
            + (" muet" if c.get("muted") else "") + "]" for c in clips[:30])
        lines.append(f"- {t['id']} {t['kind']} « {t['name']} » : {desc or 'vide'}")
    try:
        from ..integrations import voices
        vs = [f"{v['name']} ({v['language']})" for v in voices.scan().get("profiles", [])]
        if vs:
            lines.append("VOIX OFF DISPONIBLES : " + ", ".join(vs))
    except Exception:
        pass
    return "\n".join(lines)


def _system_prompt(ed: Editor) -> str:
    from ..integrations.blender import SCENE_SCHEMA_DOC
    acts = "\n".join(f"- {k}{v}" for k, v in ACTIONS.items())
    return f"""Tu es le monteur vidéo IA de MontageAI Studio. Tu travailles sur le projet décrit ci-dessous et tu agis
en renvoyant des actions JSON exécutées par le logiciel (l'utilisateur peut tout annuler).
Réponds TOUJOURS par un unique objet JSON : {{"message": "explication courte en français pour l'utilisateur",
"actions": [{{"op": "nom", "args": {{...}}}}], "done": true|false}}.
- Utilise uniquement les identifiants (media_id, clip_id) présents dans le contexte ou renvoyés par les résultats.
  N'invente JAMAIS d'identifiant. Pour désigner un clip créé par une action précédente de la MÊME réponse,
  écris "$N" (N = numéro de l'action, à partir de 1) ; ex. add_clip puis set_transition {{"clip_id": "$2"}},
  apply_look {{"clip_ids": ["$1", "$2"]}}. Pour un clip DÉJÀ présent dans la timeline, utilise son identifiant clp_….
- Avant de mettre "done": true, vérifie que CHAQUE partie de la demande a été réalisée.
- Les temps sont en secondes. Les clips se placent à la suite si start est omis.
- Mets "done": false si tu as besoin du résultat de tes actions pour continuer (ex. find_best_moments) ;
  tu recevras alors les résultats. Sinon "done": true.
- Si la demande est une question, réponds dans "message" avec "actions": [].
ACTIONS DISPONIBLES :
{acts}
{SCENE_SCHEMA_DOC}

ÉTAT DU PROJET :
{_project_context(ed)}"""


def _call_action(ed: Editor, name: str, args: dict):
    if name not in ACTIONS:
        raise ValueError(f"Action inconnue : {name}")
    spec = OPS.get(name) or ed.extra_ops.get(name)
    if not spec:
        raise ValueError(f"Action indisponible : {name}")
    params = dict(args or {})
    # tolérance : alias fréquents des petits modèles
    for a, b in (("clip", "clip_id"), ("media", "media_id"), ("id", "clip_id" if "clip_id" in spec["signature"] else "media_id"),
                 ("clips", "clip_ids"), ("text_content", "content")):
        if a in params and b not in params and a not in spec["signature"]:
            params[b] = params.pop(a)
    if "clip_ids" in params and isinstance(params["clip_ids"], str):
        params["clip_ids"] = [params["clip_ids"]]
    if name in WAIT_ACTIONS and "wait" in spec["signature"]:
        params["wait"] = True
    sig = inspect.signature(spec["fn"])
    accepted = {k for k in sig.parameters if k != "self" and k != "ed"}
    dropped = [k for k in params if k not in accepted]
    params = {k: v for k, v in params.items() if k in accepted}
    # conversion tolérante selon les types attendus (les petits modèles se trompent souvent de type)
    for k in list(params):
        ann = str(sig.parameters[k].annotation)
        v = params[k]
        if "dict" in ann and not isinstance(v, dict):
            parsed = None
            if isinstance(v, str):
                try:
                    parsed = json.loads(v)
                except ValueError:
                    parsed = {w.strip().lower(): True for w in re.split(r"[,; ]+", v) if w.strip().lower() in ("bold", "italic", "shadow", "glow")} or None
            if isinstance(parsed, dict):
                params[k] = parsed
            else:
                params.pop(k)
                dropped.append(f"{k} (doit être un objet JSON)")
        elif "list" in ann and not isinstance(v, list) and v is not None and "str" not in ann.split("|")[0]:
            params[k] = [v]
        elif ("float" in ann or "int" in ann) and isinstance(v, str):
            try:
                params[k] = float(v) if "float" in ann else int(float(v))
            except ValueError:
                params.pop(k)
                dropped.append(k)
    result = ed.call(name, params, source="ia-locale")
    return result, dropped


_REF = re.compile(r"^\$(\d+)(?:\.(\w+))?$")


def _timeline_clips(ed: Editor) -> list[dict]:
    """Clips visuels dans l'ordre de lecture (pour interpréter « $N » quand il désigne un clip existant)."""
    p = ed.project
    vis = [c for c in p["clips"].values() if c["type"] in ("video", "image", "color")]
    return sorted(vis, key=lambda c: (c["start"], c["trackId"]))


def _resolve_refs(args, results, ed: Editor | None = None):
    """Remplace "$N" / "$N.champ" par l'identifiant renvoyé par la N-ième action de l'étape.
    Si l'étape n'a pas de N-ième action, "$N" désigne le N-ième clip vidéo de la timeline."""
    def res(v):
        if isinstance(v, str):
            m = _REF.match(v.strip())
            if m:
                i = int(m.group(1)) - 1
                if 0 <= i < len(results) and results[i].get("ok"):
                    out = results[i].get("result")
                    if isinstance(out, dict):
                        if m.group(2):
                            return out.get(m.group(2), v)
                        for k in ("clipId", "mediaId", "trackId", "id"):
                            if k in out:
                                return out[k]
                    return out
                if ed is not None and i >= len(results):
                    clips = _timeline_clips(ed)
                    if 0 <= i < len(clips):
                        return clips[i]["id"]
                ids = ", ".join(f"{c['id']}" for c in (_timeline_clips(ed) if ed else [])[:12])
                raise ValueError(f"Référence {v} invalide (action {i + 1} absente ou échouée). "
                                 f"Utilise les identifiants réels des clips : {ids or 'aucun clip'}.")
            return v
        if isinstance(v, list):
            return [res(x) for x in v]
        if isinstance(v, dict):
            return {k: res(x) for k, x in v.items()}
        return v
    return res(args)


def _short(v, n=600) -> str:
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


def run_turn(ed: Editor, message: str, apply: bool = True, job=None) -> dict:
    p = llm.provider()
    turn = job.id if job else None
    with _hist_lock:
        _history.append({"role": "user", "content": message})
        hist = list(_history[-12:])
    transcript_steps = []
    final_message = ""
    proposed: list[dict] = []
    last_fail = None
    reviewed = False
    for step in range(MAX_STEPS):
        if job:
            if job.cancelled:
                raise RuntimeError("Annulé")
            job.set_progress(min(0.9, 0.08 + step / MAX_STEPS), f"Réflexion de l'IA (étape {step + 1})")
        msgs = [{"role": "system", "content": _system_prompt(ed)}] + hist
        bus.emit("assistant", {"type": "thinking", "turn": turn, "step": step + 1})
        t0 = time.time()
        txt = p.chat(msgs, schema=RESPONSE_SCHEMA)
        try:
            data = llm.extract_json(txt)
        except llm.LLMError:
            data = {"message": txt.strip()[:1500], "actions": [], "done": True}
        if isinstance(data, list):
            data = {"message": "", "actions": data, "done": True}
        msg = str(data.get("message") or "").strip()
        actions = [a for a in (data.get("actions") or []) if isinstance(a, dict) and a.get("op")]
        done = bool(data.get("done", True)) or not actions
        final_message = msg or final_message
        hist.append({"role": "assistant", "content": json.dumps({"message": msg, "actions": actions, "done": done}, ensure_ascii=False)})
        entry = {"step": step + 1, "message": msg, "actions": actions, "results": [], "seconds": round(time.time() - t0, 1)}
        bus.emit("assistant", {"type": "step", "turn": turn, **entry})
        if not apply:
            # mode proposition : n'exécute que les requêtes d'information
            info = [a for a in actions if a["op"] in INFO_ACTIONS]
            proposed += [a for a in actions if a["op"] not in INFO_ACTIONS]
            if not info or done:
                transcript_steps.append(entry)
                break
            actions = info
        results = []
        for i, a in enumerate(actions):
            if job and job.cancelled:
                raise RuntimeError("Annulé")
            bus.emit("assistant", {"type": "action", "turn": turn, "step": step + 1, "index": i, "op": a["op"],
                                   "status": "running", "t": time.time()})
            ta = time.time()
            try:
                r, dropped = _call_action(ed, a["op"], _resolve_refs(a.get("args") or {}, results, ed))
                results.append({"op": a["op"], "ok": True, "result": r, **({"ignored_args": dropped} if dropped else {})})
                bus.log("ia-locale", f"{a['op']} ✓")
                bus.emit("assistant", {"type": "action", "turn": turn, "step": step + 1, "index": i, "op": a["op"],
                                       "status": "ok", "seconds": round(time.time() - ta, 1), "result": _short(r, 300)})
            except Exception as e:  # noqa: BLE001
                results.append({"op": a["op"], "ok": False, "error": str(e)[:300]})
                bus.log("ia-locale", f"{a['op']} ✗ {str(e)[:160]}", "warning")
                bus.emit("assistant", {"type": "action", "turn": turn, "step": step + 1, "index": i, "op": a["op"],
                                       "status": "error", "error": str(e)[:300]})
        entry["results"] = [{**{k: v for k, v in r.items() if k != "result"},
                             **({"result": _short(r["result"], 300)} if "result" in r else {})} for r in results]
        transcript_steps.append(entry)
        bus.emit("assistant", {"type": "results", "turn": turn, "step": step + 1, "results": entry["results"]})
        failed = any(not r["ok"] for r in results)
        if done and not failed:
            if reviewed or not results:
                break
            reviewed = True   # relecture : l'IA vérifie que toute la demande est couverte
            hist.append({"role": "user", "content": "RÉSULTATS : " + _short(results, 2500) +
                         f"\nRELECTURE : relis la demande initiale « {message} » et compare-la à l'ÉTAT DU PROJET (effets, transitions, textes). "
                         "Si une partie n'est pas encore réalisée, renvoie les actions manquantes ; sinon renvoie "
                         "\"actions\": [] et \"done\": true."})
            continue
        sig_fail = json.dumps([(a["op"], a.get("args")) for a, r in zip(actions, results) if not r["ok"]], sort_keys=True, default=str)
        if failed and sig_fail == last_fail:
            bus.emit("assistant", {"type": "step", "turn": turn, "step": step + 1, "message": "L'IA répète une action en échec : arrêt.", "actions": [], "results": []})
            final_message = (final_message + " (Arrêt : une action échoue de façon répétée.)").strip()
            break
        last_fail = sig_fail if failed else None
        hist.append({"role": "user", "content": "RÉSULTATS DES ACTIONS : " + _short(results, 3500) +
                     ("\nCertaines actions ont échoué : corrige-les." if failed else "\nContinue ou termine avec done=true.")})
    with _hist_lock:
        _history.append({"role": "assistant", "content": final_message or "(actions effectuées)"})
        del _history[:-30]
    return {"message": final_message, "steps": transcript_steps, "proposed": proposed, "applied": apply}


# =========================================================================== opérations
@op(category="ia-locale")
def ai_chat(ed: Editor, message: str, apply: bool = True, wait: bool = False) -> dict:
    """Demande à l'IA locale (Ollama / llama.cpp) de réaliser ou de proposer un montage.
    apply=false : l'IA propose un plan sans rien modifier (voir ai_apply_plan)."""
    eng = config.settings.get("ai_engine", "ollama")
    label = "Ollama" if eng == "ollama" else "llama.cpp"
    job = jobs.submit("ia-locale", f"IA locale ({label})", lambda j: run_turn(ed, message, apply, j))
    bus.emit("assistant", {"type": "user", "message": message, "jobId": job.id, "turn": job.id, "apply": apply})
    if wait:
        job.done_event.wait(3600)
        if job.status != "done":
            raise RuntimeError(job.error or "Interrompu")
        return job.result
    return {"jobId": job.id}


@op(category="ia-locale")
def ai_apply_plan(ed: Editor, actions: list[dict]) -> dict:
    """Applique un plan d'actions proposé par l'IA locale."""
    out = []
    for a in actions:
        try:
            r, _ = _call_action(ed, a["op"], a.get("args") or {})
            out.append({"op": a["op"], "ok": True})
        except Exception as e:  # noqa: BLE001
            out.append({"op": a["op"], "ok": False, "error": str(e)[:300]})
    return {"results": out}


@op(category="ia-locale")
def ai_reset_chat(ed: Editor) -> dict:
    """Efface la mémoire de conversation de l'IA locale."""
    with _hist_lock:
        _history.clear()
    return {"ok": True}


@op(category="ia-locale")
def ai_describe_media(ed: Editor, media_ids: list[str] | str | None = None, vision: bool = True, wait: bool = False) -> dict:
    """L'IA locale décrit le contenu des vidéos (images clés si le modèle gère la vision, sinon analyse + paroles).
    La description est ensuite utilisée pour les montages automatiques."""
    if isinstance(media_ids, str):
        media_ids = [media_ids]
    medias = [ed._media(i) for i in media_ids] if media_ids else \
        [m for m in ed.project["media"].values() if m["kind"] in ("video", "image")]

    def work(job):
        done = {}
        for i, m in enumerate(medias):
            job.set_progress(i / max(1, len(medias)), f"Description de {m['name']}")
            res = analysis.analyze(m) if m["kind"] == "video" else None
            facts = json.dumps((res or {}).get("summary") or {}, ensure_ascii=False)
            t = transcribe.get_transcript(m) if m.get("transcript") else None
            prompt = (f"Décris en 2 à 3 phrases, en français, le contenu de ce média « {m['name']} » "
                      f"(sujet, lieu, ambiance, actions, moments forts) pour aider au montage. Données techniques : {facts}."
                      + (f" Paroles : « {t['text'][:800]} »" if t else ""))
            images = None
            if vision:
                sheet = analysis.contact_sheet(m, 6 if m["kind"] == "video" else 1)
                images = [sheet]
            p = llm.provider()
            try:
                txt = p.chat([{"role": "user", "content": prompt}], images=images, max_tokens=300)
            except llm.LLMError:
                txt = p.chat([{"role": "user", "content": prompt + " (Pas d'image disponible : déduis-le du nom et des données.)"}], max_tokens=300)
            desc = txt.strip()[:600]
            done[m["id"]] = desc

            def apply(pj, mid=m["id"], d=desc):
                if mid in pj["media"]:
                    pj["media"][mid]["aiDescription"] = d
            ed.mutate_bg(apply)
            bus.log("ia-locale", f"{m['name']} : {desc[:140]}")
        return done

    job = jobs.submit("ia-locale", "Description des médias (IA locale)", work)
    if wait:
        job.done_event.wait(3600)
        return job.result or {"error": job.error}
    return {"jobId": job.id}


@op(category="ia-locale")
def ai_blender_scene(ed: Editor, prompt: str, duration: float = 5.0, transparent: bool = True,
                     add_to_timeline: bool = True, start: float | None = None, wait: bool = False) -> dict:
    """L'IA locale conçoit une scène 3D à partir d'une description, puis Blender la rend et l'ajoute au montage."""
    from ..integrations.blender import SCENE_SCHEMA_DOC
    from ..integrations import ops as integ_ops

    def work(job):
        job.set_progress(0.05, "Conception de la scène par l'IA")
        msgs = [{"role": "system", "content": "Tu es un artiste 3D. Tu réponds uniquement par un JSON de scène Blender valide.\n" + SCENE_SCHEMA_DOC},
                {"role": "user", "content": f"Crée une scène de {duration} s, fond {'transparent' if transparent else 'opaque'} : {prompt}. "
                                            "Soigne les matériaux, l'éclairage et une animation élégante. Ne mets pas de position de caméra (cadrage automatique) sauf si nécessaire."}]
        scene = llm.ask_json(msgs, {})
        if not isinstance(scene, dict):
            raise llm.LLMError("Scène invalide renvoyée par l'IA.")
        scene["duration"] = float(duration)
        scene["transparent"] = bool(transparent)
        # cadrage automatique (les modèles placent souvent la caméra trop près) ; texte face caméra
        cam = scene.get("camera") if isinstance(scene.get("camera"), dict) else {}
        cam.pop("position", None)
        cam.pop("target", None)
        scene["camera"] = cam
        for L in scene.get("lights") or []:
            if isinstance(L, dict) and str(L.get("type", "")).lower() == "sun" and float(L.get("energy") or 0) > 10:
                L["energy"] = 4
        for o in scene.get("objects") or []:
            if isinstance(o, dict) and o.get("type") == "text" and list(o.get("rotation") or [0, 0, 0]) == [0, 0, 0]:
                o["rotation"] = [90, 0, 0]
            mat = o.get("material") if isinstance(o, dict) else None
            if isinstance(mat, dict) and float(mat.get("emission") or 0) > 4:
                mat["emission"] = 4
        scene.setdefault("name", "ia")
        bus.log("ia-locale", f"Scène 3D conçue : {len(scene.get('objects') or [])} objet(s)")
        return integ_ops.blender_render_scene(ed, scene, add_to_timeline, start, wait=True)

    job = jobs.submit("blender", "Scène 3D IA + Blender", work)
    if wait:
        job.done_event.wait(3600)
        if job.status != "done":
            raise RuntimeError(job.error or "Interrompu")
        return job.result
    return {"jobId": job.id}
