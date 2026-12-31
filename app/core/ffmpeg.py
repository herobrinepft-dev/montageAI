"""Enveloppe bas niveau autour de FFmpeg / FFprobe."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from typing import Callable, Optional

from .. import config

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class FFmpegError(RuntimeError):
    pass


def require_ffmpeg() -> str:
    if not config.FFMPEG:
        raise FFmpegError("FFmpeg est introuvable. Installez-le (winget install Gyan.FFmpeg) puis relancez.")
    return config.FFMPEG


def run(args: list[str], timeout: float | None = None, input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    cmd = [require_ffmpeg(), "-hide_banner", *(["-nostdin"] if input_bytes is None else []), *args]
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout, input=input_bytes,
                          creationflags=CREATE_NO_WINDOW)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace")[-3000:]
        raise FFmpegError(err)
    return proc


def probe(path: str) -> dict:
    """Renvoie les métadonnées normalisées d'un fichier média."""
    if config.FFPROBE:
        cmd = [config.FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path]
        proc = subprocess.run(cmd, capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=60)
        if proc.returncode != 0:
            raise FFmpegError(proc.stderr.decode("utf-8", "replace"))
        data = json.loads(proc.stdout.decode("utf-8", "replace") or "{}")
    else:
        data = _probe_with_ffmpeg(path)

    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)

    def _f(x, default=0.0):
        try:
            return float(x)
        except (TypeError, ValueError):
            return default

    fps = 0.0
    if v:
        for key in ("avg_frame_rate", "r_frame_rate"):
            fr = v.get(key, "0/0")
            try:
                n, d = fr.split("/")
                if float(d) > 0 and float(n) > 0:
                    fps = float(n) / float(d)
                    break
            except Exception:
                pass
    duration = _f(fmt.get("duration")) or _f(v.get("duration") if v else 0) or _f(a.get("duration") if a else 0)
    width = int(v.get("width", 0)) if v else 0
    height = int(v.get("height", 0)) if v else 0
    rotation = 0
    if v:
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rotation = int(_f(sd.get("rotation")))
        tags_rot = v.get("tags", {}).get("rotate")
        if tags_rot:
            rotation = int(_f(tags_rot))
    if abs(rotation) in (90, 270):
        width, height = height, width
    return {
        "duration": duration,
        "format": fmt.get("format_name", ""),
        "bitrate": int(_f(fmt.get("bit_rate"))),
        "hasVideo": v is not None,
        "hasAudio": a is not None,
        "vcodec": v.get("codec_name") if v else None,
        "pix_fmt": v.get("pix_fmt") if v else None,
        "acodec": a.get("codec_name") if a else None,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "sampleRate": int(_f(a.get("sample_rate"))) if a else 0,
        "channels": int(a.get("channels", 0)) if a else 0,
        "frames": int(_f(v.get("nb_frames"))) if v else 0,
        "rotation": rotation,
    }


def _probe_with_ffmpeg(path: str) -> dict:
    proc = subprocess.run([require_ffmpeg(), "-hide_banner", "-i", path], capture_output=True,
                          creationflags=CREATE_NO_WINDOW)
    txt = proc.stderr.decode("utf-8", "replace")
    out: dict = {"format": {}, "streams": []}
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", txt)
    if m:
        out["format"]["duration"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    for line in txt.splitlines():
        if "Video:" in line:
            s = {"codec_type": "video", "codec_name": line.split("Video:")[1].split()[0].strip(",")}
            mm = re.search(r"(\d{2,5})x(\d{2,5})", line)
            if mm:
                s["width"], s["height"] = int(mm[1]), int(mm[2])
            mf = re.search(r"([\d.]+) fps", line)
            if mf:
                s["avg_frame_rate"] = f"{mf[1]}/1"
            out["streams"].append(s)
        elif "Audio:" in line:
            s = {"codec_type": "audio", "codec_name": line.split("Audio:")[1].split()[0].strip(",")}
            ms = re.search(r"(\d+) Hz", line)
            if ms:
                s["sample_rate"] = ms[1]
            out["streams"].append(s)
    return out


class ProgressProcess:
    """Exécute FFmpeg avec `-progress pipe:1` et remonte la progression (0..1)."""

    def __init__(self, args: list[str], total_seconds: float,
                 on_progress: Optional[Callable[[float, dict], None]] = None) -> None:
        self.args = args
        self.total = max(total_seconds, 0.001)
        self.on_progress = on_progress
        self.proc: subprocess.Popen | None = None
        self.cancelled = False
        self.stderr_tail: list[str] = []

    def run(self) -> None:
        cmd = [require_ffmpeg(), "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats", *self.args]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     creationflags=CREATE_NO_WINDOW)

        def _drain_err():
            assert self.proc and self.proc.stderr
            for raw in self.proc.stderr:
                self.stderr_tail.append(raw.decode("utf-8", "replace").rstrip())
                if len(self.stderr_tail) > 80:
                    self.stderr_tail.pop(0)

        t = threading.Thread(target=_drain_err, daemon=True)
        t.start()
        info: dict = {}
        assert self.proc.stdout
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            info[k] = v
            if k == "progress":
                us = info.get("out_time_us") or info.get("out_time_ms") or "0"
                try:
                    secs = max(0.0, int(us) / 1_000_000)
                except ValueError:
                    secs = 0.0
                if self.on_progress:
                    self.on_progress(min(1.0, secs / self.total), dict(info))
        self.proc.wait()
        t.join(timeout=2)
        if self.cancelled:
            raise FFmpegError("Annulé")
        if self.proc.returncode != 0:
            raise FFmpegError("\n".join(self.stderr_tail[-25:]))

    def cancel(self) -> None:
        self.cancelled = True
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except Exception:
                pass


def escape_filter_path(path: str) -> str:
    """Échappe un chemin pour une option de filtre FFmpeg (ex: fontfile, textfile)."""
    p = str(path).replace("\\", "/")
    p = p.replace(":", "\\:").replace("'", "\\'")
    return f"'{p}'"
