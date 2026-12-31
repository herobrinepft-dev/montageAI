"""Opérations IA exposées à l'interface et à Claude (via MCP)."""
from __future__ import annotations

import copy
import re
import random
from pathlib import Path

from ..core.editor import Editor, op
from ..core.events import bus
from ..core.jobs import jobs
from ..core.project import clip_end, clips_on_track, make_clip, new_id
from . import analysis, transcribe


def _upd_media_flag(ed: Editor, mid: str, **flags) -> None:
    def apply(p):
        if mid in p["media"]:
            p["media"][mid].update(flags)
    ed.mutate_bg(apply)


def _media_list(ed: Editor, media_ids) -> list[dict]:
    if not media_ids:
        return [m for m in ed.project["media"].values() if m["kind"] in ("video", "image")]
    if isinstance(media_ids, str):
        media_ids = [media_ids]
    return [ed._media(x) for x in media_ids]


# =========================================================================== analyse
@op(category="ia")
def analyze_media(ed: Editor, media_ids: list[str] | str | None = None, force: bool = False, wait: bool = False) -> dict:
    """Analyse des médias (plans, mouvement, netteté, visages, silences, volume, rythme musical).

    Résultats en cache ; consultez-les avec get_analysis. wait=true attend la fin.
    """
    medias = [m for m in _media_list(ed, media_ids) if m["kind"] != "image"] if media_ids else \
        [m for m in ed.project["media"].values() if m["kind"] != "image"]
    ids = []
    for m in medias:
        snap = dict(m)

        def work(job, snap=snap):
            res = analysis.analyze(snap, job, force)
            _upd_media_flag(ed, snap["id"], analysis=True)
            bus.log("ia", f"Analyse terminée : {snap['name']} — {res.get('summary')}")
            return res.get("summary")
        ids.append(jobs.submit("analyse", f"Analyse de {m['name']}", work).id)
    if wait:
        for j in ids:
            jobs.get(j).done_event.wait(1800)
    return {"jobIds": ids}


def _ensure_analysis(m: dict) -> dict:
    return analysis.get_analysis(m) or analysis.analyze(m)


@op(category="ia")
def get_analysis(ed: Editor, media_id: str, detail: bool = False) -> dict:
    """Résultats d'analyse d'un média : résumé, temps des changements de plan, silences, BPM.
    detail=true ajoute les courbes (score, mouvement, volume) échantillonnées toutes les 0,5 s."""
    m = ed._media(media_id)
    res = _ensure_analysis(m)
    out = {"media": m["name"], "summary": res.get("summary"), "scenes": res.get("scenes"),
           "silences": res.get("silences"), "rhythm": {k: v for k, v in (res.get("rhythm") or {}).items()
                                                        if k != "beats" or detail}}
    if detail:
        out["score"] = res.get("score")
        if res.get("visual"):
            out["motion"] = [round(x, 4) for x in res["visual"]["motion"]]
            out["faces"] = res["visual"]["faces"]
        out["loudness"] = res.get("loudness")
    return out


@op(category="ia")
def find_best_moments(ed: Editor, media_id: str, count: int = 5, length: float = 3.0) -> list[dict]:
    """Trouve les meilleurs passages d'une vidéo (mouvement, netteté, visages, énergie audio)."""
    m = ed._media(media_id)
    res = _ensure_analysis(m)
    return analysis.best_moments(res, int(count), float(length))


@op(category="ia")
def contact_sheet(ed: Editor, media_id: str, count: int = 12) -> dict:
    """Génère une planche contact horodatée d'un média (image JPG) pour l'inspection visuelle."""
    m = ed._media(media_id)
    return {"path": analysis.contact_sheet(m, int(count)), "duration": m.get("duration")}


@op(category="ia")
def detect_beats(ed: Editor, media_id: str) -> dict:
    """Détecte le tempo (BPM) et les temps d'une musique."""
    m = ed._media(media_id)
    res = analysis.detect_beats(m["path"])
    return {"bpm": res["bpm"], "beatCount": len(res["beats"]), "beats": res["beats"][:400],
            "downbeats": res["downbeats"][:120]}


