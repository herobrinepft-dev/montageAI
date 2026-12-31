"""Transcription parole -> texte (faster-whisper) pour sous-titres automatiques."""
from __future__ import annotations

import json
import threading

from .. import config
from ..core.media import media_cache_dir

_models: dict = {}
_lock = threading.Lock()


_cuda_broken = False   # GPU NVIDIA présent mais bibliothèques CUDA (cuBLAS/cuDNN) absentes -> processeur


def _model(size: str):
    from faster_whisper import WhisperModel  # import paresseux (lourd)
    with _lock:
        key = (size, _cuda_broken)
        if key not in _models:
            dev = config.settings.get("whisper_device", "auto")
            device = "cpu"
            compute = "int8"
            if dev in ("auto", "cuda") and not _cuda_broken:
                try:
                    import ctranslate2  # type: ignore
                    if ctranslate2.get_cuda_device_count() > 0:
                        device, compute = "cuda", "float16"
                except Exception:
                    pass
            _models[key] = WhisperModel(size, device=device, compute_type=compute)
        return _models[key]


def get_transcript(m: dict) -> dict | None:
    f = media_cache_dir(m["key"]) / "transcript.json"
    if f.exists():
        try:
            return json.loads(f.read_text("utf-8"))
        except Exception:
            return None
    return None


FILLER_PROMPT = {"fr": "Euh, bon, ben, hum, alors euh... voilà, euh, du coup.", "en": "Um, uh, like, you know, hmm, so, uh..."}


def transcribe(m: dict, language: str | None = None, model: str | None = None, job=None, force: bool = False,
               keep_fillers: bool = False) -> dict:
    if not m.get("hasAudio"):
        raise ValueError("Ce média ne contient pas d'audio.")
    if not force:
        cached = get_transcript(m)
        if cached and (not language or cached.get("language") == language) and (not keep_fillers or cached.get("fillers")):
            return cached
    size = model or config.settings.get("whisper_model", "small")
    if job:
        job.set_progress(0.02, f"Chargement du modèle Whisper « {size} » (1er usage : téléchargement)")
    kw = {}
    if keep_fillers:   # invite qui pousse Whisper à transcrire les hésitations (« euh », « hum »…) au lieu de les ignorer
        kw["initial_prompt"] = FILLER_PROMPT.get(language or "fr", FILLER_PROMPT["fr"])
    global _cuda_broken
    for attempt in range(2):
        wm = _model(size)
        try:
            segments, info = wm.transcribe(m["path"], language=language or None, word_timestamps=True,
                                           vad_filter=True, beam_size=5, **kw)
            segments = list(_iter_progress(segments, info, m, job))
            break
        except RuntimeError as e:
            if attempt == 0 and any(k in str(e).lower() for k in ("cublas", "cudnn", "cuda", "cudart")):
                _cuda_broken = True       # repli définitif sur le processeur pour cette session
                if job:
                    job.set_progress(0.03, "GPU indisponible (bibliothèques CUDA absentes) : transcription sur le processeur")
                continue
            raise
    dur = max(0.1, float(info.duration or m.get("duration") or 1))
    out_segs = []
    for s in segments:
        words = [{"start": round(float(w.start), 3), "end": round(float(w.end), 3), "word": w.word} for w in (s.words or [])]
        out_segs.append({"start": round(float(s.start), 3), "end": round(float(s.end), 3), "text": s.text.strip(), "words": words})
    res = {"language": info.language, "duration": dur, "segments": out_segs, "fillers": bool(keep_fillers),
           "text": " ".join(s["text"] for s in out_segs)}
    (media_cache_dir(m["key"]) / "transcript.json").write_text(json.dumps(res, ensure_ascii=False), "utf-8")
    return res


def _iter_progress(segments, info, m, job):
    dur = max(0.1, float(info.duration or m.get("duration") or 1))
    for s in segments:
        if job:
            job.set_progress(0.05 + 0.95 * min(1.0, s.end / dur), f"Transcription… {s.end:.0f}/{dur:.0f} s")
            if job.cancelled:
                raise RuntimeError("Annulé")
        yield s


def build_captions(words: list[dict], max_chars: int = 32, max_dur: float = 3.2, max_words: int = 7) -> list[dict]:
    """Regroupe les mots en sous-titres lisibles."""
    caps, cur = [], []

    def flush():
        if cur:
            text = "".join(w["word"] for w in cur).strip()
            caps.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": text, "words": list(cur)})
            cur.clear()

    for w in words:
        joined = not w["word"].startswith(" ") and cur      # suite d'un mot (« c » + « 'est ») : jamais coupé
        if cur and not joined:
            text_len = len("".join(x["word"] for x in cur) + w["word"])
            gap = w["start"] - cur[-1]["end"]
            if (text_len > max_chars or w["end"] - cur[0]["start"] > max_dur or len(cur) >= max_words or gap > 0.8):
                flush()
        cur.append(w)
        if w["word"].strip()[-1:] in ".?!":
            flush()
    flush()
    # comble les micro-trous pour éviter le clignotement
    for a, b in zip(caps, caps[1:]):
        if 0 < b["start"] - a["end"] < 0.25:
            a["end"] = b["start"]
    return caps


def to_srt(captions: list[dict]) -> str:
    def ts(t):
        h, r = divmod(t, 3600)
        mi, s = divmod(r, 60)
        return f"{int(h):02d}:{int(mi):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"
    lines = []
    for i, c in enumerate(captions, 1):
        lines += [str(i), f"{ts(c['start'])} --> {ts(c['end'])}", c["text"], ""]
    return "\n".join(lines)
