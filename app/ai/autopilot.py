"""Montage automatique de A à Z (« Autopilot »).

L'utilisateur fournit une vidéo et une plateforme ; le pipeline réalise réellement :
analyse → transcription → compréhension (IA locale, repli algorithmique) → découpe (silences, hésitations,
passages faibles) → assemblage → format plateforme (recadrage suivi du sujet / fond flouté) → zooms dynamiques
→ transitions & étalonnage → motion design (accroche + outro) → sous-titres synchronisés → nettoyage audio →
musique générée et atténuée sous la parole → finitions → enregistrement du projet → aperçu rendu.
Chaque étape publie sa progression (événements « autopilot ») pour l'interface.
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
from pathlib import Path

import numpy as np

from .. import config
from ..core import media as media_mod
from ..core import renderer
from ..core.editor import Editor, op
from ..core.events import bus
from ..core.jobs import jobs
from ..core.project import clip_end, make_clip, new_project
from . import analysis, transcribe

PLATFORMS = {
    "youtube": {"label": "YouTube", "w": 1920, "h": 1080, "max": None, "export": "youtube1080", "subs": "classic",
                "mood": "corporate", "look": "cinematic", "zoom": 1.08, "cta": "Abonnez-vous"},
    "shorts": {"label": "YouTube Shorts", "w": 1080, "h": 1920, "max": 59, "export": "vertical", "subs": "social",
               "mood": "energetic", "look": "vivid", "zoom": 1.14, "cta": "Abonne-toi"},
    "tiktok": {"label": "TikTok", "w": 1080, "h": 1920, "max": 90, "export": "vertical", "subs": "social",
               "mood": "energetic", "look": "vivid", "zoom": 1.14, "cta": "Suis-moi"},
    "reels": {"label": "Instagram Reels", "w": 1080, "h": 1920, "max": 90, "export": "vertical", "subs": "social",
              "mood": "chill", "look": "warm", "zoom": 1.12, "cta": "Suis-moi"},
    "instagram": {"label": "Instagram (4:5)", "w": 1080, "h": 1350, "max": 60, "export": "square", "subs": "boxed",
                  "mood": "chill", "look": "warm", "zoom": 1.1, "cta": "Suis-moi"},
    "square": {"label": "Carré (1:1)", "w": 1080, "h": 1080, "max": 60, "export": "square", "subs": "boxed",
               "mood": "corporate", "look": "vivid", "zoom": 1.1, "cta": "Abonnez-vous"},
}
FILLERS = {"euh", "euhh", "euuh", "heu", "heuu", "hum", "humm", "hmm", "mmh", "mh", "uh", "um", "umm", "erm", "eh", "bah", "ben"}
STEPS = [
    ("prepare", "Préparation"), ("analyze", "Analyse de la vidéo"), ("transcribe", "Transcription de la parole"),
    ("understand", "Compréhension du contenu (IA)"), ("cut", "Découpe : silences, hésitations, passages faibles"),
    ("assemble", "Assemblage de la timeline"), ("format", "Adaptation au format"), ("zoom", "Zooms dynamiques"),
    ("fx", "Transitions & étalonnage"), ("motion", "Motion design (accroche & outro)"), ("subs", "Sous-titres synchronisés"),
    ("audio", "Nettoyage audio"), ("music", "Musique de fond"), ("finish", "Rythme & finitions"),
    ("preview", "Aperçu du résultat"),
]


class Run:
    """État d'une exécution, diffusé à l'interface."""

    def __init__(self, job, platform: str, source: str) -> None:
        self.job = job
        self.platform = platform
        self.source = source
        self.steps = [{"id": k, "label": l, "status": "pending", "detail": "", "seconds": None} for k, l in STEPS]
        self.t0 = {}
        self.summary: dict = {}

    def emit(self) -> None:
        bus.emit("autopilot", {"jobId": self.job.id, "platform": self.platform, "source": self.source,
                               "steps": self.steps, "summary": self.summary, "progress": self.job.progress})

    def step(self, sid: str, detail: str = "") -> None:
        if self.job.cancelled:
            raise RuntimeError("Annulé")
        for s in self.steps:
            if s["status"] == "running":
                s["status"] = "done"
                s["seconds"] = round(time.time() - self.t0[s["id"]], 1)
        st = next(s for s in self.steps if s["id"] == sid)
        st["status"], st["detail"] = "running", detail
        self.t0[sid] = time.time()
        idx = [s["id"] for s in self.steps].index(sid)
        self.job.set_progress(idx / len(self.steps), st["label"])
        self.emit()

    def detail(self, sid: str, text: str, status: str | None = None) -> None:
        st = next(s for s in self.steps if s["id"] == sid)
        st["detail"] = text
        if status:
            st["status"] = status
            if status in ("done", "skipped", "error"):
                st["seconds"] = round(time.time() - self.t0.get(sid, time.time()), 1)
        self.emit()

    def sub(self, sid: str, frac: float, msg: str = "") -> None:
        idx = [s["id"] for s in self.steps].index(sid)
        self.job.set_progress((idx + max(0.0, min(1.0, frac))) / len(self.steps), msg or None)
        if msg:
            self.detail(sid, msg)

    def finish(self) -> None:
        for s in self.steps:
            if s["status"] == "running":
                s["status"] = "done"
                s["seconds"] = round(time.time() - self.t0[s["id"]], 1)
            elif s["status"] == "pending":
                s["status"] = "skipped"
        self.emit()


# ============================================================================ décisions éditoriales
def _sentences(tr: dict) -> list[dict]:
    """Phrases (segments Whisper) avec leurs mots utiles et les intervalles d'hésitation."""
    out = []
    for i, s in enumerate(tr.get("segments", [])):
        words = [w for w in s.get("words", []) if w["end"] > w["start"]]

        def is_filler(k, w):
            raw = w["word"].strip().lower()
            if re.sub(r"[^\w']", "", raw) in FILLERS:
                return True
            # « Eux, … » en tête de phrase = « euh » mal transcrit (hésitation)
            return k == 0 and raw in ("eux,", "eux…", "eux...")
        flags = [is_filler(k, w) for k, w in enumerate(words)]
        clean = [w for w, f in zip(words, flags) if not f]
        fill = [w for w, f in zip(words, flags) if f]
        if not clean:
            continue
        text = " ".join(w["word"].strip() for w in clean)
        out.append({"id": len(out), "start": clean[0]["start"], "end": clean[-1]["end"], "text": text,
                    "words": clean, "fillers": fill})
    return out