# =========================================================================== découpe auto
@op(mutating=True, category="ia")
def split_at_scenes(ed: Editor, clip_id: str, threshold: float = 10.0) -> dict:
    """Coupe automatiquement un clip vidéo à chaque changement de plan détecté."""
    c = ed._clip(clip_id)
    m = ed._media(c["mediaId"])
    res = _ensure_analysis(m)
    scenes = res.get("scenes") or []
    speed = float(c.get("speed") or 1)
    pieces = [c["id"]]
    cur = c["id"]
    for s in scenes:
        t = c["start"] + (s - c["in"]) / speed
        cc = ed.project["clips"][cur]
        if cc["start"] + 0.1 < t < clip_end(cc) - 0.1:
            r = Editor.split_clip(ed, cur, t)
            cur = r["right"]
            pieces.append(cur)
    return {"clips": pieces}


@op(mutating=True, category="ia")
def remove_silences(ed: Editor, clip_id: str, noise_db: float = -35.0, min_silence: float = 0.5,
                    padding: float = 0.12) -> dict:
    """Supprime les silences d'un clip (jump cuts automatiques) et resserre la suite de la piste."""
    c = ed._clip(clip_id)
    m = ed._media(c["mediaId"])
    if not m.get("hasAudio"):
        raise ValueError("Ce clip n'a pas d'audio.")
    speed = float(c.get("speed") or 1)
    src0, src1 = c["in"], c["in"] + c["duration"] * speed
    sil = analysis.detect_silences(m["path"], noise_db, min_silence)
    keep, pos = [], src0
    for s, e in sil:
        e = src1 if e is None else e
        s2, e2 = s + padding, e - padding
        if e2 <= src0 or s2 >= src1 or e2 - s2 < 0.1:
            continue
        if s2 > pos:
            keep.append((pos, min(s2, src1)))
        pos = max(pos, e2)
    if pos < src1:
        keep.append((pos, src1))
    keep = [(a, b) for a, b in keep if b - a > 0.08]
    if not keep:
        raise ValueError("Le clip semble entièrement silencieux.")
    removed = (src1 - src0 - sum(b - a for a, b in keep)) / speed
    track_id, t0, old_end = c["trackId"], c["start"], clip_end(c)
    template = copy.deepcopy(c)
    del ed.project["clips"][c["id"]]
    ids, t = [], t0
    for a, b in keep:
        n = copy.deepcopy(template)
        n["id"] = new_id("clp")
        n["in"] = a
        n["duration"] = (b - a) / speed
        n["start"] = ed._snap_t(t)
        n["transitionIn"] = None
        n["keyframes"] = {}
        ed.project["clips"][n["id"]] = n
        ids.append(n["id"])
        t += n["duration"]
    for o in ed.project["clips"].values():
        if o["trackId"] == track_id and o["start"] >= old_end - 1e-6 and o["id"] not in ids:
            o["start"] = ed._snap_t(o["start"] - removed)
    return {"clips": ids, "removedSeconds": round(removed, 2), "segments": len(ids)}


# =========================================================================== transcription & sous-titres
@op(category="ia")
def transcribe_media(ed: Editor, media_id: str, language: str | None = None, model: str | None = None,
                     wait: bool = True) -> dict:
    """Transcrit la parole d'un média avec Whisper (horodatage au mot). language : 'fr', 'en'… ou auto."""
    m = ed._media(media_id)
    snap = dict(m)

    def work(job):
        res = transcribe.transcribe(snap, language, model, job)
        _upd_media_flag(ed, snap["id"], transcript=True)
        bus.log("ia", f"Transcription terminée : {snap['name']} ({res['language']}, {len(res['segments'])} segments)")
        return {"language": res["language"], "segments": len(res["segments"])}

    job = jobs.submit("transcription", f"Transcription de {m['name']}", work)
    if wait:
        job.done_event.wait(3600)
        if job.status != "done":
            raise RuntimeError(job.error or "Transcription interrompue")
        t = transcribe.get_transcript(snap) or {}
        return {"language": t.get("language"), "text": t.get("text", "")[:6000],
                "segments": [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in t.get("segments", [])][:400]}
    return {"jobId": job.id}


@op(category="ia")
def get_transcript(ed: Editor, media_id: str) -> dict:
    """Transcription existante d'un média (segments horodatés)."""
    m = ed._media(media_id)
    t = transcribe.get_transcript(m)
    if not t:
        raise ValueError("Pas encore de transcription : appelez transcribe_media.")
    return {"language": t["language"], "segments": [{"start": s["start"], "end": s["end"], "text": s["text"]}
                                                     for s in t["segments"]]}


