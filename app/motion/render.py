"""Rendu vidéo des séquences motion design.

La page `ui/motion/render.html` (même moteur que l'aperçu) est chargée dans Microsoft Edge sans
interface (Playwright). Pour chaque image, le temps exact est fixé (rendu déterministe), une capture
est prise puis envoyée à FFmpeg : MP4 H.264 (fond stylé) ou WebM VP9 avec transparence (incrustation).
"""
from __future__ import annotations

import subprocess
import time
import uuid

from .. import config
from ..core import ffmpeg


def available() -> tuple[bool, str]:
    try:
        import playwright  # noqa: F401
    except Exception:
        return False, "Le module Python « playwright » est requis (pip install playwright)."
    return True, ""


def render(spec: dict, job=None) -> dict:
    ok, why = available()
    if not ok:
        raise RuntimeError(why)
    from playwright.sync_api import sync_playwright

    W, H = int(spec.get("width", 1920)), int(spec.get("height", 1080))
    W, H = W - W % 2, H - H % 2
    fps = float(spec.get("fps", 30))
    transparent = spec.get("background") == "transparent"
    url = f"http://127.0.0.1:{config.RUNTIME.get('port')}/ui/motion/render.html"
    name = "".join(ch for ch in str(spec.get("name", "motion")) if ch.isalnum() or ch in "-_")[:40] or "motion"
    out = config.GENERATED_DIR / f"motion_{name}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}{'.webm' if transparent else '.mp4'}"
    if transparent:
        enc = ["-f", "image2pipe", "-c:v", "png", "-framerate", str(fps), "-i", "-",
               "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "22", "-row-mt", "1",
               "-deadline", "good", "-cpu-used", "4", "-auto-alt-ref", "0"]
    else:
        enc = ["-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(fps), "-i", "-",
               "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv420p", "-tune", "animation",
               "-movflags", "+faststart"]
    cmd = [ffmpeg.require_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *enc, "-r", str(fps), str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=ffmpeg.CREATE_NO_WINDOW)
    if job:
        job.on_cancel(proc.kill)
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="msedge")
            except Exception:
                browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.wait_for_function("window.__ready === true", timeout=20000)
            duration = float(page.evaluate("async (s) => await window.__load(s)", spec))
            if errors:
                raise RuntimeError("Erreur du moteur motion : " + errors[0])
            n = max(1, int(round(duration * fps)))
            if job:
                job.set_progress(0.02, "Préparation du rendu")
            for i in range(n):
                if job and job.cancelled:
                    raise RuntimeError("Annulé")
                page.evaluate("(t) => window.__render(t)", i / fps)
                img = page.screenshot(type="png", omit_background=True) if transparent else \
                    page.screenshot(type="jpeg", quality=95)
                assert proc.stdin
                proc.stdin.write(img)
                if job and (i % 3 == 0 or i == n - 1):
                    job.set_progress(0.03 + 0.95 * (i + 1) / n, f"Image {i + 1}/{n}")
            browser.close()
        assert proc.stdin
        proc.stdin.close()
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr.read().decode("utf-8", "replace") if proc.stderr else "")[-1500:])
    except Exception:
        try:
            proc.kill()
            out.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    return {"path": str(out), "duration": duration, "frames": n, "transparent": transparent}
