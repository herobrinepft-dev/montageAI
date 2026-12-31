"""Analyse des médias : scènes, silences, énergie audio, rythme (BPM), qualité visuelle,
visages, et score « meilleurs moments ». Les résultats sont mis en cache par média."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np

from .. import config
from ..core import ffmpeg
from ..core.media import decode_audio_mono, media_cache_dir

STEP = 0.5   # résolution temporelle de l'analyse (secondes)


def _load(m: dict, name: str):
    f = media_cache_dir(m["key"]) / name
    if f.exists():
        try:
            return json.loads(f.read_text("utf-8"))
        except Exception:
            return None
    return None


def _save(m: dict, name: str, data) -> None:
    (media_cache_dir(m["key"]) / name).write_text(json.dumps(data), "utf-8")


def get_analysis(m: dict) -> dict | None:
    return _load(m, "analysis.json")


# ----------------------------------------------------------------------------- visuel
def _visual_metrics(m: dict, job=None, p0=0.0, p1=0.6) -> dict:
    w, h = 192, 108
    fps = 1.0 / STEP
    args = [config.FFMPEG, "-hide_banner", "-nostdin", "-v", "error"]
    if m.get("alpha"):
        args += ["-c:v", "libvpx-vp9"]
    args += ["-i", m["path"], "-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=ffmpeg.CREATE_NO_WINDOW)
    try:
        import cv2  # type: ignore
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    except Exception:
        cv2 = None
        cascade = None
    frame_size = w * h * 3
    bright, sharp, motion, color, faces, hist = [], [], [], [], [], []
    prev = None
    n_expected = max(1, int(m.get("duration", 1) / STEP))
    i = 0
    assert proc.stdout
    while True:
        buf = proc.stdout.read(frame_size)
        if len(buf) < frame_size:
            break
        img = np.frombuffer(buf, np.uint8).reshape(h, w, 3).astype(np.float32)
        gray = img @ np.array([0.299, 0.587, 0.114], np.float32)
        bright.append(float(gray.mean() / 255))
        # netteté : variance du laplacien
        lap = (-4 * gray[1:-1, 1:-1] + gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:])
        sharp.append(float(lap.var()))
        motion.append(float(np.abs(gray - prev).mean() / 255) if prev is not None else 0.0)
        prev = gray
        rg = img[..., 0] - img[..., 1]
        yb = 0.5 * (img[..., 0] + img[..., 1]) - img[..., 2]
        color.append(float((np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)) / 255))
        hh, _ = np.histogram(gray, bins=16, range=(0, 255))
        hist.append(hh / max(1, hh.sum()))
        nf = 0
        if cascade is not None and i % 2 == 0:
            g8 = gray.astype(np.uint8)
            big = cv2.resize(g8, (w * 2, h * 2))
            try:
                nf = len(cascade.detectMultiScale(big, 1.15, 4, minSize=(18, 18)))
            except Exception:
                nf = 0
        elif faces:
            nf = faces[-1]
        faces.append(int(nf))
        i += 1
        if job and i % 10 == 0:
            job.set_progress(p0 + (p1 - p0) * min(1.0, i / n_expected), "Analyse visuelle")
            if job.cancelled:
                proc.kill()
                raise RuntimeError("Annulé")
    proc.wait()
    # changements de plan : distance d'histogramme
    cuts = []
    if len(hist) > 2:
        d = np.array([0.0] + [float(np.abs(hist[k] - hist[k - 1]).sum()) for k in range(1, len(hist))])
        thr = max(0.35, float(np.median(d) + 3 * d.std()))
        for k in range(1, len(d)):
            if d[k] > thr and motion[k] > 0.04:
                cuts.append(round(k * STEP, 3))
    return {"brightness": bright, "sharpness": sharp, "motion": motion, "colorfulness": color,
            "faces": faces, "histCuts": cuts}


def detect_scenes(m: dict, threshold: float = 10.0) -> list[float]:
    """Détection de changements de plan précise (filtre scdet de FFmpeg)."""
    if m["kind"] != "video":
        return []
    args = [config.FFMPEG, "-hide_banner", "-nostdin"]
    if m.get("alpha"):
        args += ["-c:v", "libvpx-vp9"]
    args += ["-i", m["path"], "-an", "-vf", f"scale=320:-2,scdet=threshold={threshold}", "-f", "null", "-"]
    proc = subprocess.run(args, capture_output=True, creationflags=ffmpeg.CREATE_NO_WINDOW)
    txt = proc.stderr.decode("utf-8", "replace")
    times = [float(x) for x in re.findall(r"lavfi\.scd\.time:\s*([\d.]+)", txt)]
    out = []
    for t in times:
        if not out or t - out[-1] > 0.4:
            out.append(round(t, 3))
    return out


# ----------------------------------------------------------------------------- audio
def detect_silences(path: str, noise_db: float = -35.0, min_dur: float = 0.45) -> list[list[float]]:
    args = [config.FFMPEG, "-hide_banner", "-nostdin", "-i", path, "-vn",
            "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"]
    proc = subprocess.run(args, capture_output=True, creationflags=ffmpeg.CREATE_NO_WINDOW)
    txt = proc.stderr.decode("utf-8", "replace")
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", txt)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", txt)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else None
        out.append([max(0.0, round(s, 3)), round(e, 3) if e is not None else None])
    return out


def loudness_curve(path: str, duration: float) -> list[float]:
    sr = 16000
    pcm = decode_audio_mono(path, sr)
    hop = int(sr * STEP)
    n = max(1, pcm.size // hop)
    if pcm.size < hop:
        return [-90.0]
    frames = pcm[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    return [round(float(20 * np.log10(r)), 2) for r in rms]


def detect_beats(path: str, max_seconds: float = 900) -> dict:
    """Estimation du tempo et des temps forts (onset / flux spectral + autocorrélation)."""
    sr = 11025
    pcm = decode_audio_mono(path, sr, duration=max_seconds)
    if pcm.size < sr * 3:
        return {"bpm": 0, "beats": [], "downbeats": []}
    n_fft, hop = 1024, 256
    n = 1 + (pcm.size - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n)[:, None]
    win = np.hanning(n_fft).astype(np.float32)
    spec = np.abs(np.fft.rfft(pcm[idx] * win, axis=1))
    spec = np.log1p(spec * 10)
    flux = np.maximum(0, np.diff(spec, axis=0)).sum(axis=1)
    flux = np.concatenate([[0], flux])
    flux = flux - np.convolve(flux, np.ones(16) / 16, mode="same")
    flux = np.maximum(flux, 0)
    if flux.max() > 0:
        flux /= flux.max()
    fr = sr / hop   # images d'enveloppe par seconde
    # tempo par autocorrélation (60..180 BPM)
    ac = np.correlate(flux, flux, mode="full")[flux.size - 1:]
    lags = np.arange(ac.size)
    bpm_range = (lags > fr * 60 / 180) & (lags < fr * 60 / 60)
    if not bpm_range.any():
        return {"bpm": 0, "beats": [], "downbeats": []}
    weights = np.exp(-0.5 * (np.log2((60 * fr / np.maximum(lags, 1)) / 120)) ** 2)  # préférence ~120 BPM
    score = np.where(bpm_range, ac * weights, 0)
    lag = int(np.argmax(score))
    # interpolation parabolique du pic pour une précision sub-échantillon
    flag = float(lag)
    if 1 <= lag < ac.size - 1:
        a_, b_, c_ = ac[lag - 1], ac[lag], ac[lag + 1]
        den = a_ - 2 * b_ + c_
        if abs(den) > 1e-12:
            flag = lag + 0.5 * (a_ - c_) / den
    bpm = 60 * fr / flag
    # phase : meilleur décalage
    best_phase, best = 0, -1.0
    for ph in range(lag):
        s = flux[ph::lag].sum()
        if s > best:
            best, best_phase = s, ph
    beats = []
    pos = float(best_phase)
    period = flag
    while pos < flux.size:
        # recale localement sur le pic le plus proche
        lo, hi = int(max(0, pos - period * 0.1)), int(min(flux.size, pos + period * 0.1 + 1))
        if hi > lo:
            pk = lo + int(np.argmax(flux[lo:hi]))
            pos = 0.7 * pos + 0.3 * pk
        beats.append(round(pos / fr, 3))
        pos += period
    # temps forts (1 sur 4), phase choisie par énergie
    acc = [sum(flux[int(b * fr)] for b in beats[k::4] if int(b * fr) < flux.size) for k in range(4)]
    k0 = int(np.argmax(acc)) if beats else 0
    return {"bpm": round(float(bpm), 2), "beats": beats, "downbeats": beats[k0::4]}


# ----------------------------------------------------------------------------- analyse complète
def analyze(m: dict, job=None, force: bool = False) -> dict:
    cached = None if force else get_analysis(m)
    if cached:
        return cached
    dur = float(m.get("duration") or 0)
    res: dict = {"duration": dur, "step": STEP, "kind": m["kind"]}
    if m["kind"] == "video":
        if job:
            job.set_progress(0.02, "Analyse visuelle")
        res["visual"] = _visual_metrics(m, job, 0.02, 0.55)
        if job:
            job.set_progress(0.56, "Détection des plans")
        res["scenes"] = detect_scenes(m) or res["visual"].get("histCuts", [])
    if m.get("hasAudio"):
        if job:
            job.set_progress(0.7, "Analyse audio")
        res["loudness"] = loudness_curve(m["path"], dur)
        res["silences"] = detect_silences(m["path"])
        if m["kind"] == "audio" or dur > 0:
            if job:
                job.set_progress(0.85, "Détection du rythme")
            if m["kind"] == "audio":
                res["rhythm"] = detect_beats(m["path"])
    res["score"] = score_curve(res)
    res["summary"] = summarize_analysis(res)
    _save(m, "analysis.json", res)
    if job:
        job.set_progress(1.0, "Analyse terminée")
    return res


def _z(arr) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float64)
    if a.size == 0:
        return a
    s = a.std()
    return (a - a.mean()) / s if s > 1e-9 else np.zeros_like(a)


def score_curve(res: dict) -> list[float]:
    """Score d'intérêt par pas de 0,5 s (plus haut = plus intéressant)."""
    n = int(max(1, round(res.get("duration", 0) / STEP)))
    total = np.zeros(n)
    v = res.get("visual")
    if v and v.get("motion"):
        def fit(a):
            a = np.asarray(a, dtype=np.float64)
            if a.size >= n:
                return a[:n]
            return np.pad(a, (0, n - a.size), mode="edge") if a.size else np.zeros(n)
        motion = fit(v["motion"])
        sharp = fit(np.log1p(v["sharpness"]))
        colr = fit(v["colorfulness"])
        faces = fit(np.minimum(v["faces"], 3))
        bright = fit(v["brightness"])
        total += 0.30 * _z(np.minimum(motion, np.percentile(motion, 95) if motion.size else 1))
        total += 0.25 * _z(sharp) + 0.15 * _z(colr) + 0.25 * faces
        total -= 1.5 * (bright < 0.08) + 1.0 * (bright > 0.96)
    if res.get("loudness"):
        ld = np.asarray(res["loudness"], dtype=np.float64)
        ld = ld[:n] if ld.size >= n else np.pad(ld, (0, n - ld.size), mode="edge")
        total += 0.2 * _z(np.clip(ld, -60, 0))
    # lissage
    if n > 3:
        total = np.convolve(total, np.ones(3) / 3, mode="same")
    return [round(float(x), 4) for x in total]


