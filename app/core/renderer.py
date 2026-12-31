"""Moteur de rendu : traduit la timeline en graphe de filtres FFmpeg.

Le même moteur sert à :
  * l'exportation finale haute qualité (`export`) ;
  * la capture d'une image précise de la composition (`snapshot`) — utilisée par l'IA
    pour « voir » le montage, et par l'interface.
"""
from __future__ import annotations

import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

from .. import config
from . import ffmpeg
from .effects import effect_filters, EFFECTS
from .project import clip_end, project_duration, track_by_id, visual_tracks_bottom_up, clips_on_track

QUALITY_CRF = {"max": 14, "high": 18, "medium": 23, "low": 28}

EXPORT_PRESETS = {
    "youtube1080": {"name": "YouTube 1080p (H.264)", "container": "mp4", "vcodec": "h264", "width": 1920, "height": 1080, "fps": 30, "quality": "high", "abitrate": 192},
    "youtube4k": {"name": "YouTube 4K (H.264)", "container": "mp4", "vcodec": "h264", "width": 3840, "height": 2160, "fps": 30, "quality": "high", "abitrate": 320},
    "hevc1080": {"name": "H.265 / HEVC 1080p (compact)", "container": "mp4", "vcodec": "h265", "width": 1920, "height": 1080, "fps": 30, "quality": "high", "abitrate": 192},
    "vertical": {"name": "TikTok / Reels / Shorts 9:16", "container": "mp4", "vcodec": "h264", "width": 1080, "height": 1920, "fps": 30, "quality": "high", "abitrate": 192},
    "square": {"name": "Instagram carré 1:1", "container": "mp4", "vcodec": "h264", "width": 1080, "height": 1080, "fps": 30, "quality": "high", "abitrate": 192},
    "prores": {"name": "Master ProRes 422 HQ (.mov)", "container": "mov", "vcodec": "prores", "width": 0, "height": 0, "fps": 0, "quality": "max", "abitrate": 0},
    "webm": {"name": "Web VP9 (.webm)", "container": "webm", "vcodec": "vp9", "width": 1920, "height": 1080, "fps": 30, "quality": "high", "abitrate": 160},
    "gif": {"name": "GIF animé", "container": "gif", "vcodec": "gif", "width": 640, "height": 0, "fps": 15, "quality": "medium", "abitrate": 0},
    "mp3": {"name": "Audio MP3", "container": "mp3", "vcodec": "none", "width": 0, "height": 0, "fps": 0, "quality": "high", "abitrate": 320},
    "wav": {"name": "Audio WAV", "container": "wav", "vcodec": "none", "width": 0, "height": 0, "fps": 0, "quality": "max", "abitrate": 0},
}


def _ffmpeg_major() -> int:
    try:
        out = subprocess.run([config.FFMPEG, "-version"], capture_output=True,
                             creationflags=ffmpeg.CREATE_NO_WINDOW).stdout.decode("utf-8", "replace")
        m = re.search(r"version (?:n)?(\d+)", out)
        return int(m[1]) if m else 6
    except Exception:
        return 6


_MAJOR: int | None = None


def ffmpeg_major() -> int:
    global _MAJOR
    if _MAJOR is None:
        _MAJOR = _ffmpeg_major()
    return _MAJOR


def _num(x: float) -> str:
    return f"{x:.6f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)


def _hex_color(c: str, alpha: float | None = None) -> str:
    c = (c or "#000000").strip()
    if c.startswith("#"):
        c = "0x" + c[1:7]
    return f"{c}@{alpha:.3f}" if alpha is not None else c


def ease_expr(p: str, ease: str) -> str:
    if ease == "ease":
        return f"({p})*({p})*(3-2*({p}))"
    if ease == "easein":
        return f"({p})*({p})"
    if ease == "easeout":
        return f"(1-(1-({p}))*(1-({p})))"
    return p