SUB_STYLES = {
    "classic": {"font": "Segoe UI", "size": 54, "bold": True, "color": "#ffffff", "stroke": 3, "strokeColor": "#000000",
                "shadow": True, "y": 0.87, "anim": "none"},
    "social": {"font": "Impact", "size": 84, "bold": True, "color": "#ffffff", "stroke": 7, "strokeColor": "#000000",
               "shadow": True, "y": 0.7, "anim": "pop", "animDuration": 0.18, "uppercase": True},
    "boxed": {"font": "Segoe UI", "size": 50, "bold": False, "color": "#ffffff", "bg": "#000000", "bgOpacity": 0.65,
              "y": 0.88, "anim": "none"},
    "yellow": {"font": "Arial", "size": 58, "bold": True, "color": "#ffe14d", "stroke": 4, "strokeColor": "#000000",
               "y": 0.86, "anim": "fade", "animDuration": 0.12},
}


@op(mutating=False, category="ia")
def auto_subtitles(ed: Editor, clip_ids: list[str] | str | None = None, style: str = "classic",
                   language: str | None = None, max_chars: int = 32, words_per_caption: int = 7) -> dict:
    """Génère automatiquement les sous-titres des clips (ou de tous les clips avec de la parole).

    style : classic | social (gros mots-clés façon TikTok) | boxed | yellow. Crée une piste « Sous-titres ».
    """
    if isinstance(clip_ids, str):
        clip_ids = [clip_ids]
    clips = [ed._clip(c) for c in clip_ids] if clip_ids else \
        [c for c in ed.project["clips"].values() if c["type"] in ("video", "audio") and not c.get("muted")
         and ed.project["media"].get(c["mediaId"] or "", {}).get("hasAudio")]
    if not clips:
        raise ValueError("Aucun clip avec de l'audio.")
    st = dict(SUB_STYLES.get(style, SUB_STYLES["classic"]))
    upper = st.pop("uppercase", False)
    if style == "social":
        max_chars, words_per_caption = min(max_chars, 16), min(words_per_caption, 3)
    # transcriptions (une par média)
    medias = {c["mediaId"] for c in clips}
    for mid in medias:
        m = ed.project["media"][mid]
        if not transcribe.get_transcript(m):
            transcribe_media(ed, mid, language, None, True)
    with ed.lock:
        ed._push_undo()
        track = next((t for t in ed.project["tracks"] if t["kind"] == "text" and t["name"] == "Sous-titres"), None)
        if not track:
            track = Editor.add_track(ed, "text", "Sous-titres", 0)
        count = 0
        for c in clips:
            m = ed.project["media"][c["mediaId"]]
            tr = transcribe.get_transcript(m) or {"segments": []}
            speed = float(c.get("speed") or 1)
            s0, s1 = c["in"], c["in"] + c["duration"] * speed
            from .autopilot import FILLERS
            # mot gardé si son milieu est dans la portion utilisée du clip (évite les bouts de mots coupés)
            words = [w for s in tr["segments"] for w in s["words"] if s0 <= (w["start"] + w["end"]) / 2 <= s1
                     and re.sub(r"[^\w']", "", w["word"].lower()) not in FILLERS]
            for cap in transcribe.build_captions(words, max_chars, 3.2, words_per_caption):
                a = c["start"] + (max(cap["start"], s0) - s0) / speed
                b = c["start"] + (min(cap["end"], s1) - s0) / speed
                if b - a < 0.08:
                    continue
                text = cap["text"].upper() if upper else cap["text"]
                n = make_clip(type="text", trackId=track["id"], start=round(a, 3), duration=round(b - a, 3),
                              text={**st, "content": text}, name=text[:40], label="subtitle")
                ed.project["clips"][n["id"]] = n
                count += 1
        ed._touch()
    bus.log("ia", f"{count} sous-titres ajoutés (style {style})")
    return {"captions": count, "trackId": track["id"]}


@op(category="ia")
def export_srt(ed: Editor, path: str) -> dict:
    """Exporte les sous-titres de la piste « Sous-titres » au format .srt."""
    track = next((t for t in ed.project["tracks"] if t["name"] == "Sous-titres"), None)
    if not track:
        raise ValueError("Aucune piste de sous-titres.")
    caps = [{"start": c["start"], "end": clip_end(c), "text": c["text"]["content"]}
            for c in clips_on_track(ed.project, track["id"])]
    Path(path).write_text(transcribe.to_srt(caps), "utf-8")
    return {"path": path, "count": len(caps)}


