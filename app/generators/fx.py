"""Effets visuels générés : particules, fonds animés, titres 3D extrudés."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .. import config
from .encode import FrameWriter, hex_rgb

PARTICLE_TYPES = ["snow", "confetti", "sparks", "bokeh", "stars", "rain", "fireflies", "bubbles", "dust"]
BACKGROUND_TYPES = ["gradient", "aurora", "synthwave", "plasma", "starfield", "waves"]


def _progress(job, i, n, label):
    if job:
        job.set_progress((i + 1) / n, f"{label} {i + 1}/{n}")
        if job.cancelled:
            raise RuntimeError("Annulé")


# =========================================================================== particules
def render_particles(spec: dict, job=None) -> str:
    kind = spec.get("type", "snow")
    if kind not in PARTICLE_TYPES:
        raise ValueError(f"Type de particules inconnu. Choix : {', '.join(PARTICLE_TYPES)}")
    W, H = int(spec.get("width", 1920)), int(spec.get("height", 1080))
    fps, dur = float(spec.get("fps", 30)), float(spec.get("duration", 5))
    n = int(spec.get("count", {"snow": 260, "confetti": 220, "sparks": 160, "bokeh": 45, "stars": 300, "rain": 420,
                                "fireflies": 70, "bubbles": 60, "dust": 400}[kind]))
    colors = [np.array(hex_rgb(c)) for c in spec.get("colors", [])] or None
    speed = float(spec.get("speed", 1.0))
    rnd = np.random.default_rng(int(spec.get("seed", 7)))
    pos = rnd.random((n, 2)) * [W, H]
    size = rnd.random(n)
    phase = rnd.random(n) * 6.28
    palette = {
        "confetti": ["#ff4d6d", "#ffd23f", "#3bceac", "#7c5cff", "#0ead69", "#ff9f1c"],
        "sparks": ["#ffd166", "#ff9f1c", "#fff3b0"], "bokeh": ["#ffd6a5", "#fdffb6", "#caffbf", "#9bf6ff", "#bdb2ff"],
        "fireflies": ["#d9ff66", "#fff59d"], "bubbles": ["#bde0fe"], "stars": ["#ffffff"], "snow": ["#ffffff"],
        "rain": ["#a9c6ff"], "dust": ["#fff1d6"],
    }[kind]
    cols = colors or [np.array(hex_rgb(c)) for c in palette]
    pcol = np.array([cols[i % len(cols)] for i in rnd.integers(0, len(cols), n)])
    if kind == "sparks":
        origin = np.array(spec.get("origin", [0.5, 0.75])) * [W, H]
        ang = rnd.uniform(-math.pi * 0.95, -math.pi * 0.05, n)
        sp = rnd.uniform(200, 900, n)
        vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1)
        life0 = rnd.random(n) * 1.5
        pos[:] = origin
    writer = FrameWriter(f"particules_{kind}", W, H, fps, alpha=not spec.get("background"))
    frames = max(1, int(dur * fps))
    bg = spec.get("background")
    try:
        for fi in range(frames):
            t = fi / fps
            dt = speed / fps
            layer = Image.new("RGBA", (W, H), (*hex_rgb(bg), 255) if bg else (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            blur_layer = None
            if kind == "snow":
                pos[:, 1] += (40 + 90 * size) * dt
                pos[:, 0] += np.sin(t * 1.3 + phase) * 30 * dt
                r = 1.5 + 4 * size
                for (x, y), rr in zip(pos, r):
                    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(255, 255, 255, 220))
            elif kind == "rain":
                pos[:, 1] += (900 + 600 * size) * dt
                pos[:, 0] -= 120 * dt
                for (x, y), s in zip(pos, size):
                    d.line([x, y, x + 6, y - 22 - 20 * s], fill=(170, 200, 255, 140), width=1 + int(s * 2))
            elif kind == "confetti":
                pos[:, 1] += (120 + 160 * size) * dt
                pos[:, 0] += np.sin(t * 2 + phase) * 60 * dt
                for (x, y), s, c, ph in zip(pos, size, pcol, phase):
                    w = 5 + 7 * s
                    h = (3 + 5 * s) * abs(math.sin(t * 6 + ph))
                    a = t * 3 + ph
                    pts = [(x + math.cos(a + k) * w - math.sin(a + k) * h * 0.3, y + math.sin(a + k) * w + math.cos(a + k) * h * 0.3)
                           for k in (0, 1.6, 3.14, 4.7)]
                    d.polygon(pts, fill=(*map(int, c), 255))
            elif kind == "sparks":
                age = (t + life0) % 1.6
                p = origin + vel * age[:, None] + np.array([0, 600]) * (age[:, None] ** 2)
                for (x, y), a_, c, s in zip(p, age, pcol, size):
                    alpha = int(255 * max(0, 1 - a_ / 1.6))
                    rr = 1 + 2.5 * s
                    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(*map(int, c), alpha))
                blur_layer = 3
            elif kind in ("bokeh", "fireflies", "dust"):
                drift = {"bokeh": 18, "fireflies": 40, "dust": 12}[kind]
                pos[:, 0] += np.sin(t * 0.7 + phase) * drift * dt * 3
                pos[:, 1] += np.cos(t * 0.5 + phase * 1.3) * drift * dt * 3 - (8 if kind == "dust" else 0) * dt
                for (x, y), s, c, ph in zip(pos, size, pcol, phase):
                    if kind == "bokeh":
                        rr, alpha = 20 + 60 * s, int(60 + 70 * (0.5 + 0.5 * math.sin(t + ph)))
                    elif kind == "fireflies":
                        rr, alpha = 2 + 3 * s, int(255 * max(0, math.sin(t * 2.5 + ph)) ** 2)
                    else:
                        rr, alpha = 0.8 + 1.6 * s, int(90 + 90 * s)
                    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(*map(int, c), alpha))
                blur_layer = {"bokeh": 6, "fireflies": 2, "dust": 0}[kind]
            elif kind == "stars":
                for (x, y), s, ph in zip(pos, size, phase):
                    tw = 0.5 + 0.5 * math.sin(t * (2 + 4 * s) + ph)
                    rr = 0.6 + 1.8 * s * tw
                    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(255, 255, 255, int(120 + 135 * tw)))
            elif kind == "bubbles":
                pos[:, 1] -= (50 + 80 * size) * dt
                pos[:, 0] += np.sin(t * 1.5 + phase) * 25 * dt
                for (x, y), s in zip(pos, size):
                    rr = 8 + 26 * s
                    d.ellipse([x - rr, y - rr, x + rr, y + rr], outline=(200, 230, 255, 200), width=2)
                    d.ellipse([x - rr * 0.5, y - rr * 0.6, x - rr * 0.2, y - rr * 0.3], fill=(255, 255, 255, 180))
            # recyclage
            if kind not in ("sparks", "stars"):
                pos[:, 0] %= W
                pos[:, 1] %= H
            if blur_layer:
                glow = layer.filter(ImageFilter.GaussianBlur(blur_layer))
                layer = Image.alpha_composite(glow, layer) if kind != "bokeh" else glow
            writer.write(np.asarray(layer))
            _progress(job, fi, frames, "Particules")
        return writer.close()
    except Exception:
        writer.abort()
        raise


# =========================================================================== fonds animés
def render_background(spec: dict, job=None) -> str:
    kind = spec.get("type", "gradient")
    if kind not in BACKGROUND_TYPES:
        raise ValueError(f"Fond inconnu. Choix : {', '.join(BACKGROUND_TYPES)}")
    W, H = int(spec.get("width", 1920)), int(spec.get("height", 1080))
    fps, dur = float(spec.get("fps", 30)), float(spec.get("duration", 5))
    cols = [np.array(hex_rgb(c), float) for c in spec.get("colors", ["#1a0b3d", "#7c5cff", "#00d4ff"])]
    while len(cols) < 3:
        cols.append(cols[-1])
    w, h = W // 4, H // 4
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    xn, yn = xx / w, yy / h
    writer = FrameWriter(f"fond_{kind}", W, H, fps, alpha=False)
    frames = max(1, int(dur * fps))
    speed = float(spec.get("speed", 1.0))
    rnd = np.random.default_rng(3)
    stars = rnd.random((500, 3))
    try:
        for fi in range(frames):
            t = fi / fps * speed
            if kind == "gradient":
                a = t * 0.4
                v = 0.5 + 0.5 * np.sin((xn * math.cos(a) + yn * math.sin(a)) * 3.0 + t)
                img = cols[0] * (1 - v[..., None]) + cols[1] * v[..., None]
                img = img * (1 - 0.35 * yn[..., None]) + cols[2] * 0.35 * yn[..., None]
            elif kind == "aurora":
                v = np.zeros_like(xn)
                for k in range(3):
                    band = np.exp(-((yn - 0.35 - 0.12 * k - 0.08 * np.sin(xn * (5 + k) + t * (0.6 + 0.2 * k))) ** 2) / 0.004)
                    v += band * (0.6 + 0.4 * np.sin(xn * 9 + t * 1.3 + k))
                img = cols[0] * 0.25 + (cols[1] * (1 - xn[..., None]) + cols[2] * xn[..., None]) * np.clip(v, 0, 1.5)[..., None]
            elif kind == "plasma":
                v = (np.sin(xn * 10 + t) + np.sin(yn * 8 - t * 1.2) + np.sin((xn + yn) * 7 + t * 0.7)
                     + np.sin(np.hypot(xn - 0.5, yn - 0.5) * 14 - t * 2)) / 4
                v = 0.5 + 0.5 * v
                img = np.where(v[..., None] < 0.5, cols[0] + (cols[1] - cols[0]) * (v[..., None] * 2),
                               cols[1] + (cols[2] - cols[1]) * ((v[..., None] - 0.5) * 2))
            elif kind == "waves":
                v = 0.5 + 0.5 * np.sin(yn * 18 + np.sin(xn * 4 + t) * 2.5 + t * 1.5)
                img = cols[0] * (1 - v[..., None] * 0.5) + cols[1] * v[..., None] * 0.5 + cols[2] * yn[..., None] * 0.3
            elif kind == "starfield":
                img = np.zeros((h, w, 3)) + cols[0] * 0.3
                z = (stars[:, 2] - t * 0.15) % 1.0 + 0.02
                sx = (stars[:, 0] - 0.5) / z * 0.4 + 0.5
                sy = (stars[:, 1] - 0.5) / z * 0.4 + 0.5
                ok = (sx > 0) & (sx < 1) & (sy > 0) & (sy < 1)
                ix, iy = (sx[ok] * (w - 1)).astype(int), (sy[ok] * (h - 1)).astype(int)
                img[iy, ix] = np.clip((1.2 - z[ok])[:, None] * 255, 0, 255)
            else:  # synthwave
                img = np.zeros((h, w, 3))
                horizon = 0.55
                sky = yn < horizon
                g = (yn / horizon)[..., None]
                img[:] = cols[0] * (1 - g) + cols[1] * g
                sun = np.hypot((xn - 0.5) * w / h, yn - horizon + 0.12) < 0.2
                stripes = (np.sin(yn * 160) > -0.2) | (yn < horizon - 0.2)
                img[sun & sky & stripes] = cols[2] * 0.4 + np.array([255, 200, 80]) * 0.6
                gy = (yn - horizon).clip(1e-3, None)
                depth = 0.08 / gy
                gx = (xn - 0.5) * depth * 8
                lines = (np.abs(((depth + t * 0.8) % 1.0) - 0.5) > 0.47) | (np.abs((gx % 1.0) - 0.5) > 0.46)
                ground = ~sky
                img[ground] = cols[0][None] * 0.4
                img[ground & lines] = cols[2]
            arr = np.clip(img, 0, 255).astype(np.uint8)
            frame = Image.fromarray(arr, "RGB").resize((W, H), Image.BICUBIC).convert("RGBA")
            writer.write(np.asarray(frame))
            _progress(job, fi, frames, "Fond animé")
        return writer.close()
    except Exception:
        writer.abort()
        raise


# =========================================================================== titre 3D
def render_title3d(spec: dict, job=None) -> str:
    """Titre en relief (extrusion), avec apparition, balancement et reflet lumineux."""
    text = str(spec.get("text", "TITRE"))
    W, H = int(spec.get("width", 1920)), int(spec.get("height", 1080))
    fps, dur = float(spec.get("fps", 30)), float(spec.get("duration", 4))
    size = int(spec.get("size", 200) * W / 1920)
    face = hex_rgb(spec.get("color", "#ffffff"))
    side = hex_rgb(spec.get("sideColor", "#7c5cff"))
    depth = int(spec.get("depth", 24) * W / 1920)
    font = ImageFont.truetype(config.font_path(spec.get("font", "Impact"), True), size)
    tmp = Image.new("L", (10, 10))
    bbox = ImageDraw.Draw(tmp).multiline_textbbox((0, 0), text, font=font, align="center")
    tw, th = int(bbox[2] - bbox[0] + 40), int(bbox[3] - bbox[1] + 40)
    mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask).multiline_text((20 - int(bbox[0]), 20 - int(bbox[1])), text, font=font, fill=255, align="center")
    writer = FrameWriter("titre3d", W, H, fps, alpha=True)
    frames = max(1, int(dur * fps))
    anim = spec.get("animation", "rise")
    try:
        for fi in range(frames):
            t = fi / fps
            p = min(1.0, t / 0.8)
            e = 1 - (1 - p) ** 3
            out_p = max(0.0, (t - (dur - 0.5)) / 0.5)
            sway = math.sin(t * 1.4) * 0.15
            dx, dy = math.cos(0.9 + sway), math.sin(0.9 + sway)
            layer = Image.new("RGBA", (tw + depth * 2, th + depth * 2), (0, 0, 0, 0))
            for k in range(depth, 0, -1):
                shade = 0.45 + 0.55 * (1 - k / depth)
                col = tuple(int(c * shade) for c in side) + (255,)
                layer.paste(Image.new("RGBA", (tw, th), col), (depth + int(dx * k), depth + int(dy * k)), mask)
            # face avant avec léger dégradé + reflet animé
            grad = np.linspace(1.0, 0.78, th)[:, None, None]
            facearr = (np.array(face, float)[None, None, :] * grad).repeat(tw, 1)
            sx = int(((t * 0.6) % 1.6 - 0.3) * tw)
            xs = np.arange(tw)[None, :]
            shine = np.exp(-((xs - sx - np.arange(th)[:, None] * 0.5) ** 2) / (2 * (tw * 0.04) ** 2))
            facearr = np.clip(facearr + shine[..., None] * 120, 0, 255)
            fimg = Image.fromarray(np.dstack([facearr, np.full((th, tw), 255)]).astype(np.uint8), "RGBA")
            layer.paste(fimg, (depth, depth), mask)
            s = 0.3 + 0.7 * e if anim in ("zoom", "rise") else 1.0
            if out_p > 0:
                s *= 1 + 0.3 * out_p
            lw, lh = max(2, int(layer.width * s)), max(2, int(layer.height * s))
            lay = layer.resize((lw, lh), Image.LANCZOS)
            alpha_mul = e * (1 - out_p)
            if alpha_mul < 1:
                a = np.asarray(lay).copy()
                a[..., 3] = (a[..., 3] * alpha_mul).astype(np.uint8)
                lay = Image.fromarray(a, "RGBA")
            frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            oy = int((1 - e) * H * 0.15) if anim == "rise" else 0
            frame.alpha_composite(lay, ((W - lw) // 2, (H - lh) // 2 + oy))
            writer.write(np.asarray(frame))
            _progress(job, fi, frames, "Titre 3D")
        return writer.close()
    except Exception:
        writer.abort()
        raise