def keyframe_expr(kfs: list[dict], L: str, scale: float = 1.0, offset: float = 0.0) -> str:
    """Expression FFmpeg par morceaux pour une liste de keyframes (temps local du clip)."""
    kfs = sorted(kfs, key=lambda k: k["t"])
    if not kfs:
        return "0"

    def v(k):
        return float(k["v"]) * scale + offset

    expr = _num(v(kfs[-1]))
    for i in range(len(kfs) - 2, -1, -1):
        a, b = kfs[i], kfs[i + 1]
        dt = max(1e-6, b["t"] - a["t"])
        if a.get("ease") == "hold":
            seg = _num(v(a))
        else:
            p = f"(({L})-{_num(a['t'])})/{_num(dt)}"
            seg = f"{_num(v(a))}+({_num(v(b) - v(a))})*{ease_expr(p, a.get('ease', 'linear'))}"
        expr = f"if(lt({L},{_num(b['t'])}),{seg},{expr})"
    return f"if(lt({L},{_num(kfs[0]['t'])}),{_num(v(kfs[0]))},{expr})"


def static_kf_value(clip: dict, prop: str, default: float) -> float:
    kfs = (clip.get("keyframes") or {}).get(prop) or []
    if len(kfs) == 1:
        return float(kfs[0]["v"])
    return default


def atempo_chain(speed: float) -> list[str]:
    out = []
    s = speed
    while s > 2.0:
        out.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) > 1e-4:
        out.append(f"atempo={s:.5f}")
    return out