# =========================================================================== musique
@op(mutating=True, category="ia")
def add_music(ed: Editor, media_id: str, start: float = 0.0, duration: float | None = None, volume: float = 0.6,
              fade_in: float = 1.0, fade_out: float = 2.5, duck_under_speech: bool = True) -> dict:
    """Ajoute une musique de fond, ajustée à la durée du montage, avec fondus et atténuation sous la parole."""
    m = ed._media(media_id)
    total = max((clip_end(c) for c in ed.project["clips"].values() if c["type"] != "audio"), default=0) or m["duration"]
    dur = float(duration or max(1.0, total - start))
    track = next((t for t in ed.project["tracks"] if t["kind"] == "audio" and t["name"] == "Musique"), None)
    if not track or any(not (c["start"] >= start + dur or clip_end(c) <= start) for c in clips_on_track(ed.project, track["id"])):
        track = Editor.add_track(ed, "audio", "Musique")
    ids, t, src_off = [], float(start), 0.0
    while t < start + dur - 0.05:            # boucle la musique si elle est trop courte
        seg = min(m["duration"] - src_off, start + dur - t)
        c = make_clip(type="audio", mediaId=m["id"], trackId=track["id"], start=round(t, 3), duration=seg,
                      name=m["name"], volume=float(volume))
        c["in"] = src_off
        ed.project["clips"][c["id"]] = c
        ids.append(c["id"])
        t += seg
        src_off = 0.0
    ed.project["clips"][ids[0]]["audioFadeIn"] = float(fade_in)
    ed.project["clips"][ids[-1]]["audioFadeOut"] = float(fade_out)
    ducked = 0
    if duck_under_speech:
        ducked = _duck(ed, ids, float(volume))
    return {"clipIds": ids, "trackId": track["id"], "duckedRegions": ducked}


def _duck(ed: Editor, music_ids: list[str], volume: float, ratio: float = 0.35) -> int:
    """Atténue la musique pendant les passages parlés (keyframes de volume)."""
    speech: list[tuple[float, float]] = []
    for c in ed.project["clips"].values():
        if c["id"] in music_ids or c.get("muted") or c["type"] not in ("video", "audio"):
            continue
        m = ed.project["media"].get(c["mediaId"] or "")
        if not m or not m.get("hasAudio"):
            continue
        res = analysis.get_analysis(m)
        sil = res.get("silences") if res else analysis.detect_silences(m["path"])
        speed = float(c.get("speed") or 1)
        s0, s1 = c["in"], c["in"] + c["duration"] * speed
        pos = s0
        for s, e in (sil or []) + [[s1, s1]]:
            e = s1 if e is None else e
            if s > pos:
                a, b = max(pos, s0), min(s, s1)
                if b - a > 0.3:
                    speech.append((c["start"] + (a - s0) / speed, c["start"] + (b - s0) / speed))
            pos = max(pos, e)
    speech.sort()
    merged: list[list[float]] = []
    for a, b in speech:
        if merged and a - merged[-1][1] < 1.0:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for mid in music_ids:
        c = ed.project["clips"][mid]
        kfs = []
        for a, b in merged:
            la, lb = a - c["start"], b - c["start"]
            if lb < 0 or la > c["duration"]:
                continue
            kfs += [{"t": max(0, la - 0.4), "v": volume, "ease": "ease"}, {"t": max(0, la), "v": volume * ratio, "ease": "linear"},
                    {"t": min(c["duration"], lb), "v": volume * ratio, "ease": "ease"},
                    {"t": min(c["duration"], lb + 0.5), "v": volume, "ease": "linear"}]
        if kfs:
            kfs.sort(key=lambda k: k["t"])
            c["keyframes"]["volume"] = kfs
    return len(merged)


@op(mutating=True, category="ia")
def cut_to_beats(ed: Editor, music_media_id: str, track_id: str | None = None, beats_per_cut: int = 2) -> dict:
    """Recale les coupes de la piste vidéo principale sur les temps de la musique."""
    m = ed._media(music_media_id)
    beats = analysis.detect_beats(m["path"])["beats"]
    if len(beats) < 4:
        raise ValueError("Rythme non détecté.")
    track = ed._track(track_id) if track_id else next(t for t in reversed(ed.project["tracks"]) if t["kind"] == "video")
    clips = clips_on_track(ed.project, track["id"])
    t, bi = 0.0, 0
    for c in clips:
        target_bi = bi + int(beats_per_cut)
        if target_bi >= len(beats):
            break
        new_dur = beats[target_bi] - (beats[bi] if bi else 0.0) if bi else beats[target_bi]
        m2 = ed.project["media"].get(c["mediaId"] or "")
        max_d = (m2["duration"] - c["in"]) / float(c.get("speed") or 1) if m2 and c["type"] != "image" else 1e9
        while new_dur > max_d and target_bi > bi + 1:
            target_bi -= 1
            new_dur = beats[target_bi] - (beats[bi] if bi else 0.0)
        c["start"] = round(t, 4)
        c["duration"] = max(0.2, min(new_dur, max_d))
        c["transitionIn"] = None
        t = clip_end(c)
        bi = target_bi
    return {"clips": len(clips), "bpm": analysis.detect_beats(m["path"])["bpm"]}


