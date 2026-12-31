"""Opérations de motion design (UI, IA locale, Claude via MCP).

Direction artistique (skill « Motion Design TROISCOUPS / High-End SaaS Marketing ») :
fond dégradé bleu-nuit → violet (#0A0F2D → #1A0B3C), accents bleu électrique / cyan (#4D7CFF → #00D4FF),
cartes UI glass flottantes, mots-clés en pills lumineuses, apparition mot par mot, rythme très serré :
0-3 s accroche · 3-12 s développement avec UI animée · milieu démonstration · fin punchline + logo + claim.
"""
from __future__ import annotations

import json
import re

from .. import config
from ..core.editor import Editor, op
from ..core.events import bus
from ..core.jobs import jobs
from . import render as mrender

# Miroir documentaire des modèles du moteur JS (ui/motion/engine.js)
TEMPLATES = {
    "hook": {"label": "Accroche", "use": "0-3 s : accroche ultra forte", "props": {"kicker": "surtitre court", "text": "titre, **mot** = pill"}},
    "statement": {"label": "Phrase clé", "use": "développement", "props": {"text": "phrase courte, **mot** = pill", "sub": "sous-texte discret"}},
    "quote": {"label": "Citation", "use": "déclaration de marque", "props": {"text": "citation, **mot** = pill", "author": "signature"}},
    "ui_cards": {"label": "Cartes UI", "use": "bénéfices chiffrés", "props": {"title": "titre", "cards": "lignes « icône | libellé | valeur » (max 4)"}},
    "progress": {"label": "Progression", "use": "démonstration produit", "props": {"title": "titre carte", "label": "libellé", "value": "0-100", "toggles": "options, une par ligne", "caption": "texte à côté"}},
    "timeline": {"label": "Timeline", "use": "processus / étapes", "props": {"title": "titre", "steps": "étapes, une par ligne (max 6)"}},
    "counter": {"label": "Chiffre clé", "use": "preuve sociale", "props": {"value": "ex. 10 000 / 87 % / 3,2 M€", "label": "libellé", "icon": "icône"}},
    "checklist": {"label": "Bénéfices", "use": "liste d'arguments", "props": {"title": "titre", "items": "avantages, un par ligne (max 5)"}},
    "toggles": {"label": "Réglages UI", "use": "contrôle / personnalisation", "props": {"title": "titre carte", "items": "options, une par ligne", "slider": "« libellé | valeur »", "caption": "texte à côté"}},
    "chart": {"label": "Graphique", "use": "croissance / performance", "props": {"title": "titre", "values": "nombres séparés par des virgules", "delta": "ex. +187 %", "caption": "texte à côté"}},
    "phone": {"label": "Téléphone 3D", "use": "produit mobile", "props": {"app": "nom d'app", "metric": "chiffre", "caption": "texte à côté"}},
    "outro": {"label": "Outro logo", "use": "fin : punchline + logo + claim", "props": {"brand": "marque", "claim": "claim, **mot** = pill", "url": "mention", "icon": "icône du logo"}},
    "lower_third": {"label": "Bandeau", "use": "incrustation nom / fonction", "props": {"name": "nom", "role": "fonction"}},
}
ICONS = ["audience", "money", "time", "clients", "product", "chart", "spark", "check", "play", "bolt", "heart", "globe", "lock", "rocket", "video", "ai"]