def _sentence_scores(sents: list[dict], res: dict) -> list[float]:
    score = np.asarray(res.get("score") or [0.0], dtype=float)
    step = float(res.get("step", 0.5))
    out = []
    for i, s in enumerate(sents):
        a, b = int(s["start"] / step), max(int(s["start"] / step) + 1, int(s["end"] / step))
        vis = float(score[a:b].mean()) if b <= len(score) and b > a else 0.0
        density = len(s["words"]) / max(0.5, s["end"] - s["start"])          # débit (mots/s)
        pos = 1.0 if i == 0 else (0.6 if i == len(sents) - 1 else 0.0)       # accroche et conclusion
        out.append(vis * 0.6 + min(density, 4) * 0.25 + pos)
    return out


def _ask_ai(sents: list[dict], res: dict, target: float | None, platform: dict, m: dict) -> dict | None:
    from ..integrations import llm
    listing = "\n".join(f"[{s['id']}] {s['start']:.1f}-{s['end']:.1f}s : {s['text']}" for s in sents[:220])
    summary = json.dumps(res.get("summary") or {}, ensure_ascii=False)
    msgs = [
        {"role": "system", "content": "Tu es un monteur vidéo expert des réseaux sociaux. Tu sélectionnes les phrases qui rendent la vidéo "
         "captivante et compréhensible, tu supprimes les répétitions, les digressions et les faux départs. Tu gardes l'ordre chronologique. "
         "Réponds uniquement en JSON."},
        {"role": "user", "content": f"Vidéo « {m['name']} » pour {platform['label']}. Analyse : {summary}.\n"
         f"Durée cible : {'libre (garder tout ce qui est utile)' if not target else f'{target:.0f} secondes maximum'}.\n"
         f"Transcription (id, temps, texte) :\n{listing}\n\n"
         "Renvoie : {\"keep\": [ids des phrases à garder, ordre chronologique], \"highlights\": [ids des 2-4 phrases les plus fortes], "
         "\"title\": \"titre court (max 6 mots)\", \"hook\": \"accroche écran (max 7 mots, mot clé entre **astérisques**)\", "
         "\"mood\": \"energetic|corporate|chill|cinematic|ambient\", \"summary\": \"une phrase\"}"},
    ]
    schema = {"type": "object", "properties": {
        "keep": {"type": "array", "items": {"type": "integer"}}, "highlights": {"type": "array", "items": {"type": "integer"}},
        "title": {"type": "string"}, "hook": {"type": "string"}, "mood": {"type": "string"}, "summary": {"type": "string"}},
        "required": ["keep", "title", "hook", "mood"]}
    try:
        d = llm.ask_json(msgs, schema, retries=1, max_tokens=2048)
        if not isinstance(d, dict) or not isinstance(d.get("keep"), list):
            return None
        return d
    except Exception as e:  # noqa: BLE001
        bus.log("autopilot", f"IA locale indisponible : {str(e)[:120]}", "warning")
        return None