class GraphBuilder:
    def __init__(self, project: dict, opts: dict) -> None:
        self.p = project
        s = project["settings"]
        self.pw, self.ph = int(s["width"]), int(s["height"])
        self.fps = float(opts.get("fps") or s["fps"])
        ow, oh = int(opts.get("width") or 0), int(opts.get("height") or 0)
        if ow <= 0 and oh <= 0:
            ow, oh = self.pw, self.ph
        elif oh <= 0:
            oh = round(ow * self.ph / self.pw)
        elif ow <= 0:
            ow = round(oh * self.pw / self.ph)
        self.ow, self.oh = ow - ow % 2, oh - oh % 2
        self.k = min(self.ow / self.pw, self.oh / self.ph)       # facteur projet -> sortie
        self.W = max(2, int(round(self.pw * self.k / 2)) * 2)     # canevas de composition
        self.H = max(2, int(round(self.ph * self.k / 2)) * 2)
        total = project_duration(project)
        r0 = float(opts.get("start") or 0.0)
        r1 = float(opts.get("end") or total)
        self.r0, self.r1 = max(0.0, r0), max(r0 + 1.0 / self.fps, min(r1, total if total > 0 else r1))
        self.T = self.r1 - self.r0
        self.inputs: list[list[str]] = []
        self.chains: list[str] = []
        self.audio_labels: list[str] = []
        self.tmpdir = Path(tempfile.mkdtemp(prefix="mvr_"))
        self.video = opts.get("video", True)
        self.audio = opts.get("audio", True)
        self.normalize = bool(opts.get("normalize"))
        self.n = 0

    # ------------------------------------------------------------------ utilitaires
    def _input(self, args: list[str]) -> int:
        self.inputs.append(args)
        return len(self.inputs) - 1

    def _label(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}{self.n}"

    def _join(self, src: str, filters: list[str], dst: str) -> str:
        """Assemble une chaîne en gérant les filtres multi-entrées (ex : lueur)."""
        uid = self._label("x")
        out = f"[{src}]"
        first = True
        for f in filters:
            f = f.replace("__g", f"{uid}g").replace("__w", f"{uid}w")
            if f.startswith("[") or f.startswith(";"):
                out += ";" + f.lstrip(";")
            else:
                out += ("" if first else ",") + f
            first = False
        if first:
            out += "null"
        return out + f"[{dst}]"

    # ------------------------------------------------------------------ construction
    def build(self) -> tuple[list[str], str, str | None, str | None]:
        bg = self.p["settings"].get("background", "#000000")
        vlabel = None
        if self.video:
            base = "base0"
            self.chains.append(f"color=c={_hex_color(bg)}:s={self.W}x{self.H}:r={_num(self.fps)}:d={_num(self.T)},format=yuv420p[{base}]")
            for track in visual_tracks_bottom_up(self.p):
                if track.get("hidden"):
                    continue
                for c in clips_on_track(self.p, track["id"]):
                    if c["type"] == "audio":
                        continue
                    base = self._visual_clip(c, base) or base
            vlabel = base
        alabel = None
        if self.audio:
            for track in self.p["tracks"]:
                if track.get("muted"):
                    continue
                for c in clips_on_track(self.p, track["id"]):
                    self._audio_clip(c, track)
            alabel = "aout"
            if self.audio_labels:
                ins = "".join(f"[{a}]" for a in self.audio_labels)
                norm = "loudnorm=I=-14:TP=-1.5:LRA=11," if self.normalize else ""
                self.chains.append(f"{ins}amix=inputs={len(self.audio_labels)}:normalize=0:dropout_transition=0,"
                                   f"{norm}alimiter=limit=0.97:level=false,apad,atrim=0:{_num(self.T)}[aout]")
            else:
                self.chains.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{_num(self.T)}[aout]")
        args: list[str] = []
        for a in self.inputs:
            args += a
        return args, ";\n".join(self.chains), vlabel, alabel

    def _window(self, c: dict):
        vs, ve = max(c["start"], self.r0), min(clip_end(c), self.r1)
        if ve - vs <= 1e-4:
            return None
        return vs, ve, vs - self.r0, ve - self.r0, vs - c["start"]  # vs, ve, ovs, ove, skip

    # ------------------------------------------------------------------ clips visuels
    def _visual_clip(self, c: dict, base: str) -> str | None:
        win = self._window(c)
        if not win:
            return None
        vs, ve, ovs, ove, skip = win
        D = ve - vs
        media = self.p["media"].get(c.get("mediaId") or "")
        speed = max(0.05, float(c.get("speed") or 1.0))
        k = self.k
        W, H = self.W, self.H
        kf = c.get("keyframes") or {}
        L = f"(t+{_num(skip)})"          # temps local du clip dans les filtres de la chaîne
        chain: list[str] = []
        lbl = self._label("v")

        if c["type"] in ("video", "image") and media:
            src_path = media["path"]
            if c["type"] == "video" or media["kind"] == "video":
                pre = ["-c:v", "libvpx-vp9"] if media.get("alpha") else []
                idx = self._input([*pre, "-ss", _num(c["in"] + skip * speed), "-t", _num(D * speed + 0.5), "-i", src_path])
                src = f"{idx}:v"
                chain += [f"trim=duration={_num(D * speed)}", f"setpts=(PTS-STARTPTS)/{_num(speed)}"]
            else:
                idx = self._input(["-loop", "1", "-framerate", _num(self.fps), "-t", _num(D + 0.2), "-i", src_path])
                src = f"{idx}:v"
                chain += [f"trim=duration={_num(D)}", "setpts=PTS-STARTPTS"]
            chain.append(f"fps={_num(self.fps)}")
            cr = c.get("crop") or {}
            if any(float(cr.get(x, 0)) > 0 for x in ("left", "right", "top", "bottom")):
                l, r, t_, b = (float(cr.get(x, 0)) for x in ("left", "right", "top", "bottom"))
                chain.append(f"crop=iw*{_num(max(0.02, 1 - l - r))}:ih*{_num(max(0.02, 1 - t_ - b))}:iw*{_num(l)}:ih*{_num(t_)}")
            pre, post_scale = self._scale_filters(c, media, L)
            chain += pre
        elif c["type"] == "color":
            src = None
            chain.append(f"color=c={_hex_color(c.get('color', '#000000'))}:s={W}x{H}:r={_num(self.fps)}:d={_num(D)}")
            pre, post_scale = self._scale_filters(c, {"width": W, "height": H}, L, generated=True)
            chain += pre
        elif c["type"] == "text":
            src = None
            post_scale = []
            self._frame_size = (W, H)
            chain += self._text_filters(c, D, skip)
        else:
            return None

        # effets
        alpha_stage: list[str] = []
        for e in c.get("effects", []):
            fl = effect_filters(e, {"k": k})
            if EFFECTS.get(e.get("type"), {}).get("stage") == "alpha":
                alpha_stage += fl
            else:
                chain += fl
        chain.append("format=rgba")
        chain += alpha_stage
        chain += post_scale
        chain += self._alpha_anim(c, skip, D, self._frame_size)

        op = float(c.get("opacity", 1.0))
        if "opacity" not in kf or len(kf["opacity"]) < 2:
            op = static_kf_value(c, "opacity", op)
            if op < 0.999:
                chain.append(f"colorchannelmixer=aa={_num(max(0.0, op))}")

        # rotation
        rot_kf = kf.get("rotation") or []
        if len(rot_kf) >= 2:
            a = keyframe_expr(rot_kf, L, math.pi / 180)
            chain.append(f"rotate=a='{a}':ow='hypot(iw,ih)':oh='hypot(iw,ih)':c=none")
        else:
            rot = static_kf_value(c, "rotation", float(c["transform"].get("rotation", 0)))
            if abs(rot) > 0.01:
                a = rot * math.pi / 180
                chain.append(f"rotate=a={_num(a)}:ow='rotw({_num(a)})':oh='roth({_num(a)})':c=none")


        # positionnement temporel dans la sortie
        chain.append(f"setpts=PTS-STARTPTS+{_num(ovs)}/TB")
        if src is None:
            # source générée (couleur / texte) : la source est le premier élément de la chaîne
            src = self._label("g")
            self.chains.append(f"{chain[0]}[{src}]")
            chain = chain[1:]
        self.chains.append(self._join(src, chain, lbl))

        # position (overlay)
        Lo = f"(t-{_num(ovs - skip)})"   # temps local du clip dans l'overlay
        x = self._pos_expr(c, "x", Lo, k)
        y = self._pos_expr(c, "y", Lo, k)
        tr = c.get("transitionIn") or {}
        ttype, td = tr.get("type"), float(tr.get("duration") or 0)
        if c["type"] == "text":
            ax, ay = float(c["text"].get("x", 0.5)), float(c["text"].get("y", 0.5))
            bx, by = f"{_num(ax)}*(W-w)", f"{_num(ay)}*(H-h)"
            anim = c["text"].get("anim")
            ad = max(0.05, float(c["text"].get("animDuration", 0.5)))
            if anim in ("slideup", "slidedown") and skip < ad:
                sign = 1 if anim == "slideup" else -1
                pr = ease_expr(f"min(1,max(0,{Lo}/{_num(ad)}))", "easeout")
                y = f"{y}+{sign}*{int(H * 0.08)}*(1-{pr})"
        else:
            bx, by = "(W-w)/2", "(H-h)/2"
        if ttype in ("slideleft", "slideright", "slideup", "slidedown") and td > 0 and skip < td:
            pr = f"min(1,max(0,{Lo}/{_num(td)}))"
            ep = ease_expr(pr, "easeout")
            if ttype == "slideleft":
                x = f"{x}+W*(1-{ep})"
            elif ttype == "slideright":
                x = f"{x}-W*(1-{ep})"
            elif ttype == "slideup":
                y = f"{y}+H*(1-{ep})"
            else:
                y = f"{y}-H*(1-{ep})"
        out = self._label("b")
        self.chains.append(f"[{base}][{lbl}]overlay=x='{bx}+{x}':y='{by}+{y}':eof_action=pass:"
                           f"enable='between(t,{_num(ovs)},{_num(ove)})'[{out}]")
        return out

    def _pos_expr(self, c: dict, prop: str, Lo: str, k: float) -> str:
        kfs = (c.get("keyframes") or {}).get(prop) or []
        if len(kfs) >= 2:
            return f"({keyframe_expr(kfs, Lo, k)})"
        val = static_kf_value(c, prop, float(c["transform"].get(prop, 0)))
        return f"({_num(val * k)})"

    def _scale_filters(self, c: dict, media: dict, L: str, generated: bool = False) -> tuple[list[str], list[str]]:
        """Renvoie (filtres de mise à l'échelle statiques, filtres dynamiques à appliquer après le passage en RGBA).

        Les échelles animées (keyframes, transition zoom) utilisent un canevas transparent de taille fixe
        + zoompan, car FFmpeg n'accepte pas de taille d'image variable en entrée d'overlay.
        """
        W, H = self.W, self.H
        kf = c.get("keyframes") or {}
        s_kf = kf.get("scale") or []
        tr = c.get("transitionIn") or {}
        zoom = tr.get("type") == "zoomin" and float(tr.get("duration") or 0) > 0
        dyn = len(s_kf) >= 2 or zoom
        static_s = static_kf_value(c, "scale", float(c["transform"].get("scale", 1.0)))
        fit = c.get("fit", "fit")
        mw, mh = float(media.get("width") or W), float(media.get("height") or H)
        if fit == "none":
            bw, bh = mw * self.k, mh * self.k
        elif fit == "stretch":
            bw, bh = W, H
        else:
            r = (min if fit == "fit" else max)(W / mw, H / mh)
            bw, bh = mw * r, mh * r
        if not dyn:
            w2 = max(2, int(bw * static_s / 2) * 2)
            h2 = max(2, int(bh * static_s / 2) * 2)
            self._frame_size = (w2, h2)
            if generated and w2 == W and h2 == H:
                return [], []
            return [f"scale={w2}:{h2}:flags=bicubic", "setsar=1"], []
        Lz = L.replace("t+", "in_time+")
        if len(s_kf) >= 2:
            vals = [max(0.02, float(k["v"])) for k in s_kf]
            sexpr = f"({keyframe_expr(s_kf, Lz)})"
        else:
            vals = [max(0.02, static_s)]
            sexpr = _num(static_s)
        smin, smax = min(vals), max(vals)
        if zoom:
            td = float(tr["duration"])
            sexpr = f"{sexpr}*(0.6+0.4*{ease_expr(f'min(1,{Lz}/{_num(td)})', 'easeout')})"
            smin *= 0.6
        f = smax / smin
        w2 = max(2, int(bw * smax / 2) * 2)
        h2 = max(2, int(bh * smax / 2) * 2)
        pw, ph = max(2, int(w2 * f / 2) * 2), max(2, int(h2 * f / 2) * 2)
        self._frame_size = (w2, h2)
        pre = [f"scale={w2}:{h2}:flags=bicubic", "setsar=1"]
        post = [f"pad={pw}:{ph}:(ow-iw)/2:(oh-ih)/2:color=black@0",
                f"zoompan=z='max(1,{sexpr}/{_num(smin)})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d=1:s={w2}x{h2}:fps={_num(self.fps)}", "format=rgba"]
        return pre, post

    def _alpha_anim(self, c: dict, skip: float, D: float, size: tuple[int, int]) -> list[str]:
        """Fondus, transitions d'entrée (volets, cercle) et opacité animée.

        Les cas simples utilisent `fade` ; les autres un masque en niveaux de gris calculé en basse
        résolution (geq), agrandi puis multiplié avec le canal alpha — rapide même en 4K.
        """
        out: list[str] = []
        dur = float(c["duration"])
        fi = float(c.get("fadeIn") or 0)
        fo = float(c.get("fadeOut") or 0)
        tr = c.get("transitionIn") or {}
        ttype, td = tr.get("type"), float(tr.get("duration") or 0)
        if ttype in ("fade", "zoomin") and td > 0:
            fi = max(fi, td)
        if c["type"] == "text":
            t = c.get("text") or {}
            ad = float(t.get("animDuration", 0.5))
            if t.get("anim") in ("fade", "slideup", "slidedown", "pop"):
                fi = max(fi, ad * 0.8)
        kf_op = (c.get("keyframes") or {}).get("opacity") or []
        Lg = f"(T+{_num(skip)})"
        terms: list[str] = []
        full = False          # le masque doit-il couvrir tout le clip ?
        window = 0.0
        if fi > 0 and skip < fi:
            if skip == 0:
                out.append(f"fade=t=in:st=0:d={_num(fi)}:alpha=1")
            else:
                terms.append(f"min(1,{Lg}/{_num(fi)})")
                window = max(window, fi)
        if fo > 0:
            st = dur - fo - skip
            if st >= 0:
                out.append(f"fade=t=out:st={_num(st)}:d={_num(fo)}:alpha=1")
            else:
                terms.append(f"min(1,max(0,({_num(dur)}-{Lg})/{_num(fo)}))")
                full = True
        if len(kf_op) >= 2:
            terms.append(f"max(0,min(1,{keyframe_expr(kf_op, Lg)}))")
            full = True
        spatial = None
        if ttype in ("wipeleft", "wiperight", "wipeup", "wipedown", "circle") and td > 0 and skip < td:
            p = f"min(1,{Lg}/{_num(td)})"
            spatial = {
                "wipeleft": f"gte(X,W*(1-{p}))",
                "wiperight": f"lte(X,W*{p})",
                "wipeup": f"gte(Y,H*(1-{p}))",
                "wipedown": f"lte(Y,H*{p})",
                "circle": f"lte(hypot(X-W/2,Y-H/2),hypot(W/2,H/2)*{p})",
            }[ttype]
            window = max(window, td)
        if not terms and not spatial:
            return out
        mdur = D if full else max(1.0 / self.fps, min(D, window - skip))
        w, h = size
        if spatial:
            mw, mh = max(2, (w // 4) // 2 * 2), max(2, (h // 4) // 2 * 2)
        else:
            mw, mh = 8, 8
        expr = "*".join(terms + ([spatial] if spatial else []))
        out += [
            "split[__w0][__w1]",
            "[__w1]alphaextract[__w2]",
            f";color=c=white:s={mw}x{mh}:r={_num(self.fps)}:d={_num(mdur)},format=gray,"
            f"geq=lum='255*({expr})',scale={w}:{h}:flags=bilinear[__w3]",
            "[__w2][__w3]blend=all_mode=multiply[__w4]",
            "[__w0][__w4]alphamerge",
        ]
        return out

    # ------------------------------------------------------------------ texte
    def _text_filters(self, c: dict, D: float, skip: float) -> list[str]:
        t = c.get("text") or {}
        k = self.k
        W, H = self.W, self.H
        content = str(t.get("content", ""))
        anim = t.get("anim", "none")
        ad = max(0.05, float(t.get("animDuration", 0.5)))
        size = max(4, int(float(t.get("size", 72)) * k))
        font = ffmpeg.escape_filter_path(config.font_path(t.get("font", "Segoe UI"), bool(t.get("bold"))))
        align = {"left": "L", "right": "R"}.get(t.get("align", "center"), "C")
        pad = int(size * 0.35)
        # Le texte est dessiné sur un calque transparent plein cadre, centré sur son point d'ancrage (x, y).
        if anim == "pop" and skip < ad:
            p = f"min(1,(t+{_num(skip)})/{_num(ad)})"
            back = f"(1+2.70158*pow({p}-1,3)+1.70158*pow({p}-1,2))"
            fsize = f"'max(1,{size}*(0.3+0.7*{back}))'"
        else:
            fsize = str(size)
        common = [f"fontfile={font}", f"fontsize={fsize}", f"fontcolor={_hex_color(t.get('color', '#ffffff'))}",
                  f"line_spacing={int(size * (float(t.get('lineSpacing', 1.15)) - 1))}", f"text_align={align}",
                  f"x={_num(float(t.get('x', 0.5)))}*w-text_w/2", f"y={_num(float(t.get('y', 0.5)))}*h-text_h/2"]
        if float(t.get("stroke", 0)) > 0:
            common += [f"borderw={max(1, int(float(t['stroke']) * k))}", f"bordercolor={_hex_color(t.get('strokeColor', '#000000'))}"]
        if t.get("shadow"):
            common += [f"shadowx={max(1, int(4 * k))}", f"shadowy={max(1, int(4 * k))}", "shadowcolor=0x000000@0.55"]
        if t.get("bg"):
            common += ["box=1", f"boxcolor={_hex_color(t['bg'], float(t.get('bgOpacity', 0.6)))}", f"boxborderw={pad}"]

        def textfile(s: str) -> str:
            f = self.tmpdir / f"txt_{self._label('t')}.txt"
            f.write_text(s, "utf-8")
            return ffmpeg.escape_filter_path(str(f))

        chain = [f"color=c=black@0.0:s={W}x{H}:r={_num(self.fps)}:d={_num(D)}", "format=rgba"]
        if anim == "typewriter" and content:
            n = len(content)
            steps = min(n, 40)
            dt = ad * max(1.0, n / 12) / steps
            for i in range(1, steps + 1):
                cut = round(n * i / steps)
                t0, t1 = (i - 1) * dt - skip, i * dt - skip
                if i == steps:
                    en = f"gte(t,{_num(t0)})"
                else:
                    if t1 <= 0:
                        continue
                    en = f"between(t,{_num(t0)},{_num(t1)})"
                chain.append("drawtext=" + ":".join(common + [f"textfile={textfile(content[:cut])}", f"enable='{en}'"]))
        else:
            chain.append("drawtext=" + ":".join(common + [f"textfile={textfile(content)}"]))
        if t.get("glow"):
            chain += ["split[__g0][__g1]", "[__g1]gblur=sigma=14[__g2]", "[__g2][__g0]overlay"]
        return chain

    # ------------------------------------------------------------------ audio
    def _audio_clip(self, c: dict, track: dict) -> None:
        if c["type"] not in ("video", "audio") or c.get("muted"):
            return
        media = self.p["media"].get(c.get("mediaId") or "")
        if not media or not media.get("hasAudio"):
            return
        win = self._window(c)
        if not win:
            return
        vs, ve, ovs, ove, skip = win
        D = ve - vs
        speed = max(0.05, float(c.get("speed") or 1.0))
        vol = float(c.get("volume", 1.0)) * float(track.get("volume", 1.0))
        idx = self._input(["-ss", _num(c["in"] + skip * speed), "-t", _num(D * speed + 0.5), "-i", media["path"]])
        L = f"(t+{_num(skip)})"
        chain = ["aformat=sample_rates=48000:channel_layouts=stereo",
                 f"atrim=duration={_num(D * speed)}", "asetpts=PTS-STARTPTS", *atempo_chain(speed)]
        vkf = (c.get("keyframes") or {}).get("volume") or []
        if len(vkf) >= 2:
            chain.append(f"volume='{_num(float(track.get('volume', 1.0)))}*max(0,{keyframe_expr(vkf, L)})':eval=frame")
        elif abs(vol - 1.0) > 1e-3:
            chain.append(f"volume={_num(vol)}")
        fx = c.get("audioFx") or []
        if "denoise" in fx:
            chain.append("afftdn=nf=-25:tn=1")
        if "voice" in fx:
            chain += ["highpass=f=80", "lowpass=f=13000",
                      "acompressor=threshold=0.08:ratio=3:attack=5:release=80:makeup=2",
                      "equalizer=f=3000:t=q:w=1.2:g=2.5"]
        if "bass" in fx:
            chain.append("bass=g=5:f=110")
        afi, afo = float(c.get("audioFadeIn") or 0), float(c.get("audioFadeOut") or 0)
        if afi > 0 and skip < afi:
            chain.append(f"afade=t=in:st=0:d={_num(afi - skip)}")
        if afo > 0:
            st = c["duration"] - afo - skip
            if st >= 0:
                chain.append(f"afade=t=out:st={_num(st)}:d={_num(afo)}")
            else:
                chain.append(f"afade=t=out:st=0:d={_num(max(0.01, afo + st))}")
        delay = int(round(ovs * 1000))
        if delay > 0:
            chain.append(f"adelay={delay}:all=1")
        lbl = self._label("a")
        self.chains.append(f"[{idx}:a]" + ",".join(chain) + f"[{lbl}]")
        self.audio_labels.append(lbl)


# ---------------------------------------------------------------------- encodage

def encoder_args(opts: dict, has_video: bool) -> tuple[list[str], list[str]]:
    container = opts.get("container", "mp4")
    vcodec = opts.get("vcodec", "h264")
    quality = opts.get("quality", "high")
    crf = int(opts.get("crf") or QUALITY_CRF.get(quality, 18))
    preset = opts.get("preset", "medium")
    abr = int(opts.get("abitrate") or 192)
    v: list[str] = []
    a: list[str] = []
    if has_video:
        if vcodec == "h264":
            v = ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-profile:v", "high"]
        elif vcodec == "h264_nvenc":
            v = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(crf + 1), "-b:v", "0", "-pix_fmt", "yuv420p"]
        elif vcodec == "h265":
            v = ["-c:v", "libx265", "-preset", preset, "-crf", str(crf + 4), "-pix_fmt", "yuv420p", "-tag:v", "hvc1"]
        elif vcodec == "prores":
            v = ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le", "-vendor", "apl0"]
        elif vcodec == "vp9":
            v = ["-c:v", "libvpx-vp9", "-crf", str(crf + 12), "-b:v", "0", "-row-mt", "1", "-deadline", "good",
                 "-cpu-used", "3", "-pix_fmt", "yuv420p"]
        elif vcodec == "gif":
            v = ["-loop", "0"]
    if container in ("mp4", "mov", "mkv"):
        if vcodec == "prores" or container == "mov" and quality == "max":
            a = ["-c:a", "pcm_s16le"]
        else:
            a = ["-c:a", "aac", "-b:a", f"{abr}k"]
    elif container == "webm":
        a = ["-c:a", "libopus", "-b:a", f"{min(abr, 256)}k"]
    elif container == "mp3":
        a = ["-c:a", "libmp3lame", "-b:a", f"{abr}k"]
    elif container == "wav":
        a = ["-c:a", "pcm_s16le"]
    elif container == "m4a":
        a = ["-c:a", "aac", "-b:a", f"{abr}k"]
    if container in ("mp4", "mov"):
        v += ["-movflags", "+faststart"]
    return v, a


def build_command(project: dict, opts: dict, out_path: str) -> tuple[list[str], float, GraphBuilder]:
    container = opts.get("container", "mp4")
    audio_only = container in ("mp3", "wav", "m4a") or opts.get("vcodec") == "none"
    gif = container == "gif"
    gb = GraphBuilder(project, {**opts, "video": not audio_only, "audio": not gif})
    in_args, graph, vlabel, alabel = gb.build()
    tail = []
    if vlabel:
        final = [f"scale={gb.ow}:{gb.oh}:force_original_aspect_ratio=decrease:flags=lanczos",
                 f"pad={gb.ow}:{gb.oh}:(ow-iw)/2:(oh-ih)/2:color={_hex_color(project['settings'].get('background', '#000000'))}",
                 "setsar=1"]
        if gif:
            final += ["split[gp0][gp1]", "[gp0]palettegen=stats_mode=diff[gpal]", "[gp1][gpal]paletteuse=dither=bayer:bayer_scale=4"]
            tail.append(gb._join(vlabel, final, "vout"))
        else:
            tail.append(f"[{vlabel}]" + ",".join(final) + "[vout]")
    graph = graph + (";\n" + ";\n".join(tail) if tail else "")
    gfile = gb.tmpdir / "graph.txt"
    gfile.write_text(graph, "utf-8")
    fc = ["-/filter_complex", str(gfile)] if ffmpeg_major() >= 7 else ["-filter_complex_script", str(gfile)]
    vargs, aargs = encoder_args(opts, bool(vlabel))
    maps = []
    if vlabel:
        maps += ["-map", "[vout]", "-r", _num(gb.fps)]
    if alabel:
        maps += ["-map", "[aout]", "-ar", "48000"]
    args = [*in_args, *fc, *maps, *vargs, *(aargs if alabel else []), "-t", _num(gb.T), out_path]
    return args, gb.T, gb


def export(project: dict, opts: dict, out_path: str, job=None) -> str:
    if project_duration(project) <= 0:
        raise ValueError("La timeline est vide : rien à exporter.")
    out_path = os.path.abspath(out_path)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    args, total, gb = build_command(project, opts, out_path)
    proc = ffmpeg.ProgressProcess(args, total, lambda p, info: job and job.set_progress(
        p, f"Rendu {p * 100:.0f}% — {info.get('fps', '?')} i/s, vitesse {info.get('speed', '?')}"))
    if job:
        job.on_cancel(proc.cancel)
    try:
        proc.run()
    finally:
        _cleanup(gb)
    return out_path


def snapshot(project: dict, t: float, out_path: str, width: int = 960) -> str:
    """Rend une seule image de la composition au temps t (PNG/JPG)."""
    fps = float(project["settings"]["fps"])
    total = project_duration(project)
    t = max(0.0, min(t, max(0.0, total - 1.0 / fps)))
    opts = {"start": t, "end": t + 2.0 / fps, "width": width, "audio": False}
    gb = GraphBuilder(project, {**opts, "video": True, "audio": False})
    in_args, graph, vlabel, _ = gb.build()
    gfile = gb.tmpdir / "graph.txt"
    gfile.write_text(graph, "utf-8")
    fc = ["-/filter_complex", str(gfile)] if ffmpeg_major() >= 7 else ["-filter_complex_script", str(gfile)]
    try:
        ffmpeg.run(["-y", *in_args, *fc, "-map", f"[{vlabel}]", "-frames:v", "1", "-update", "1", "-q:v", "3", out_path], timeout=180)
    finally:
        _cleanup(gb)
    return out_path


def _cleanup(gb: GraphBuilder) -> None:
    try:
        for f in gb.tmpdir.iterdir():
            f.unlink()
        gb.tmpdir.rmdir()
    except Exception:
        pass
