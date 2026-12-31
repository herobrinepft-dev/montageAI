"""Encodage d'images RGBA générées en vidéo WebM VP9 avec transparence."""
from __future__ import annotations

import subprocess
import time
import uuid
from pathlib import Path

import numpy as np

from .. import config
from ..core import ffmpeg


class FrameWriter:
    def __init__(self, name: str, width: int, height: int, fps: float, alpha: bool = True) -> None:
        self.width, self.height, self.fps, self.alpha = width - width % 2, height - height % 2, fps, alpha
        safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_") or "gen"
        ext = ".webm" if alpha else ".mp4"
        self.path = str(config.GENERATED_DIR / f"{safe}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}{ext}")
        if alpha:
            enc = ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "28", "-deadline", "realtime",
                   "-cpu-used", "8", "-row-mt", "1", "-auto-alt-ref", "0"]
        else:
            enc = ["-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        cmd = [ffmpeg.require_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
               "-s", f"{self.width}x{self.height}", "-r", str(fps), "-i", "-", *enc, self.path]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                     creationflags=ffmpeg.CREATE_NO_WINDOW)

    def write(self, frame) -> None:
        arr = np.asarray(frame, dtype=np.uint8)
        if arr.shape[0] != self.height or arr.shape[1] != self.width:
            arr = arr[: self.height, : self.width]
        assert self.proc.stdin
        self.proc.stdin.write(arr.tobytes())

    def close(self) -> str:
        assert self.proc.stdin
        self.proc.stdin.close()
        self.proc.wait()
        if self.proc.returncode != 0:
            err = self.proc.stderr.read().decode("utf-8", "replace") if self.proc.stderr else ""
            raise ffmpeg.FFmpegError(err[-1500:])
        return self.path

    def abort(self) -> None:
        try:
            self.proc.kill()
            Path(self.path).unlink(missing_ok=True)
        except Exception:
            pass


def hex_rgb(c: str, default=(255, 255, 255)) -> tuple[int, int, int]:
    try:
        c = c.lstrip("#")
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except Exception:
        return default