STORYBOARD_SCHEMA = {
    "type": "object",
    "properties": {
        "concept": {"type": "string"},
        "segments": {"type": "array", "items": {"type": "object", "properties": {
            "start": {"type": "number"}, "end": {"type": "number"},
            "visual": {"type": "string"}, "text": {"type": "string"}, "voiceover": {"type": "string"},
            "template": {"type": "string", "enum": list(TEMPLATES)}, "props": {"type": "object"}},
            "required": ["start", "end", "visual", "text", "template", "props"]}},
        "prompt_en": {"type": "string"},
        "variations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["concept", "segments", "prompt_en"],
}

SKILL = """Tu es directeur artistique et motion designer senior, style « High-End SaaS Marketing » (Apple-like + fintech + outils IA),
référence absolue : la vidéo TROISCOUPS. Fond sombre bleu-nuit → violet (#0A0F2D → #1A0B3C), accents bleu électrique / cyan
(#4D7CFF → #00D4FF) et blanc pur, glow doux, stries de lumière horizontales, particules subtiles, profondeur de champ.
Cartes UI flottantes glass, barres de progression, timelines, toggles, sliders, pills lumineuses sur les mots clés,
icônes minimalistes, timeline avec miniatures et curseur, éléments 3D très soft (téléphone, cartes, logos).
Transitions : morphing doux, scale + fade, entrées « floating ». Typographie ultra-clean (SF Pro / Inter / Satoshi),
texte blanc, apparition mot par mot, JAMAIS de texte long à l'écran (max ~8 mots par plan).
Rythme très serré, segments de 2 à 4 secondes : 0-3 s accroche ultra forte (hook visuel + texte) ; 3-12 s développement
avec UI qui s'anime ; milieu : démonstration (timeline / arguments / bénéfices) ; fin : punchline + logo + claim.
Ton froid, intelligent, confiant, jamais vendeur agressif (ex. « Oui, cette vidéo est faite avec l'IA, mais l'IA n'a rien décidé. »).
Pense comme un publicitaire : chaque plan doit vendre une idée. Élégance et clarté plutôt qu'effet chargé."""


def _templates_doc() -> str:
    lines = [f"- {k} ({v['label']}, {v['use']}) props: " + json.dumps(v["props"], ensure_ascii=False) for k, v in TEMPLATES.items()]
    return "\n".join(lines) + f"\nIcônes disponibles : {', '.join(ICONS)}."


def _clean_storyboard(sb: dict, duration: float) -> dict:
    segs = []
    t = 0.0
    for s in sb.get("segments") or []:
        if not isinstance(s, dict):
            continue
        tpl = s.get("template") if s.get("template") in TEMPLATES else "statement"
        try:
            d = float(s.get("end", 0)) - float(s.get("start", 0))
        except (TypeError, ValueError):
            d = 3.0
        d = max(2.0, min(4.5, d if d > 0 else 3.0))
        props = s.get("props") if isinstance(s.get("props"), dict) else {}
        props = {k: ("\n".join(map(str, v)) if isinstance(v, list) else v) for k, v in props.items()}
        if tpl in ("statement", "hook", "quote") and not props.get("text"):
            props["text"] = s.get("text", "")
        segs.append({"start": round(t, 2), "end": round(t + d, 2), "visual": str(s.get("visual", "")),
                     "text": str(s.get("text", "")), "voiceover": str(s.get("voiceover") or ""),
                     "template": tpl, "props": props})
        t += d
    if segs and segs[0]["template"] not in ("hook", "quote", "counter"):
        segs[0]["template"] = "hook"
        segs[0]["props"].setdefault("text", segs[0]["text"])
    if segs and segs[-1]["template"] != "outro":
        segs.append({"start": round(t, 2), "end": round(t + 3.2, 2), "visual": "Punchline + logo lumineux + claim.",
                     "text": "", "voiceover": "", "template": "outro", "props": {}})
    sb["segments"] = segs
    sb.setdefault("variations", [])
    return sb


def _fallback_storyboard(brief: str, duration: float) -> dict:
    """Storyboard hors ligne (sans IA) respectant la structure du skill."""
    words = [w for w in re.split(r"\s+", brief.strip()) if w]
    key = max(words, key=len) if words else "IA"
    short = " ".join(words[:7]) if words else "Votre idée"
    return _clean_storyboard({
        "concept": f"{brief.strip()[:160]} — présenté avec l'élégance froide d'une marque SaaS premium.",
        "segments": [
            {"start": 0, "end": 3, "visual": "Fond nuit, kicker puis titre mot par mot, mot clé en pill lumineuse.",
             "text": short, "template": "hook", "props": {"kicker": "Nouveau", "text": short.replace(key, f"**{key}**", 1)}},
            {"start": 3, "end": 6, "visual": "Phrase clé centrée, sous-texte discret.", "text": "Chaque seconde compte.",
             "template": "statement", "props": {"text": "Chaque **seconde** compte.", "sub": "Un rythme maîtrisé."}},
            {"start": 6, "end": 9.5, "visual": "Trois cartes glass flottantes, chiffres qui comptent.", "text": "Résultats",
             "template": "ui_cards", "props": {}},
            {"start": 9.5, "end": 13, "visual": "Timeline horizontale, curseur qui avance sur les étapes.", "text": "Processus",
             "template": "timeline", "props": {}},
        ],
        "prompt_en": PROMPT_EN_TEMPLATE.format(subject=brief.strip()[:200]),
        "variations": ["Accroche par un chiffre clé (template counter) au lieu du titre.",
                       "Rythme plus nerveux : segments de 2 s et outro dès 10 s."],
    }, duration)


PROMPT_EN_TEMPLATE = ("Premium high-end SaaS marketing motion design, TROISCOUPS style: deep navy-to-violet gradient background "
                      "(#0A0F2D to #1A0B3C), soft realistic glow, subtle horizontal light streaks and faint particles, shallow depth of field. "
                      "Floating glassmorphism UI cards with rounded corners, progress bars, toggles, sliders, a horizontal timeline with "
                      "thumbnails and a moving playhead, minimal line icons, very soft 3D phone and logo with realistic lighting. "
                      "Ultra-clean typography (SF Pro / Inter), white text revealed word by word, key words highlighted in luminous pills "
                      "(semi-transparent fill, electric blue #4D7CFF to cyan #00D4FF glow). Smooth morphing, scale + fade, floating entrances, "
                      "tight rhythm, elegant and uncluttered, Apple-like. Subject: {subject}. 16:9, 4K, 60 fps.")


def make_storyboard(brief: str, duration: float = 15.0, tone: str | None = None, voice: bool = False) -> dict:
    from ..integrations import llm
    msgs = [
        {"role": "system", "content": SKILL + "\n\nTu réponds UNIQUEMENT par un objet JSON (pas de markdown) :\n"
         "{\"concept\": \"1-2 phrases\", \"segments\": [{\"start\", \"end\", \"visual\": \"composition, éléments, mouvement\", "
         "\"text\": \"texte à l'écran\", \"voiceover\": \"voix off (facultatif)\", \"template\", \"props\": {…}}], "
         "\"prompt_en\": \"prompt anglais ultra détaillé pour Runway/Kling/Luma/Pika/Midjourney video\", "
         "\"variations\": [\"1-2 alternatives de rythme ou d'accroche\"]}\n"
         "Chaque segment dure 2 à 4 s et utilise un modèle d'animation :\n" + _templates_doc()},
        {"role": "user", "content": f"Brief : {brief}\nDurée visée : {duration:.0f} s." + (f" Ton : {tone}." if tone else "")
         + " Remplis les props de chaque modèle avec des textes courts en français (mots clés en **pill**)."
         + (" Écris une voix off pour CHAQUE segment (champ voiceover) : une phrase parlée naturelle de 6 à 12 mots qui"
            " complète le texte à l'écran sans le répéter, ton froid et confiant." if voice else "")},
    ]
    try:
        sb = llm.ask_json(msgs, STORYBOARD_SCHEMA, retries=1, max_tokens=max(4096, int(config.settings.get("llm_max_tokens", 2048))))
        if not isinstance(sb, dict) or not sb.get("segments"):
            raise llm.LLMError("storyboard vide")
        sb.setdefault("prompt_en", PROMPT_EN_TEMPLATE.format(subject=brief[:200]))
        sb["source"] = "ia"
        return _clean_storyboard(sb, duration)
    except Exception as e:  # noqa: BLE001
        bus.log("motion", f"IA locale indisponible ({str(e)[:120]}) : storyboard de secours.", "warning")
        sb = _fallback_storyboard(brief, duration)
        sb["source"] = "secours"
        return sb


def storyboard_markdown(sb: dict) -> str:
    """Rendu au format obligatoire du skill (concept, storyboard, prompt, variations)."""
    out = ["### 1. Concept & Message principal", sb.get("concept", ""), "", "### 2. Storyboard seconde par seconde"]
    for s in sb.get("segments", []):
        out.append(f"- **{s['start']:.1f}–{s['end']:.1f} s** · *{TEMPLATES.get(s['template'], {}).get('label', s['template'])}* — {s['visual']}")
        if s.get("text"):
            out.append(f"  - Texte : {s['text']}")
        if s.get("voiceover"):
            out.append(f"  - Voix off : « {s['voiceover']} »")
    out += ["", "### 3. Prompt prêt à coller (Runway, Kling, Luma, Pika, Midjourney)", sb.get("prompt_en", "")]
    if sb.get("variations"):
        out += ["", "### 4. Variations"] + [f"- {v}" for v in sb["variations"]]
    return "\n".join(out)


def spec_from_storyboard(sb: dict, background: str = "style", accent: str | None = None, accent2: str | None = None) -> dict:
    scenes = [{"template": s["template"], "duration": round(s["end"] - s["start"], 2), "props": s.get("props") or {}}
              for s in sb.get("segments", [])]
    spec = {"name": "motion", "background": background, "scenes": scenes}
    if accent:
        spec["accent"] = accent
    if accent2:
        spec["accent2"] = accent2
    return spec


# =========================================================================== opérations
@op(category="motion")
def motion_templates(ed: Editor) -> dict:
    """Modèles d'animation motion design disponibles (style TROISCOUPS) et leurs propriétés."""
    ok, why = mrender.available()
    return {"templates": TEMPLATES, "icons": ICONS, "renderer": ok, "message": why}


@op(category="motion")
def motion_storyboard(ed: Editor, brief: str, duration: float = 15.0, tone: str | None = None, voiceover: bool = True) -> dict:
    """Storyboard motion design au format du skill (concept, segments de 2-4 s, prompt anglais, variations),
    écrit par l'IA locale (Ollama / llama.cpp) ; chaque segment est relié à un modèle d'animation."""
    sb = make_storyboard(brief, float(duration), tone, voice=bool(voiceover))
    sb["markdown"] = storyboard_markdown(sb)
    return sb


@op(category="motion")
def motion_render(ed: Editor, scenes: list[dict], background: str = "style", accent: str | None = None,
                  accent2: str | None = None, name: str = "motion", add_to_timeline: bool = True,
                  start: float | None = None, wait: bool = False, storyboard: dict | None = None) -> dict:
    """Rend une séquence motion design en vidéo et l'ajoute au projet.
    scenes = [{"template": "hook|statement|quote|ui_cards|progress|timeline|counter|checklist|toggles|chart|phone|outro|lower_third",
               "duration": s, "props": {…}, "transition": "float|zoom|slide"}] ; background : style | transparent."""
    from ..generators.ops import _run_generator
    if not scenes:
        raise ValueError("Aucune scène.")
    spec = {"name": name, "background": background, "scenes": scenes}
    if accent:
        spec["accent"] = accent
    if accent2:
        spec["accent2"] = accent2
    if storyboard:
        spec["storyboard"] = storyboard

    def fn(sp, job):
        sp = dict(sp)
        sp.pop("storyboard", None)
        return mrender.render(sp, job)["path"]
    return _run_generator(ed, "Motion design", "motion", spec, fn, add_to_timeline, start, "overlay", wait)


@op(category="motion")
def motion_video(ed: Editor, brief: str | None = None, storyboard: dict | None = None, duration: float = 15.0,
                 voice: str | None = None, background: str = "style", tone: str | None = None,
                 start: float | None = None, wait: bool = False) -> dict:
    """Vidéo motion design complète : storyboard IA (ou fourni) → rendu des animations → voix off synchronisée
    (voix du dossier Motion Studio, facultative) → ajout au montage."""
    if not brief and not storyboard:
        raise ValueError("Donnez un brief ou un storyboard.")
    at = ed.playhead if start is None else float(start)

    def work(job):
        sb = storyboard
        if not sb:
            job.set_progress(0.03, "Écriture du storyboard (IA)")
            sb = make_storyboard(brief or "", float(duration), tone, voice=bool(voice))
        else:
            sb = _clean_storyboard(dict(sb), float(duration))
        # 1) voix off d'abord : la durée de chaque plan s'adapte à sa réplique (synchronisation parfaite)
        takes: list[tuple[dict, dict]] = []
        prof = None
        if voice:
            from ..integrations import ops as iops, voices
            prof = iops._find_profile(voice)
            for s in sb["segments"]:          # repli : texte à l'écran si l'IA n'a pas écrit de voix off
                if not s.get("voiceover"):
                    p = s.get("props") or {}
                    src = s.get("text") or p.get("text") or p.get("claim") or p.get("caption") or p.get("title") or ""
                    s["voiceover"] = re.sub(r"\*\*", "", str(src)).strip()
            segs = [s for s in sb["segments"] if s.get("voiceover")]
            for i, s in enumerate(segs):
                if job.cancelled:
                    raise RuntimeError("Annulé")
                job.set_progress(0.06 + 0.44 * i / max(1, len(segs)), f"Voix off {i + 1}/{len(segs)} ({prof['name']})")
                try:
                    takes.append((s, voices.generate(s["voiceover"], prof["id"], prof.get("language") or "fr")))
                except Exception as e:  # noqa: BLE001
                    bus.log("motion", f"Voix off ignorée : {str(e)[:120]}", "warning")
            t = 0.0
            for s in sb["segments"]:
                d = s["end"] - s["start"]
                take = next((r for seg, r in takes if seg is s), None)
                if take and take.get("duration"):
                    d = max(d, float(take["duration"]) + 0.55)     # marge : entrée du plan + respiration
                s["start"], s["end"] = round(t, 2), round(t + d, 2)
                t += d
        sb["markdown"] = storyboard_markdown(sb)
        bus.emit("motion", {"type": "storyboard", "storyboard": sb})
        bus.log("motion", f"Storyboard : {len(sb['segments'])} plans — {sb.get('concept', '')[:100]}")
        # 2) rendu des animations
        base = 0.5 if voice else 0.12
        job.set_progress(base, "Rendu des animations")
        spec = spec_from_storyboard(sb, background)
        spec.update({"width": ed.project["settings"]["width"], "height": ed.project["settings"]["height"],
                     "fps": ed.project["settings"]["fps"]})

        class Sub:   # sous-progression du rendu
            cancelled = False

            def set_progress(self, p, m=None):
                job.set_progress(base + (0.97 - base) * p, m)

            def on_cancel(self, f):
                job.on_cancel(f)
        path = mrender.render(spec, Sub())["path"]
        from ..core import media as media_mod
        from ..core.project import make_clip
        m = media_mod.describe(path, generated={"kind": "motion", "spec": {**spec, "storyboard": sb}, "alpha": path.endswith(".webm")})
        m["name"] = f"Motion — {(brief or sb.get('concept', ''))[:40]}"
        with ed.lock:
            ed._push_undo()
            ed.project["media"][m["id"]] = m
            tr = ed._pick_track("video", at, at + m["duration"])
            c = make_clip(type="video", mediaId=m["id"], trackId=tr["id"], start=round(at, 4), duration=m["duration"], name=m["name"])
            ed.project["clips"][c["id"]] = c
            ed._touch()
        ed._prepare_media(m["id"])
        # 3) placement des voix off, calées sur le début de chaque plan
        voiced = 0
        if takes:
            from ..integrations import ops as iops
            for s, r in takes:
                iops._place_audio(ed, r["path"], f"Voix {prof['name']} — {s['voiceover'][:30]}", at + s["start"] + 0.3, True)
                voiced += 1
        bus.toast(f"Vidéo motion design prête ({len(sb['segments'])} plans)", "success")
        return {"mediaId": m["id"], "clipId": c["id"], "duration": round(m["duration"], 2),
                "segments": len(sb["segments"]), "voiceovers": voiced, "message": sb.get("concept", ""),
                "storyboard": sb["markdown"]}

    job = jobs.submit("motion", "Vidéo motion design", work)
    if wait:
        job.done_event.wait(3600)
        if job.status != "done":
            raise RuntimeError(job.error or "Interrompu")
        return job.result
    return {"jobId": job.id}