# =========================================================================== montage automatique
STYLES = {
    "dynamic": {"seg": (1.2, 2.4), "beats": 2, "transition": None, "trans_every": 4, "trans_type": "zoomin",
                "look": "vivid", "keep_audio": 0.0},
    "cinematic": {"seg": (3.0, 5.5), "beats": 4, "transition": "fade", "trans_every": 1, "trans_type": "fade",
                  "look": "cinematic", "keep_audio": 0.0, "fade_ends": 1.2},
    "vlog": {"seg": (3.0, 7.0), "beats": 4, "transition": None, "trans_every": 0, "trans_type": "fade",
             "look": None, "keep_audio": 1.0},
    "social": {"seg": (0.8, 1.8), "beats": 1, "transition": None, "trans_every": 5, "trans_type": "slideleft",
               "look": "vivid", "keep_audio": 0.3, "vertical": True},
    "documentary": {"seg": (4.0, 8.0), "beats": 8, "transition": "fade", "trans_every": 2, "trans_type": "fade",
                    "look": None, "keep_audio": 0.6},
}


@op(category="ia")
def auto_edit(ed: Editor, media_ids: list[str] | None = None, target_duration: float = 30.0, style: str = "dynamic",
              music_media_id: str | None = None, title: str | None = None, subtitles: bool = False,
              look: str | None = "auto", aspect: str | None = None, clear: bool = True,
              order: str = "chronological", wait: bool = True) -> dict:
    """Montage automatique complet à partir des rushes importés.

    - style : dynamic | cinematic | vlog | social | documentary
    - target_duration : durée visée (s) ; music_media_id : musique (coupes calées sur le rythme)
    - title : titre d'ouverture ; subtitles : sous-titres auto ; look : auto | none | cinematic | warm | …
    - aspect : 16:9 | 9:16 | 1:1 ; order : chronological | score ; clear : vide la timeline avant
    Analyse les vidéos, sélectionne les meilleurs passages, assemble, ajoute transitions, étalonnage,
    titre, musique (avec atténuation sous la parole) et sous-titres. Annulable en un seul Ctrl+Z.
    """
    if style not in STYLES:
        raise ValueError(f"Style inconnu. Choix : {', '.join(STYLES)}")
    cfg = STYLES[style]
    medias = _media_list(ed, media_ids)
    if not medias:
        raise ValueError("Aucune vidéo ni image importée.")

    def work(job):
        rnd = random.Random(42)
        analyses = {}
        vids = [m for m in medias if m["kind"] == "video"]
        for i, m in enumerate(vids):
            job.set_progress(0.05 + 0.55 * i / max(1, len(vids)), f"Analyse de {m['name']}")
            analyses[m["id"]] = analysis.analyze(m)
            _upd_media_flag(ed, m["id"], analysis=True)
        beats: list[float] = []
        if music_media_id:
            job.set_progress(0.62, "Analyse du rythme")
            beats = analysis.detect_beats(ed._media(music_media_id)["path"])["beats"]
        job.set_progress(0.7, "Sélection des meilleurs passages")
        lo, hi = cfg["seg"]
        avg = (lo + hi) / 2
        n_needed = max(1, int(round(target_duration / avg)))
        # candidats par média
        pools: dict[str, list[dict]] = {}
        for m in medias:
            if m["kind"] == "image":
                pools[m["id"]] = [{"start": 0.0, "end": hi, "score": 0.0, "image": True}]
            else:
                per = max(1, int(n_needed * max(0.15, m["duration"] / max(1, sum(x["duration"] for x in vids)))) + 1)
                length = min(m["duration"], rnd.uniform(lo, hi))
                pools[m["id"]] = analysis.best_moments(analyses[m["id"]], per, length)
        # tirage en tourniquet pour la diversité
        picks: list[tuple[dict, dict]] = []
        order_ids = [m["id"] for m in medias]
        while len(picks) < n_needed and any(pools.values()):
            for mid in order_ids:
                if pools.get(mid):
                    picks.append((ed.project["media"][mid], pools[mid].pop(0)))
                    if len(picks) >= n_needed:
                        break
        if order == "chronological":
            rank = {mid: i for i, mid in enumerate(order_ids)}
            picks.sort(key=lambda p: (rank[p[0]["id"]], p[1]["start"]))
        # durées calées sur le rythme
        durations = []
        if beats:
            bi = 0
            for _m, seg in picks:
                step = cfg["beats"]
                if bi + step >= len(beats):
                    break
                durations.append(beats[bi + step] - (beats[bi] if bi else 0.0) if bi else beats[bi + step])
                bi += step
            picks = picks[:len(durations)]
        else:
            durations = [min(seg["end"] - seg["start"], hi) if not seg.get("image") else avg for _m, seg in picks]

        job.set_progress(0.85, "Assemblage de la timeline")
        with ed.lock:
            ed._push_undo()
            p = ed.project
            if clear:
                p["clips"] = {}
            if aspect or cfg.get("vertical"):
                a = aspect or "9:16"
                dims = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}.get(a)
                if dims:
                    p["settings"]["width"], p["settings"]["height"] = dims
            vtrack = next(t for t in reversed(p["tracks"]) if t["kind"] == "video")
            t = 0.0
            placed = []
            chosen_look = (cfg["look"] if look == "auto" else (None if look in (None, "none") else look))
            for i, ((m, seg), d) in enumerate(zip(picks, durations)):
                ctype = "image" if m["kind"] == "image" else "video"
                src_len = m["duration"] if ctype == "video" else d
                start_src = seg["start"]
                if ctype == "video" and start_src + d > src_len:
                    start_src = max(0.0, src_len - d)
                    d = min(d, src_len)
                c = make_clip(type=ctype, mediaId=m["id"], trackId=vtrack["id"], start=round(t, 4), duration=d,
                              name=m["name"], fit="fill" if (aspect or cfg.get("vertical")) else "fit")
                c["in"] = start_src
                c["volume"] = cfg["keep_audio"]
                c["muted"] = cfg["keep_audio"] <= 0.0
                if ctype == "image":
                    z = (1.0, 1.18) if i % 2 == 0 else (1.18, 1.0)
                    c["keyframes"]["scale"] = [{"t": 0, "v": z[0], "ease": "linear"}, {"t": d, "v": z[1], "ease": "linear"}]
                p["clips"][c["id"]] = c
                placed.append(c["id"])
                t += d
            # transitions
            every = cfg["trans_every"]
            if every:
                for i, cid in enumerate(placed[1:], 1):
                    if i % every == 0:
                        Editor.set_transition(ed, cid, cfg["trans_type"], 0.5 if style != "cinematic" else 0.9, True)
            if chosen_look:
                Editor.apply_look(ed, placed, chosen_look)
            if cfg.get("fade_ends") and placed:
                p["clips"][placed[0]]["fadeIn"] = cfg["fade_ends"]
                p["clips"][placed[-1]]["fadeOut"] = cfg["fade_ends"]
            if title:
                Editor.add_text(ed, title, 0.2, min(3.5, max(1.5, t * 0.25)), None,
                                "title" if style != "social" else "caption")
            if music_media_id:
                add_music(ed, music_media_id, 0.0, t, 0.75 if cfg["keep_audio"] < 0.5 else 0.35,
                          0.5, 2.5, cfg["keep_audio"] >= 0.5)
            ed._touch()
        if subtitles:
            job.set_progress(0.9, "Sous-titres")
            try:
                auto_subtitles(ed, [cid for cid in placed if ed.project["clips"].get(cid) and
                                    ed.project["media"][ed.project["clips"][cid]["mediaId"]].get("hasAudio")],
                               "social" if style == "social" else "classic")
            except Exception as e:  # noqa: BLE001
                bus.log("ia", f"Sous-titres ignorés : {e}", "warning")
        summary = {"clips": len(placed), "duration": round(t, 2), "style": style, "look": chosen_look,
                   "music": bool(music_media_id)}
        bus.log("ia", f"Montage automatique terminé : {summary}")
        bus.toast(f"Montage automatique terminé ({len(placed)} plans, {t:.1f} s)", "success")
        return summary

    job = jobs.submit("montage", f"Montage automatique ({style})", work)
    if wait:
        job.done_event.wait(3600)
        if job.status != "done":
            raise RuntimeError(job.error or "Montage interrompu")
        return job.result
    return {"jobId": job.id}
