"""Import et préparation des médias : métadonnées, vignettes, pellicule, forme d'onde, proxys."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import numpy as np

from .. import config
from . import ffmpeg
from .project import new_id

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".mts", ".m2ts", ".3gp", ".mpg", ".mpeg", ".ts", ".gif"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
AUDIO_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac", ".opus", ".wma", ".aiff", ".aif"}
ALL_EXT = VIDEO_EXT | IMAGE_EXT | AUDIO_EXT

BROWSER_VCODECS = {"h264", "vp8", "vp9", "av1"}
BROWSER_ACODECS = {"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le", "pcm_f32le", "pcm_s24le"}
BROWSER_CONTAINERS = ("mp4", "mov", "webm", "matroska", "m4a", "mp3", "wav", "ogg", "flac")


def cache_key(path: str) -> str:
    st = os.stat(path)
    h = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]
    return h


def media_cache_dir(key: str) -> Path:
    d = config.CACHE_DIR / key
    d.mkdir(parents=True, exist_ok=True)
    return d


def kind_for(path: str, info: dict) -> str:
    ext = Path(path).suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in AUDIO_EXT or (not info.get("hasVideo") and info.get("hasAudio")):
        return "audio"
    if ext == ".gif":
        return "video"
    return "video" if info.get("hasVideo") else "audio"


def describe(path: str, generated: dict | None = None) -> dict:
    """Crée l'entrée média (sans les traitements lourds)."""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    info = ffmpeg.probe(path)
    kind = kind_for(path, info)
    if kind == "image":
        info["duration"] = 0.0
        info["hasAudio"] = False
    m = {
        "id": new_id("med"),
        "name": Path(path).name,
        "path": path,
        "kind": kind,
        "key": cache_key(path),
        "status": "ready",
        "proxy": None,
        "thumb": None,
        "strip": None,
        "waveform": None,
        "alpha": bool(generated and generated.get("alpha")),
        "generated": generated,
        "analysis": None,
        "transcript": None,
        **info,
    }
    return m


def needs_proxy(m: dict) -> bool:
    if m["kind"] == "image":
        return Path(m["path"]).suffix.lower() in {".tif", ".tiff"}
    if m.get("alpha"):
        return False
    fmt = (m.get("format") or "").split(",")
    container_ok = any(f in BROWSER_CONTAINERS for f in fmt)
    if m["kind"] == "audio":
        return not (container_ok and (m.get("acodec") in BROWSER_ACODECS))
    vok = m.get("vcodec") in BROWSER_VCODECS and (m.get("pix_fmt") or "yuv420p") in ("yuv420p", "yuvj420p")
    aok = (not m.get("hasAudio")) or m.get("acodec") in BROWSER_ACODECS
    big = (m.get("width", 0) or 0) > 2600   # 4K et plus : proxy pour une lecture fluide
    return not (container_ok and vok and aok) or big


def make_thumb(m: dict) -> str | None:
    d = media_cache_dir(m["key"])
    out = d / "thumb.jpg"
    if out.exists():
        return str(out)
    if m["kind"] == "audio":
        return None
    t = min(max(m.get("duration", 0) * 0.15, 0), 5) if m["kind"] == "video" else 0
    args = ["-y"]
    if m.get("alpha"):
        args += ["-c:v", "libvpx-vp9"]
    args += ["-ss", f"{t:.3f}", "-i", m["path"], "-frames:v", "1", "-update", "1", "-vf",
             "scale=320:-2:force_original_aspect_ratio=decrease", "-q:v", "4", str(out)]
    try:
        ffmpeg.run(args, timeout=60)
    except Exception:
        try:
            ffmpeg.run(["-y", "-i", m["path"], "-frames:v", "1", "-update", "1", "-vf", "scale=320:-2", str(out)], timeout=60)
        except Exception:
            return None
    return str(out) if out.exists() else None


def make_strip(m: dict, frames: int = 24, height: int = 60) -> str | None:
    """Pellicule (sprite horizontal) affichée dans les clips de la timeline."""
    if m["kind"] != "video" or m.get("duration", 0) <= 0:
        return None
    d = media_cache_dir(m["key"])
    out = d / "strip.jpg"
    if out.exists():
        return str(out)
    rate = frames / max(m["duration"], 0.1)
    args = ["-y"]
    if m.get("alpha"):
        args += ["-c:v", "libvpx-vp9"]
    args += ["-i", m["path"], "-vf",
             f"fps={rate:.6f},scale=-2:{height},tile={frames}x1", "-frames:v", "1", "-update", "1", "-q:v", "5", str(out)]
    try:
        ffmpeg.run(args, timeout=300)
    except Exception:
        return None
    return str(out) if out.exists() else None


def decode_audio_mono(path: str, sr: int = 16000, start: float = 0.0, duration: float | None = None) -> np.ndarray:
    args = [config.FFMPEG or "ffmpeg", "-hide_banner", "-nostdin", "-v", "error"]
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", path]
    if duration:
        args += ["-t", f"{duration:.3f}"]
    args += ["-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    proc = subprocess.run(args, capture_output=True, creationflags=ffmpeg.CREATE_NO_WINDOW)
    if proc.returncode != 0:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(proc.stdout, dtype=np.float32)


def make_waveform(m: dict, per_second: int = 40) -> str | None:
    if not m.get("hasAudio"):
        return None
    d = media_cache_dir(m["key"])
    out = d / "waveform.json"
    if out.exists():
        return str(out)
    sr = 8000
    pcm = decode_audio_mono(m["path"], sr=sr)
    if pcm.size == 0:
        return None
    hop = max(1, sr // per_second)
    n = pcm.size // hop
    if n == 0:
        return None
    peaks = np.abs(pcm[: n * hop]).reshape(n, hop).max(axis=1)
    mx = float(peaks.max()) or 1.0
    peaks = np.round(np.clip(peaks / mx, 0, 1) * 255).astype(int).tolist()
    out.write_text(json.dumps({"rate": per_second, "peaks": peaks}), "utf-8")
    return str(out)


def make_proxy(m: dict, job=None) -> str | None:
    d = media_cache_dir(m["key"])
    if m["kind"] == "image":
        out = d / "proxy.png"
        if not out.exists():
            ffmpeg.run(["-y", "-i", m["path"], str(out)], timeout=120)
        return str(out)
    if m["kind"] == "audio":
        out = d / "proxy.m4a"
        if out.exists():
            return str(out)
        args = ["-i", m["path"], "-vn", "-c:a", "aac", "-b:a", "192k", str(out)]
    else:
        out = d / "proxy.mp4"
        if out.exists():
            return str(out)
        args = ["-i", m["path"], "-map", "0:v:0", "-map", "0:a:0?",
                "-vf", "scale='min(1280,iw)':-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-pix_fmt", "yuv420p", "-g", "15", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    tmp = Path(str(out) + ".part" + out.suffix)
    args[-1] = str(tmp)
    proc = ffmpeg.ProgressProcess(args, m.get("duration") or 1,
                                  lambda p, _i: job and job.set_progress(p, "Création du proxy"))
    if job:
        job.on_cancel(proc.cancel)
    proc.run()
    os.replace(tmp, out)
    return str(out)


def extract_frame(path: str, t: float, out: str, width: int = 640, alpha: bool = False) -> str:
    args = ["-y"]
    if alpha:
        args += ["-c:v", "libvpx-vp9"]
    args += ["-ss", f"{max(0, t):.3f}", "-i", path, "-frames:v", "1", "-update", "1", "-vf", f"scale={width}:-2", "-q:v", "3", out]
    ffmpeg.run(args, timeout=60)
    return out