def summarize_analysis(res: dict) -> dict:
    s: dict = {"duration": round(res.get("duration", 0), 2)}
    if res.get("scenes") is not None:
        s["sceneCount"] = len(res["scenes"]) + 1
    v = res.get("visual")
    if v:
        s["avgBrightness"] = round(float(np.mean(v["brightness"])), 3) if v["brightness"] else None
        s["avgMotion"] = round(float(np.mean(v["motion"])), 4) if v["motion"] else None
        s["faceRatio"] = round(float(np.mean(np.asarray(v["faces"]) > 0)), 3) if v["faces"] else 0
    if res.get("silences") is not None:
        sil = sum(((e if e is not None else res["duration"]) - st) for st, e in res["silences"])
        s["silenceRatio"] = round(sil / max(0.01, res.get("duration", 1)), 3)
    if res.get("loudness"):
        s["avgLoudnessDb"] = round(float(np.mean(res["loudness"])), 1)
    if res.get("rhythm"):
        s["bpm"] = res["rhythm"]["bpm"]
    return s


def best_moments(res: dict, count: int = 5, length: float = 3.0, min_gap: float = 0.5,
                 avoid_cuts: bool = True) -> list[dict]:
    """Segments les plus intéressants (non chevauchants), triés par score décroissant."""
    score = np.asarray(res.get("score") or [], dtype=np.float64)
    dur = float(res.get("duration", 0))
    if score.size == 0 or dur <= 0:
        return []
    length = min(length, dur)
    win = max(1, int(round(length / STEP)))
    if score.size < win:
        return [{"start": 0.0, "end": round(dur, 3), "score": float(score.mean())}]
    cs = np.concatenate([[0], np.cumsum(score)])
    avg = (cs[win:] - cs[:-win]) / win
    cuts = np.asarray(res.get("scenes") or [])
    if avoid_cuts and cuts.size:
        starts = np.arange(avg.size) * STEP
        for i, st in enumerate(starts):
            inside = cuts[(cuts > st + 0.25) & (cuts < st + length - 0.25)]
            if inside.size:
                avg[i] -= 0.75
    taken: list[tuple[float, float]] = []
    out = []
    order = np.argsort(-avg)
    for i in order:
        st = i * STEP
        en = st + length
        if en > dur + 1e-6:
            continue
        if any(st < b + min_gap and en > a - min_gap for a, b in taken):
            continue
        taken.append((st, en))
        out.append({"start": round(st, 3), "end": round(min(en, dur), 3), "score": round(float(avg[i]), 3)})
        if len(out) >= count:
            break
    return out