def _speech_intervals(sents: list[dict], keep_ids: set[int], cut_fillers: bool) -> list[list[float]]:
    pre, post = 0.12, 0.2
    iv: list[list[float]] = []
    for s in sents:
        if s["id"] not in keep_ids:
            continue
        cur = [max(0.0, s["start"] - pre), s["end"] + post]
        pieces = [cur]
        if cut_fillers:
            for f in s["fillers"]:
                if s["start"] < f["start"] < s["end"]:     # hésitation au milieu de la phrase : on la retire
                    last = pieces[-1]
                    if f["start"] - last[0] > 0.25:
                        pieces[-1] = [last[0], f["start"] - 0.02]
                        pieces.append([f["end"] + 0.03, last[1]])
        iv += [p for p in pieces if p[1] - p[0] > 0.25]
    iv.sort()
    merged: list[list[float]] = []
    for a, b in iv:
        if merged and a - merged[-1][1] < 0.22:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def _visual_intervals(res: dict, dur: float, target: float | None) -> list[list[float]]:
    """Vidéo sans parole : meilleurs passages (2-4 s), hors plans sombres/flous, ordre chronologique."""
    total = target or min(dur, max(15.0, dur * 0.6))
    length = 3.0 if total > 20 else 2.2
    n = max(1, int(total / length))
    moments = analysis.best_moments(res, n, length, min_gap=0.3)
    return sorted([[m["start"], m["end"]] for m in moments])


