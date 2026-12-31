"""Moteur 3D logiciel (numpy + PIL) : primitives, modèles importés (.obj/.stl/.glb via trimesh),
éclairage Blinn-Phong, caméra en orbite, animations (rotation, rebond, flottement, apparition).

Une scène est décrite en JSON — idéal pour que l'IA la compose :
{
  "duration": 5, "fps": 30, "width": 1920, "height": 1080,
  "background": null | "#101020" | {"gradient": ["#0b1030", "#3a0d5c"]},
  "camera": {"distance": 6, "height": 1.5, "fov": 45, "orbit": 20, "target": [0, 0, 0]},
  "lights": [{"direction": [-1, -1, -1], "color": "#ffffff", "intensity": 1.0}],
  "ambient": 0.25,
  "objects": [
    {"shape": "cube|sphere|torus|cylinder|cone|pyramid|plane|icosphere|torusknot|ring|model",
     "path": "C:/modele.glb", "color": "#7c5cff", "position": [0,0,0], "rotation": [0,0,0],
     "scale": 1, "spin": [0,45,0], "bounce": 0, "float": 0.2, "appear": 0.6,
     "metallic": 0.3, "wireframe": false, "smooth": true}
  ]
}
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .encode import FrameWriter, hex_rgb


# ----------------------------------------------------------------------------- primitives
def _grid_mesh(fn, nu: int, nv: int, wrap_u=True, wrap_v=False):
    us = np.linspace(0, 1, nu + (0 if wrap_u else 1), endpoint=not wrap_u)
    vs = np.linspace(0, 1, nv + (0 if wrap_v else 1), endpoint=not wrap_v)
    U, V = np.meshgrid(us, vs, indexing="ij")
    verts = fn(U, V).reshape(-1, 3)
    cu, cv = len(us), len(vs)
    faces = []
    for i in range(nu if wrap_u else nu):
        for j in range(nv if wrap_v else nv):
            i2 = (i + 1) % cu if wrap_u else i + 1
            j2 = (j + 1) % cv if wrap_v else j + 1
            if i2 >= cu or j2 >= cv:
                continue
            a, b, c, d = i * cv + j, i2 * cv + j, i2 * cv + j2, i * cv + j2
            faces += [(a, b, c), (a, c, d)]
    return verts.astype(np.float64), np.array(faces, dtype=np.int64)


def make_mesh(shape: str, path: str | None = None):
    s = shape.lower()
    if s == "cube":
        v = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * 0.5
        f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6),
             (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
        return v, np.array(f), False
    if s == "pyramid":
        v = np.array([[-.5, -.5, -.5], [.5, -.5, -.5], [.5, -.5, .5], [-.5, -.5, .5], [0, .5, 0]], float)
        f = [(0, 1, 2), (0, 2, 3), (0, 4, 1), (1, 4, 2), (2, 4, 3), (3, 4, 0)]
        return v, np.array(f), False
    if s == "plane":
        v = np.array([[-1, 0, -1], [1, 0, -1], [1, 0, 1], [-1, 0, 1]], float)
        return v, np.array([(0, 2, 1), (0, 3, 2)]), False
    if s == "sphere":
        def fn(U, V):
            th, ph = U * 2 * np.pi, V * np.pi
            return np.stack([np.sin(ph) * np.cos(th), np.cos(ph), np.sin(ph) * np.sin(th)], -1) * 0.6
        v, f = _grid_mesh(fn, 40, 22, True, False)
        return v, f, True
    if s == "icosphere":
        t = (1 + 5 ** 0.5) / 2
        v = np.array([[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
                      [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]], float)
        v /= np.linalg.norm(v, axis=1)[:, None]
        f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
             (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
             (8, 6, 7), (9, 8, 1)]
        return v * 0.65, np.array(f), False
    if s in ("torus", "ring"):
        R, r = (0.5, 0.2) if s == "torus" else (0.6, 0.06)

        def fn(U, V):
            a, b = U * 2 * np.pi, V * 2 * np.pi
            return np.stack([(R + r * np.cos(b)) * np.cos(a), r * np.sin(b), (R + r * np.cos(b)) * np.sin(a)], -1)
        v, f = _grid_mesh(fn, 48, 18, True, True)
        return v, f, True
    if s == "torusknot":
        p, q, r = 2, 3, 0.09
        n_u, n_v = 160, 12
        ts = np.linspace(0, 2 * np.pi, n_u, endpoint=False)

        def curve(t):
            rr = 0.35 * (2 + np.cos(q * t))
            return np.stack([rr * np.cos(p * t), 0.35 * np.sin(q * t), rr * np.sin(p * t)], -1) * 0.55
        c = curve(ts)
        tan = curve(ts + 1e-3) - c
        tan /= np.linalg.norm(tan, axis=1)[:, None]
        nrm = np.cross(tan, [0, 1, 0])
        nrm /= np.linalg.norm(nrm, axis=1)[:, None] + 1e-9
        bin_ = np.cross(tan, nrm)
        verts = []
        for i in range(n_u):
            for j in range(n_v):
                a = 2 * np.pi * j / n_v
                verts.append(c[i] + r * (np.cos(a) * nrm[i] + np.sin(a) * bin_[i]))
        faces = []
        for i in range(n_u):
            for j in range(n_v):
                i2, j2 = (i + 1) % n_u, (j + 1) % n_v
                a, b, cc, d = i * n_v + j, i2 * n_v + j, i2 * n_v + j2, i * n_v + j2
                faces += [(a, b, cc), (a, cc, d)]
        return np.array(verts), np.array(faces), True
    if s in ("cylinder", "cone"):
        n = 40
        top_r = 0.5 if s == "cylinder" else 0.0
        verts = []
        for i in range(n):
            a = 2 * np.pi * i / n
            verts.append([0.5 * np.cos(a), -0.6, 0.5 * np.sin(a)])
            verts.append([top_r * np.cos(a), 0.6, top_r * np.sin(a)])
        verts += [[0, -0.6, 0], [0, 0.6, 0]]
        cb, ct = 2 * n, 2 * n + 1
        faces = []
        for i in range(n):
            a0, a1 = 2 * i, 2 * ((i + 1) % n)
            faces += [(a0, a0 + 1, a1 + 1), (a0, a1 + 1, a1), (cb, a0, a1)]
            if s == "cylinder":
                faces.append((ct, a1 + 1, a0 + 1))
        return np.array(verts, float), np.array(faces), True
    if s == "model":
        import trimesh  # type: ignore
        m = trimesh.load(path, force="mesh")
        v = np.asarray(m.vertices, float)
        f = np.asarray(m.faces, np.int64)
        if len(f) > 12000:   # simplification grossière par sous-échantillonnage
            f = f[np.linspace(0, len(f) - 1, 12000).astype(int)]
        v = v - (v.min(0) + v.max(0)) / 2
        v /= max(1e-9, np.abs(v).max()) / 0.7
        return v, f, True
    raise ValueError(f"Forme inconnue : {shape}")


# ----------------------------------------------------------------------------- mathématiques
def rot_matrix(rx, ry, rz):
    rx, ry, rz = (math.radians(a) for a in (rx, ry, rz))
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def look_at(eye, target):
    f = np.asarray(target, float) - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, [0, 1, 0])
    if np.linalg.norm(r) < 1e-6:
        r = np.array([1.0, 0, 0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return np.stack([r, u, -f])   # lignes : axes caméra


def ease_out_back(p):
    p = min(1.0, max(0.0, p))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


# ----------------------------------------------------------------------------- rendu
def _background(spec, W, H):
    if not spec:
        return Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if isinstance(spec, dict) and spec.get("gradient"):
        c0, c1 = (np.array(hex_rgb(c)) for c in spec["gradient"][:2])
        y = np.linspace(0, 1, H)[:, None, None]
        arr = (c0 * (1 - y) + c1 * y).repeat(W, axis=1)
        a = np.full((H, W, 1), 255)
        return Image.fromarray(np.concatenate([arr, a], -1).astype(np.uint8), "RGBA")
    return Image.new("RGBA", (W, H), (*hex_rgb(str(spec)), 255))


def render_scene(scene: dict, job=None) -> str:
    W = int(scene.get("width", 1920))
    H = int(scene.get("height", 1080))
    fps = float(scene.get("fps", 30))
    dur = float(scene.get("duration", 5))
    ss = 2 if W * H <= 1920 * 1080 else 1          # suréchantillonnage (anticrénelage)
    cam = scene.get("camera", {})
    lights = scene.get("lights") or [{"direction": [-0.6, -1, -0.8], "color": "#ffffff", "intensity": 1.0},
                                     {"direction": [1, -0.2, 0.6], "color": "#8fb4ff", "intensity": 0.35}]
    ambient = float(scene.get("ambient", 0.22))
    objs = []
    for o in scene.get("objects", []):
        v, f, smooth = make_mesh(o.get("shape", "cube"), o.get("path"))
        objs.append({**o, "_v": v, "_f": f})
    bg = scene.get("background")
    alpha = not bg
    writer = FrameWriter(scene.get("name", "scene3d"), W, H, fps, alpha=alpha)
    n_frames = max(1, int(round(dur * fps)))
    fov = math.radians(float(cam.get("fov", 45)))
    focal = (H * ss / 2) / math.tan(fov / 2)
    Ldirs = []
    for L in lights:
        d = -np.asarray(L.get("direction", [-1, -1, -1]), float)
        Ldirs.append((d / np.linalg.norm(d), np.array(hex_rgb(L.get("color", "#ffffff"))) / 255.0,
                      float(L.get("intensity", 1.0))))
    try:
        for fi in range(n_frames):
            t = fi / fps
            ang = math.radians(float(cam.get("orbit", 0)) * t + float(cam.get("angle", 0)))
            dist = float(cam.get("distance", 6))
            target = np.asarray(cam.get("target", [0, 0, 0]), float)
            eye = target + np.array([math.sin(ang) * dist, float(cam.get("height", 1.2)), math.cos(ang) * dist])
            Rcam = look_at(eye, target)
            img = _background(bg, W * ss, H * ss)
            draw = ImageDraw.Draw(img)
            polys = []
            for o in objs:
                appear = float(o.get("appear", 0) or 0)
                sc = float(o.get("scale", 1))
                if appear > 0:
                    sc *= max(0.001, ease_out_back(t / appear))
                spin = o.get("spin", [0, 0, 0])
                rot = [float(o.get("rotation", [0, 0, 0])[k]) + float(spin[k]) * t for k in range(3)]
                pos = np.asarray(o.get("position", [0, 0, 0]), float).copy()
                if o.get("bounce"):
                    pos[1] += abs(math.sin(t * math.pi * 1.6)) * float(o["bounce"])
                if o.get("float"):
                    pos[1] += math.sin(t * 2.1 + pos[0]) * float(o["float"])
                R = rot_matrix(*rot)
                vw = (o["_v"] * sc) @ R.T + pos                        # monde
                vc = (vw - eye) @ Rcam.T                                # caméra
                z = -vc[:, 2]
                f = o["_f"]
                p0, p1, p2 = vw[f[:, 0]], vw[f[:, 1]], vw[f[:, 2]]
                n = np.cross(p1 - p0, p2 - p0)
                n /= np.linalg.norm(n, axis=1)[:, None] + 1e-12
                centers = (p0 + p1 + p2) / 3
                view = eye - centers
                view /= np.linalg.norm(view, axis=1)[:, None] + 1e-12
                convex = o.get("shape", "cube") in ("cube", "pyramid", "icosphere", "sphere", "cylinder", "cone")
                if convex:   # oriente les normales vers l'extérieur (indépendant de l'ordre des sommets)
                    out = centers - vw.mean(0)
                    n = np.where(((n * out).sum(1) < 0)[:, None], -n, n)
                facing = (n * view).sum(1)
                two_sided = not convex or o.get("wireframe")
                if two_sided:
                    n = np.where(facing[:, None] < 0, -n, n)
                    vis = np.ones(len(f), bool)
                else:
                    vis = facing > 0
                zc = z[f].min(1)
                vis &= zc > 0.05
                base = np.array(hex_rgb(o.get("color", "#7c5cff"))) / 255.0
                metallic = float(o.get("metallic", 0.3))
                shade = np.tile(base * ambient, (len(f), 1))
                for Ld, Lc, Li in Ldirs:
                    diff = np.clip((n * Ld).sum(1), 0, 1)[:, None]
                    h = Ld + view
                    h /= np.linalg.norm(h, axis=1)[:, None] + 1e-12
                    spec = np.clip((n * h).sum(1), 0, 1)[:, None] ** (12 + 60 * metallic)
                    shade += Li * (diff * base * Lc * (1 - 0.4 * metallic) + spec * Lc * (0.25 + 0.75 * metallic))
                rim = np.clip(1 - np.abs(facing), 0, 1)[:, None] ** 3 * 0.25
                shade = np.clip(shade + rim * base, 0, 1)
                px = W * ss / 2 + focal * vc[:, 0] / np.maximum(z, 1e-3)
                py = H * ss / 2 - focal * vc[:, 1] / np.maximum(z, 1e-3)
                depth = z[f].mean(1)
                col = (shade * 255).astype(int)
                for k in np.nonzero(vis)[0]:
                    idx = f[k]
                    polys.append((depth[k], [(px[i], py[i]) for i in idx], tuple(col[k]), bool(o.get("wireframe"))))
            polys.sort(key=lambda p: -p[0])
            for _d, pts, c, wire in polys:
                if wire:
                    draw.line(pts + [pts[0]], fill=(*c, 255), width=max(1, 2 * ss))
                else:
                    draw.polygon(pts, fill=(*c, 255), outline=(*c, 255))
            if ss > 1:
                img = img.resize((W, H), Image.LANCZOS)
            if scene.get("glow"):
                glow = img.filter(ImageFilter.GaussianBlur(12))
                img = Image.alpha_composite(glow, img)
            writer.write(np.asarray(img))
            if job:
                job.set_progress((fi + 1) / n_frames, f"Rendu 3D {fi + 1}/{n_frames}")
                if job.cancelled:
                    raise RuntimeError("Annulé")
        return writer.close()
    except Exception:
        writer.abort()
        raise