def contact_sheet(m: dict, count: int = 12, out: str | None = None, cols: int = 4) -> str:
    """Planche contact (grille d'images horodatées) pour que l'IA « voie » un média."""
    from PIL import Image, ImageDraw, ImageFont
    dur = float(m.get("duration") or 0)
    d = media_cache_dir(m["key"])
    out = out or str(d / f"sheet_{count}.jpg")
    if m["kind"] == "image":
        im = Image.open(m["path"]).convert("RGB")
        im.thumbnail((1024, 1024))
        im.save(out, quality=85)
        return out
    times = [dur * (i + 0.5) / count for i in range(count)]
    tw, th = 320, 180
    rows = (count + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * th), (12, 12, 16))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(config.font_path("Segoe UI", True), 18)
    except Exception:
        font = ImageFont.load_default()
    for i, t in enumerate(times):
        f = d / f"_cs_{i}.jpg"
        try:
            args = ["-y"]
            if m.get("alpha"):
                args += ["-c:v", "libvpx-vp9"]
            args += ["-ss", f"{t:.3f}", "-i", m["path"], "-frames:v", "1", "-update", "1", "-vf",
                     f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2",
                     "-q:v", "4", str(f)]
            ffmpeg.run(args, timeout=60)
            im = Image.open(f).convert("RGB")
            sheet.paste(im, ((i % cols) * tw, (i // cols) * th))
            f.unlink(missing_ok=True)
        except Exception:
            pass
        x, y = (i % cols) * tw + 6, (i // cols) * th + 4
        label = f"{int(t // 60):02d}:{t % 60:05.2f}"
        draw.rectangle([x - 2, y, x + 92, y + 24], fill=(0, 0, 0))
        draw.text((x + 2, y + 1), label, fill=(255, 220, 60), font=font)
    sheet.save(out, quality=85)
    return out