# ============================================================================ pipeline
def run(ed: Editor, media_path: str | None, media_id: str | None, platform: str, opts: dict, job) -> dict:
    P = PLATFORMS[platform]
    R = Run(job, platform, Path(media_path).name if media_path else "")
    W, H = P["w"], P["h"]
    target = opts.get("duration")
    target = float(target) if target not in (None, "", "auto", 0) else P["max"]
    stats: dict = {"platform": P["label"]}

    # ------------------------------------------------------------------ 1. préparation
    R.step("prepare", "Création du projet")
    if media_id and media_id in ed.project["media"]:
        m = dict(ed.project["media"][media_id])
        media_path = m["path"]
    elif media_path:
        m = media_mod.describe(media_path)
    else:
        raise ValueError("Aucune vidéo fournie.")
    if m["kind"] != "video":
        raise ValueError("Le montage automatique nécessite une vidéo.")
    R.source = m["name"]
    src_dur = float(m["duration"])
    with ed.lock:
        old = ed.project
        if old.get("path") and ed.dirty:
            try:
                Editor.save_project(ed)
            except Exception:
                pass
        ed.project = new_project(f"{Path(m['name']).stem} — {P['label']}", W, H, 30)
        ed.undo_stack.clear()
        ed.redo_stack.clear()
        m = dict(m)
        ed.project["media"][m["id"]] = m
        ed._touch()
    ed._prepare_media(m["id"])
    stats["sourceDuration"] = round(src_dur, 1)
    R.detail("prepare", f"{m['name']} · {m.get('width')}×{m.get('height')} · {src_dur:.1f} s → {P['label']} {W}×{H}")

    # ------------------------------------------------------------------ 2. analyse
    R.step("analyze", "Plans, mouvement, netteté, volume…")
    sub = _SubJob(R, "analyze")
    res = analysis.analyze(m, sub)
    sm = res.get("summary") or {}
    R.detail("analyze", f"{sm.get('sceneCount', 1)} plan(s) · silence {int(100 * sm.get('silenceRatio', 0))} % · "
                        f"volume moyen {sm.get('avgLoudnessDb', '?')} dB")

    # ------------------------------------------------------------------ 3. transcription
    tr = None
    sents: list[dict] = []
    if m.get("hasAudio"):
        R.step("transcribe", "Chargement du modèle Whisper…")
        try:
            tr = transcribe.transcribe(m, opts.get("language") or None, None, _SubJob(R, "transcribe"), keep_fillers=True)
            sents = _sentences(tr)
            nfill = sum(len(s["fillers"]) for s in sents)
            speech = sum(s["end"] - s["start"] for s in sents)
            R.detail("transcribe", f"{len(sents)} phrase(s) · langue {tr.get('language')} · {nfill} hésitation(s) détectée(s) · "
                                   f"parole {int(100 * speech / max(1, src_dur))} % du temps")
        except Exception as e:  # noqa: BLE001
            R.detail("transcribe", f"Transcription impossible : {str(e)[:150]}", "error")
    else:
        R.step("transcribe")
        R.detail("transcribe", "Pas de piste audio", "skipped")
    speech_mode = bool(sents) and sum(s["end"] - s["start"] for s in sents) > 0.2 * src_dur

    # ------------------------------------------------------------------ 4. compréhension (IA)
    R.step("understand", "Lecture du contenu par l'IA locale…")
    ai = _ask_ai(sents, res, target, P, m) if speech_mode else None
    keep_ids: set[int] = set()
    highlights: set[int] = set()
    title, hook, mood = Path(m["name"]).stem.replace("_", " ")[:40], None, P["mood"]
    if speech_mode:
        scores = _sentence_scores(sents, res)
        if ai:
            keep_ids = {int(i) for i in ai.get("keep", []) if isinstance(i, (int, float)) and 0 <= int(i) < len(sents)}
            highlights = {int(i) for i in ai.get("highlights", []) if isinstance(i, (int, float))}
            title = (ai.get("title") or title)[:60]
            hook = ai.get("hook") or None
            if ai.get("mood") in ("energetic", "corporate", "chill", "cinematic", "ambient"):
                mood = ai["mood"]
        if not keep_ids:       # repli : tout garder puis élaguer par score si trop long
            keep_ids = {s["id"] for s in sents}
        # respect de la durée cible : on retire les phrases les moins fortes (jamais la 1re)
        def kept_len():
            return sum(s["end"] - s["start"] + 0.3 for s in sents if s["id"] in keep_ids)
        order = sorted((s["id"] for s in sents if s["id"] in keep_ids), key=lambda i: scores[i])
        while target and kept_len() > target and len(keep_ids) > 1:
            victim = next((i for i in order if i in keep_ids and i != sents[0]["id"]), None)
            if victim is None:
                break
            keep_ids.discard(victim)
            order.remove(victim)
        if not highlights:
            highlights = set(sorted(keep_ids, key=lambda i: -scores[i])[:3])
        if not hook:
            first = sents[min(keep_ids)]["text"]
            words = first.split()[:6]
            key_w = max(words, key=len) if words else ""
            hook = " ".join(f"**{w}**" if w == key_w else w for w in words)
        R.detail("understand", f"{'IA locale' if ai else 'Sélection automatique (IA indisponible)'} · {len(keep_ids)}/{len(sents)} phrase(s) gardée(s)"
                               f" · titre « {title} »", "done")
    else:
        R.detail("understand", "Vidéo sans parole : sélection visuelle des meilleurs moments", "done")
    stats["title"] = title

    # ------------------------------------------------------------------ 5. découpe
    R.step("cut")
    if speech_mode:
        intervals = _speech_intervals(sents, keep_ids, opts.get("cut_fillers", True))
    else:
        intervals = _visual_intervals(res, src_dur, target)
    intervals = [[max(0.0, a), min(src_dur, b)] for a, b in intervals if min(src_dur, b) - max(0.0, a) > 0.3]
    if not intervals:
        intervals = [[0.0, src_dur if not target else min(src_dur, target)]]
    kept = sum(b - a for a, b in intervals)
    stats.update({"cuts": len(intervals), "removedSeconds": round(src_dur - kept, 1)})
    R.detail("cut", f"{len(intervals)} segment(s) conservé(s) · {src_dur - kept:.1f} s supprimées "
                    f"({int(100 * (src_dur - kept) / max(1, src_dur))} %)")

    # ------------------------------------------------------------------ 6. assemblage
    R.step("assemble")
    with ed.lock:
        ed._push_undo()
        p = ed.project
        v1 = next(t for t in reversed(p["tracks"]) if t["kind"] == "video")
        clips: list[dict] = []
        tpos = 0.0
        for a, b in intervals:
            c = make_clip(type="video", mediaId=m["id"], trackId=v1["id"], start=round(tpos, 4), duration=round(b - a, 4),
                          name=m["name"], fit="fill" if (W / H) != (m["width"] / max(1, m["height"])) else "fit")
            c["in"] = round(a, 4)
            c["audioFadeIn"] = c["audioFadeOut"] = 0.03          # pas de clic aux raccords
            p["clips"][c["id"]] = c
            clips.append(c)
            tpos += b - a
        content_end = tpos
        ed._touch()
    R.detail("assemble", f"{len(clips)} plan(s) · durée {content_end:.1f} s")

    # ------------------------------------------------------------------ 7. format
    R.step("format")
    src_ratio = m["width"] / max(1, m["height"])
    dst_ratio = W / H
    if abs(src_ratio - dst_ratio) < 0.02:
        R.detail("format", "Même format que la source", "done")
    elif dst_ratio < src_ratio:      # paysage -> vertical / carré : recadrage qui suit le sujet
        from .features import _face_track
        for i, c in enumerate(clips):
            R.sub("format", i / len(clips), f"Suivi du sujet {i + 1}/{len(clips)}")
            trk = _face_track(m, c["in"], c["in"] + c["duration"], 0.5)
            scale = max(W / m["width"], H / m["height"])
            over = max(0.0, m["width"] * scale - W)
            kfs = []
            for t, x in trk:
                off = max(-over / 2, min(over / 2, (0.5 - x) * m["width"] * scale))
                kfs.append({"t": round(t - c["in"], 3), "v": round(off, 1), "ease": "linear"})
            with ed.lock:
                cc = ed.project["clips"][c["id"]]
                cc["fit"] = "fill"
                if len(kfs) >= 2 and max(k["v"] for k in kfs) - min(k["v"] for k in kfs) > 4:
                    cc["keyframes"]["x"] = kfs
                elif kfs:
                    cc["transform"]["x"] = kfs[0]["v"]
        R.detail("format", f"Recadrage {W}×{H} avec suivi du sujet sur {len(clips)} plan(s)", "done")
    else:                             # vertical -> paysage : fond flouté + image entière
        with ed.lock:
            ed._push_undo()
            p = ed.project
            bg = Editor.add_track(ed, "video", "Fond flouté", len([t for t in p["tracks"] if t["kind"] != "audio"]))
            for c in clips:
                b = copy.deepcopy(c)
                b.update({"id": f"{c['id']}_bg", "trackId": bg["id"], "fit": "fill", "muted": True})
                b["effects"] = [{"id": "fx_bg_blur", "type": "blur", "params": {"radius": 40}, "enabled": True},
                                {"id": "fx_bg_dark", "type": "brightness", "params": {"value": -0.25}, "enabled": True}]
                p["clips"][b["id"]] = b
                p["clips"][c["id"]]["fit"] = "fit"
            ed._touch()
        R.detail("format", f"Image entière sur fond flouté ({W}×{H})", "done")

    # ------------------------------------------------------------------ 8. zooms dynamiques
    R.step("zoom")
    nz = 0
    if opts.get("zooms", True):
        with ed.lock:
            for i, c in enumerate(clips):
                cc = ed.project["clips"][c["id"]]
                z = P["zoom"]
                is_hl = speech_mode and any(abs(cc["in"] - s["start"]) < 0.4 for s in sents if s["id"] in highlights)
                if speech_mode:
                    if is_hl:      # mise en avant : zoom progressif rapide
                        cc["keyframes"]["scale"] = [{"t": 0, "v": 1.0, "ease": "easeout"}, {"t": min(0.5, cc["duration"] * 0.4), "v": z + 0.04, "ease": "linear"},
                                                    {"t": cc["duration"], "v": z + 0.07, "ease": "linear"}]
                        nz += 1
                    elif i % 2 == 1:   # « jump cut » punch-in : masque le raccord
                        cc["transform"]["scale"] = z
                        nz += 1
                else:              # vidéo sans parole : lents zooms alternés (Ken Burns)
                    a, b = (1.0, z) if i % 2 == 0 else (z, 1.0)
                    cc["keyframes"]["scale"] = [{"t": 0, "v": a, "ease": "linear"}, {"t": cc["duration"], "v": b, "ease": "linear"}]
                    nz += 1
            ed._touch()
        R.detail("zoom", f"{nz} zoom(s) : {'punch-in sur les coupes + mises en avant' if speech_mode else 'zooms lents alternés'}", "done")
    else:
        R.detail("zoom", "Désactivé", "skipped")
    stats["zooms"] = nz

    # ------------------------------------------------------------------ 9. transitions & étalonnage
    R.step("fx")
    with ed.lock:
        sm = res.get("summary") or {}
        fx_ids = [c["id"] for c in clips]
        look = P["look"]
        from ..core.effects import LOOKS
        for cid in fx_ids:
            cc = ed.project["clips"][cid]
            for eff, params in LOOKS[look]["effects"]:
                if eff in ("vignette", "grain") and speech_mode:
                    continue
                Editor.add_effect(ed, [cid], eff, dict(params))
            if (sm.get("avgBrightness") or 0.5) < 0.35:     # correction d'exposition automatique
                Editor.add_effect(ed, [cid], "brightness", {"value": 0.12})
        ntr = 0
        if not speech_mode:
            for i, c in enumerate(clips[1:], 1):
                cc = ed.project["clips"][c["id"]]
                cc["transitionIn"] = {"type": ["fade", "zoomin", "slideleft"][i % 3], "duration": 0.35}
                ntr += 1
        else:   # transitions douces uniquement aux changements de partie (longue pause dans la source)
            for i, c in enumerate(clips[1:], 1):
                prev = clips[i - 1]
                if c["in"] - (prev["in"] + prev["duration"]) > 1.6:
                    ed.project["clips"][c["id"]]["transitionIn"] = {"type": "fade", "duration": 0.2}
                    ntr += 1
        ed.project["clips"][clips[0]["id"]]["fadeIn"] = 0.25
        ed._touch()
    R.detail("fx", f"Look « {LOOKS[look]['name']} » · {ntr} transition(s)" + (" · exposition corrigée" if (sm.get('avgBrightness') or 0.5) < 0.35 else ""), "done")

    # ------------------------------------------------------------------ 10. motion design
    R.step("motion")
    if opts.get("motion", True):
        from ..motion import render as mrender
        ok, why = mrender.available()
        if not ok:
            R.detail("motion", why, "skipped")
        else:
            try:
                R.sub("motion", 0.05, "Accroche animée")
                hook_spec = {"width": W, "height": H, "fps": 30, "background": "transparent",
                             "scenes": [{"template": "hook", "duration": min(2.8, max(1.8, content_end * 0.4)),
                                         "props": {"kicker": "", "text": hook or title}}]}
                hk = mrender.render(hook_spec, _SubJob(R, "motion", 0.05, 0.5))
                R.sub("motion", 0.55, "Outro (logo + appel à l'action)")
                out_spec = {"width": W, "height": H, "fps": 30, "background": "style",
                            "scenes": [{"template": "outro", "duration": 2.8,
                                        "props": {"brand": title[:28], "claim": f"**{P['cta']}**", "url": "", "icon": "play"}}]}
                ot = mrender.render(out_spec, _SubJob(R, "motion", 0.55, 0.95))
                with ed.lock:
                    p = ed.project
                    top = Editor.add_track(ed, "video", "Motion design", 1)
                    for path, start, alpha in ((hk["path"], 0.0, True), (ot["path"], content_end, False)):
                        mm = media_mod.describe(path, generated={"kind": "motion", "alpha": alpha})
                        mm["name"] = "Motion — accroche" if alpha else "Motion — outro"
                        p["media"][mm["id"]] = mm
                        cl = make_clip(type="video", mediaId=mm["id"], trackId=top["id"], start=round(start, 4), duration=mm["duration"], name=mm["name"])
                        p["clips"][cl["id"]] = cl
                    ed._touch()
                stats["motion"] = True
                R.detail("motion", f"Accroche « {re.sub(r'[*]', '', hook or title)} » + outro « {P['cta']} »", "done")
            except Exception as e:  # noqa: BLE001
                R.detail("motion", f"Motion design ignoré : {str(e)[:150]}", "error")
    else:
        R.detail("motion", "Désactivé", "skipped")
    total_end = max(clip_end(c) for c in ed.project["clips"].values())

    # ------------------------------------------------------------------ 11. sous-titres
    R.step("subs")
    if opts.get("subtitles", True) and speech_mode:
        from .ops import auto_subtitles
        r = auto_subtitles(ed, [c["id"] for c in clips], P["subs"], tr.get("language") if tr else None)
        stats["captions"] = r["captions"]
        R.detail("subs", f"{r['captions']} sous-titre(s) style « {P['subs']} », synchronisés au mot", "done")
    else:
        R.detail("subs", "Pas de parole" if not speech_mode else "Désactivé", "skipped")

    # ------------------------------------------------------------------ 12. audio
    R.step("audio")
    if opts.get("audio_clean", True) and m.get("hasAudio"):
        with ed.lock:
            for c in clips:
                ed.project["clips"][c["id"]]["audioFx"] = ["denoise", "voice"] if speech_mode else ["denoise"]
                if not speech_mode:
                    ed.project["clips"][c["id"]]["volume"] = 0.35
            ed._touch()
        R.detail("audio", "Réduction de bruit" + (" + voix claire (filtrage, compression, présence)" if speech_mode else " · son d'ambiance atténué")
                 + " · normalisation -14 LUFS à l'export", "done")
    else:
        R.detail("audio", "Pas d'audio" if not m.get("hasAudio") else "Désactivé", "skipped")

    # ------------------------------------------------------------------ 13. musique
    R.step("music")
    music_opt = opts.get("music", "auto")
    if music_opt not in (None, "none", False):
        from ..generators import music as music_gen
        from .ops import add_music
        mood_used = opts.get("mood") if opts.get("mood") not in (None, "", "auto") else mood
        try:
            if music_opt == "auto":
                R.sub("music", 0.1, f"Composition d'une musique « {music_gen.MOODS.get(mood_used, {}).get('label', mood_used)} »")
                mu = music_gen.generate(mood_used, total_end + 0.5, seed=int(time.time()) % 1000)
                mm = media_mod.describe(mu["path"], generated={"kind": "music", "spec": {"mood": mood_used, "bpm": mu["bpm"]}})
                mm["name"] = f"Musique générée — {music_gen.MOODS[mood_used]['label']} {int(mu['bpm'])} BPM"
                with ed.lock:
                    ed.project["media"][mm["id"]] = mm
                music_id, bpm = mm["id"], mu["bpm"]
            else:
                music_id, bpm = music_opt, None
            with ed.lock:
                ed._push_undo()
                add_music(ed, music_id, 0.0, total_end, 0.55 if speech_mode else 0.9, 0.8, 2.5, speech_mode)
                ed._touch()
            stats["music"] = f"{mood_used} {int(bpm)} BPM" if bpm else "musique du projet"
            R.detail("music", f"{stats['music']} · {'atténuée sous la parole (ducking)' if speech_mode else 'mise en avant'}", "done")
        except Exception as e:  # noqa: BLE001
            R.detail("music", f"Musique ignorée : {str(e)[:150]}", "error")
    else:
        R.detail("music", "Désactivée", "skipped")

    # ------------------------------------------------------------------ 14. finitions
    R.step("finish")
    with ed.lock:
        last = ed.project["clips"][clips[-1]["id"]]
        if not stats.get("motion"):
            last["fadeOut"] = 0.4
            last["audioFadeOut"] = 0.4
        ed.project["name"] = f"{title} — {P['label']}"
        ed._touch()
    safe = "".join(ch for ch in ed.project["name"] if ch.isalnum() or ch in " -_")[:80].strip() or "montage"
    saved = Editor.save_project(ed, str(config.PROJECTS_DIR / f"{safe}.mvproj"))
    final = max(clip_end(c) for c in ed.project["clips"].values())
    stats.update({"finalDuration": round(final, 1), "project": saved["path"]})
    R.detail("finish", f"Durée finale {final:.1f} s · projet enregistré", "done")

    # ------------------------------------------------------------------ 15. aperçu
    R.step("preview", "Rendu de l'aperçu…")
    prev_path = None
    if opts.get("preview", True):
        snap = copy.deepcopy(ed.project)
        out = config.CACHE_DIR / f"apercu_{ed.project['id']}.mp4"
        pw = 540 if W >= H else 360
        prev_opts = {"container": "mp4", "vcodec": "h264", "width": pw, "height": 0, "fps": 30, "quality": "medium",
                     "preset": "ultrafast", "abitrate": 128, "normalize": True}
        renderer.export(snap, prev_opts, str(out), _SubJob(R, "preview"))
        prev_path = str(out)
        R.detail("preview", "Aperçu prêt", "done")
    stats["preview"] = prev_path
    stats["export"] = P["export"]
    R.summary = stats
    R.finish()
    bus.toast(f"Montage automatique terminé : {final:.1f} s pour {P['label']}", "success")
    bus.log("autopilot", f"Montage auto terminé — {stats}")
    return stats


class _SubJob:
    """Relaye la progression d'un sous-traitement vers une étape du pipeline."""

    def __init__(self, R: Run, sid: str, a: float = 0.0, b: float = 1.0) -> None:
        self.R, self.sid, self.a, self.b = R, sid, a, b

    @property
    def cancelled(self) -> bool:
        return self.R.job.cancelled

    def set_progress(self, p, msg=None):
        self.R.sub(self.sid, self.a + (self.b - self.a) * float(p), msg or "")

    def on_cancel(self, fn):
        self.R.job.on_cancel(fn)


@op(category="ia")
def autopilot(ed: Editor, path: str | None = None, media_id: str | None = None, platform: str = "youtube",
              duration: float | str | None = "auto", music: str = "auto", mood: str = "auto", subtitles: bool = True,
              motion: bool = True, zooms: bool = True, audio_clean: bool = True, cut_fillers: bool = True,
              language: str | None = None, preview: bool = True, wait: bool = False) -> dict:
    """Montage automatique complet d'une vidéo (A à Z) pour une plateforme : youtube | shorts | tiktok | reels | instagram | square.
    Analyse, transcription, sélection IA, coupes (silences/hésitations), recadrage, zooms, transitions, étalonnage,
    motion design, sous-titres, nettoyage audio, musique générée, finitions, aperçu. Crée un nouveau projet enregistré."""
    if platform not in PLATFORMS:
        raise ValueError(f"Plateforme : {', '.join(PLATFORMS)}")
    if not path and not media_id:
        raise ValueError("Indiquez le chemin de la vidéo (path) ou un média du projet (media_id).")
    if path and not os.path.isfile(path):
        raise FileNotFoundError(path)
    opts = {"duration": duration, "music": music, "mood": mood, "subtitles": subtitles, "motion": motion, "zooms": zooms,
            "audio_clean": audio_clean, "cut_fillers": cut_fillers, "language": language, "preview": preview}
    job = jobs.submit("autopilot", f"Montage automatique — {PLATFORMS[platform]['label']}",
                      lambda j: run(ed, path, media_id, platform, opts, j), heavy=True)
    if wait:
        job.done_event.wait(7200)
        if job.status != "done":
            raise RuntimeError(job.error or "Interrompu")
        return job.result
    return {"jobId": job.id}


@op(category="ia")
def autopilot_platforms(ed: Editor) -> dict:
    """Plateformes cibles du montage automatique et leurs réglages."""
    from ..generators.music import MOODS
    return {"platforms": PLATFORMS, "moods": {k: v["label"] for k, v in MOODS.items()}}
