"""Script exécuté DANS Blender (blender -b -P blender_scene.py -- spec.json dossier_sortie).

Construit une scène 3D à partir d'une description JSON (ou exécute un script bpy fourni par l'IA),
enregistre le fichier .blend puis rend l'animation en PNG RGBA (une image par frame).

Description (toutes les clés sont facultatives) :
{
  "duration": 5, "fps": 30, "width": 1920, "height": 1080,
  "engine": "eevee|cycles|workbench", "samples": 32, "transparent": true,
  "world": {"color": "#101018", "strength": 1.0},
  "camera": {"position": [0,-8,3], "target": [0,0,0], "lens": 50, "orbit": 30 (°/s), "dof": false},
  "lights": [{"type": "sun|point|area|spot", "position": [x,y,z], "rotation": [°], "energy": 3, "color": "#fff", "size": 1}],
  "objects": [{
     "name": "Logo", "type": "cube|sphere|icosphere|cylinder|cone|torus|plane|monkey|text|model",
     "text": "TITRE", "font": "C:/Windows/Fonts/impact.ttf", "extrude": 0.15, "bevel": 0.02, "size": 1,
     "path": "C:/modele.glb", "position": [0,0,0], "rotation": [0,0,0], "scale": 1 | [x,y,z],
     "material": {"color": "#7c5cff", "metallic": 0.3, "roughness": 0.4, "emission": 0, "emission_color": "#fff",
                  "transmission": 0, "alpha": 1},
     "smooth": true, "subdivision": 0,
     "animation": {"spin": [0,0,90], "bounce": 0.5, "float": 0.2, "appear": 0.8, "orbit": 0},
     "keyframes": [{"time": 0, "position": [...], "rotation": [...], "scale": ...}]
  }],
  "script": "code Python bpy (optionnel, exécuté après la construction)"
}
"""
import json
import math
import os
import sys

import bpy  # type: ignore

argv = sys.argv[sys.argv.index("--") + 1:]
SPEC = json.load(open(argv[0], encoding="utf-8"))
OUT = argv[1]
os.makedirs(OUT, exist_ok=True)


def log(*a):
    print("MVLOG", *a, flush=True)


def hex_rgba(h, a=1.0):
    h = (h or "#ffffff").lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    # sRGB -> linéaire
    lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return (lin(r), lin(g), lin(b), a)


def vec3(v, d=(0, 0, 0)):
    if v is None:
        return tuple(d)
    if isinstance(v, (int, float)):
        return (float(v),) * 3
    return tuple(float(x) for x in (list(v) + [0, 0, 0])[:3])


# ----------------------------------------------------------------------------- scène vierge
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
fps = float(SPEC.get("fps", 30))
dur = float(SPEC.get("duration", 5))
scene.render.fps = int(round(fps))
scene.render.fps_base = round(fps) / fps if fps else 1
scene.frame_start = 1
scene.frame_end = max(1, int(round(dur * fps)))
scene.render.resolution_x = int(SPEC.get("width", 1920))
scene.render.resolution_y = int(SPEC.get("height", 1080))
scene.render.resolution_percentage = 100
scene.render.film_transparent = bool(SPEC.get("transparent", True))
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.filepath = os.path.join(OUT, "frame_")
bpy.context.preferences.edit.keyframe_new_interpolation_type = "BEZIER"

engine = (SPEC.get("engine") or "eevee").lower()
samples = int(SPEC.get("samples", 32))
if engine == "cycles":
    scene.render.engine = "CYCLES"
    try:
        scene.cycles.samples = samples
        scene.cycles.use_denoising = True
    except Exception:
        pass
elif engine == "workbench":
    scene.render.engine = "BLENDER_WORKBENCH"
else:
    for name in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = name
            break
        except TypeError:
            continue
    try:
        scene.eevee.taa_render_samples = samples
    except Exception:
        pass
try:
    scene.view_settings.view_transform = SPEC.get("view_transform", "Standard")
except Exception:
    pass

# monde
world = bpy.data.worlds.new("Monde")
scene.world = world
wspec = SPEC.get("world") or {}
try:
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = hex_rgba(wspec.get("color", "#0c0c14"))
    bg.inputs[1].default_value = float(wspec.get("strength", 1.0))
except Exception:
    world.color = hex_rgba(wspec.get("color", "#0c0c14"))[:3]


# ----------------------------------------------------------------------------- matériaux
def make_material(spec, name):
    spec = spec or {}
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
    except Exception:
        pass
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree else None

    def setin(names, value):
        if not bsdf:
            return
        for n in names:
            if n in bsdf.inputs:
                try:
                    bsdf.inputs[n].default_value = value
                    return
                except Exception:
                    pass

    col = hex_rgba(spec.get("color", "#7c5cff"), float(spec.get("alpha", 1)))
    setin(["Base Color"], col)
    setin(["Metallic"], float(spec.get("metallic", 0.2)))
    setin(["Roughness"], float(spec.get("roughness", 0.4)))
    if spec.get("emission"):
        setin(["Emission Color", "Emission"], hex_rgba(spec.get("emission_color", spec.get("color", "#ffffff"))))
        setin(["Emission Strength"], float(spec["emission"]))
    if spec.get("transmission"):
        setin(["Transmission Weight", "Transmission"], float(spec["transmission"]))
    if float(spec.get("alpha", 1)) < 1:
        setin(["Alpha"], float(spec["alpha"]))
    mat.diffuse_color = col
    return mat


# ----------------------------------------------------------------------------- objets
def add_object(o, index):
    t = (o.get("type") or o.get("shape") or "cube").lower()
    size = float(o.get("size", 1))
    loc = vec3(o.get("position"))
    if t == "cube":
        bpy.ops.mesh.primitive_cube_add(size=size, location=loc)
    elif t in ("sphere", "uvsphere"):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=size * 0.6, segments=64, ring_count=32, location=loc)
    elif t == "icosphere":
        bpy.ops.mesh.primitive_ico_sphere_add(radius=size * 0.65, subdivisions=int(o.get("detail", 1)), location=loc)
    elif t == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(radius=size * 0.5, depth=size * 1.2, vertices=64, location=loc)
    elif t == "cone":
        bpy.ops.mesh.primitive_cone_add(radius1=size * 0.55, depth=size * 1.2, vertices=64, location=loc)
    elif t in ("torus", "ring"):
        minor = 0.06 if t == "ring" else 0.2
        bpy.ops.mesh.primitive_torus_add(major_radius=size * 0.55, minor_radius=size * minor, major_segments=96,
                                         minor_segments=32, location=loc)
    elif t == "plane":
        bpy.ops.mesh.primitive_plane_add(size=size * 2, location=loc)
    elif t in ("monkey", "suzanne"):
        bpy.ops.mesh.primitive_monkey_add(size=size, location=loc)
    elif t == "text":
        bpy.ops.object.text_add(location=loc)
        obj = bpy.context.active_object
        obj.data.body = str(o.get("text", "TEXTE"))
        obj.data.align_x = "CENTER"
        obj.data.align_y = "CENTER"
        obj.data.size = size
        obj.data.extrude = float(o.get("extrude", 0.15)) * size
        obj.data.bevel_depth = float(o.get("bevel", 0.02)) * size
        obj.data.bevel_resolution = 3
        font = o.get("font")
        if font and os.path.exists(font):
            try:
                obj.data.font = bpy.data.fonts.load(font)
            except Exception:
                pass
        if "rotation" not in o:
            o["rotation"] = [90, 0, 0]      # face à la caméra par défaut (axe -Y)
    elif t == "model":
        path = o.get("path", "")
        ext = os.path.splitext(path)[1].lower()
        before = set(bpy.data.objects)
        if ext == ".obj":
            bpy.ops.wm.obj_import(filepath=path)
        elif ext == ".stl":
            bpy.ops.wm.stl_import(filepath=path)
        elif ext == ".ply":
            bpy.ops.wm.ply_import(filepath=path)
        elif ext in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=path)
        elif ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=path)
        elif ext == ".blend":
            with bpy.data.libraries.load(path) as (src, dst):
                dst.objects = src.objects
            for ob in dst.objects:
                if ob is not None:
                    scene.collection.objects.link(ob)
        else:
            raise ValueError(f"Format de modèle non pris en charge : {ext}")
        new = [ob for ob in bpy.data.objects if ob not in before]
        root = bpy.data.objects.new(o.get("name", f"Modele_{index}"), None)
        scene.collection.objects.link(root)
        meshes = [ob for ob in new if ob.type == "MESH"]
        # normalisation : centre et taille ~ size
        import mathutils  # type: ignore
        bpy.context.view_layer.update()
        pts = [ob.matrix_world @ mathutils.Vector(c) for ob in meshes for c in ob.bound_box]
        if pts:
            mn = mathutils.Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
            mx = mathutils.Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
            center, ext_ = (mn + mx) / 2, max((mx - mn).length, 1e-6)
            for ob in new:
                if ob.parent is None:
                    ob.location -= center
                    ob.parent = root
            root.scale = (size * 2 / ext_,) * 3
        root.location = loc
        apply_transform_anim(root, o)
        return root
    else:
        raise ValueError(f"Type d'objet inconnu : {t}")
    obj = bpy.context.active_object
    obj.name = o.get("name", f"{t}_{index}")
    if obj.type == "MESH":
        if o.get("smooth", t not in ("cube", "plane", "icosphere")):
            for p in obj.data.polygons:
                p.use_smooth = True
        sub = int(o.get("subdivision", 0))
        if sub > 0:
            m = obj.modifiers.new("Subdivision", "SUBSURF")
            m.levels = m.render_levels = sub
        if o.get("bevel_edges"):
            m = obj.modifiers.new("Biseau", "BEVEL")
            m.width = float(o["bevel_edges"])
            m.segments = 3
    obj.data.materials.append(make_material(o.get("material") or {"color": o.get("color", "#7c5cff"),
                                                                    "metallic": o.get("metallic", 0.2)},
                                            f"Mat_{obj.name}"))
    apply_transform_anim(obj, o)
    return obj


def apply_transform_anim(obj, o):
    rot = vec3(o.get("rotation"))
    obj.rotation_euler = tuple(math.radians(a) for a in rot)
    sc = o.get("scale", 1)
    obj.scale = vec3(sc, (1, 1, 1)) if not isinstance(sc, (int, float)) else (float(sc),) * 3
    base_loc, base_rot, base_scale = tuple(obj.location), tuple(obj.rotation_euler), tuple(obj.scale)
    end = scene.frame_end
    anim = o.get("animation") or {}
    prefs = bpy.context.preferences.edit
    # rotation continue (linéaire)
    spin = vec3(anim.get("spin")) if anim.get("spin") else None
    if spin and any(spin):
        prefs.keyframe_new_interpolation_type = "LINEAR"
        obj.rotation_euler = base_rot
        obj.keyframe_insert("rotation_euler", frame=1)
        obj.rotation_euler = tuple(base_rot[i] + math.radians(spin[i]) * dur for i in range(3))
        obj.keyframe_insert("rotation_euler", frame=end)
        obj.rotation_euler = base_rot
        prefs.keyframe_new_interpolation_type = "BEZIER"
    # apparition élastique
    if anim.get("appear"):
        d = max(1, int(float(anim["appear"]) * fps))
        obj.scale = (0.001,) * 3
        obj.keyframe_insert("scale", frame=1)
        obj.scale = tuple(s * 1.12 for s in base_scale)
        obj.keyframe_insert("scale", frame=1 + int(d * 0.7))
        obj.scale = base_scale
        obj.keyframe_insert("scale", frame=1 + d)
    # rebond / flottement (keyframes échantillonnées)
    if anim.get("bounce") or anim.get("float"):
        step = max(1, int(fps / 6))
        for f in range(1, end + 1, step):
            t = (f - 1) / fps
            z = base_loc[2]
            if anim.get("bounce"):
                z += abs(math.sin(t * math.pi * 1.6)) * float(anim["bounce"])
            if anim.get("float"):
                z += math.sin(t * 2.1 + base_loc[0]) * float(anim["float"])
            obj.location = (base_loc[0], base_loc[1], z)
            obj.keyframe_insert("location", frame=f)
        obj.location = base_loc
    # keyframes explicites
    for k in o.get("keyframes") or []:
        f = 1 + int(round(float(k.get("time", 0)) * fps))
        if "position" in k:
            obj.location = vec3(k["position"])
            obj.keyframe_insert("location", frame=f)
        if "rotation" in k:
            obj.rotation_euler = tuple(math.radians(a) for a in vec3(k["rotation"]))
            obj.keyframe_insert("rotation_euler", frame=f)
        if "scale" in k:
            obj.scale = vec3(k["scale"], (1, 1, 1))
            obj.keyframe_insert("scale", frame=f)


for i, o in enumerate(SPEC.get("objects") or []):
    try:
        add_object(o, i)
    except Exception as e:  # noqa: BLE001
        log(f"Objet {i} ignoré : {e}")

# ----------------------------------------------------------------------------- script IA facultatif
if SPEC.get("script"):
    log("Exécution du script de l'IA")
    ns = {"bpy": bpy, "math": math, "scene": scene, "hex_rgba": hex_rgba, "make_material": make_material,
          "add_object": add_object, "fps": fps, "duration": dur, "frame_end": scene.frame_end}
    exec(compile(SPEC["script"], "script_ia.py", "exec"), ns)

# ----------------------------------------------------------------------------- lumières
has_lights = any(ob.type == "LIGHT" for ob in scene.objects)
lights = SPEC.get("lights") or ([] if has_lights else [
    {"type": "area", "position": [4, -4, 5], "energy": 900, "size": 4},
    {"type": "area", "position": [-5, -2, 3], "energy": 350, "size": 5, "color": "#9db8ff"},
    {"type": "point", "position": [0, 5, 4], "energy": 600, "color": "#ffd9b0"},
])
for i, L in enumerate(lights):
    ltype = (L.get("type") or "point").upper()
    data = bpy.data.lights.new(f"Lumiere_{i}", type=ltype if ltype in ("SUN", "POINT", "AREA", "SPOT") else "POINT")
    data.energy = float(L.get("energy", 3 if ltype == "SUN" else 600))
    data.color = hex_rgba(L.get("color", "#ffffff"))[:3]
    if ltype == "AREA":
        data.size = float(L.get("size", 2))
    lo = bpy.data.objects.new(f"Lumiere_{i}", data)
    scene.collection.objects.link(lo)
    lo.location = vec3(L.get("position"), (4, -4, 5))
    if L.get("rotation"):
        lo.rotation_euler = tuple(math.radians(a) for a in vec3(L["rotation"]))
    else:   # oriente vers l'origine
        c = lo.constraints.new("TRACK_TO")
        tgt = bpy.data.objects.new(f"Cible_lumiere_{i}", None)
        scene.collection.objects.link(tgt)
        c.target = tgt
        c.track_axis = "TRACK_NEGATIVE_Z"
        c.up_axis = "UP_Y"

# ----------------------------------------------------------------------------- caméra
cs = SPEC.get("camera") or {}
SCRIPT_CAMERA = scene.camera is not None
cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = float(cs.get("lens", 50))
cam = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam)
if SCRIPT_CAMERA:
    cs = {"position": [0, -8, 3]}      # caméra du script conservée ; la nôtre reste inactive
else:
    scene.camera = cam
target = bpy.data.objects.new("Cible_camera", None)
scene.collection.objects.link(target)
target.location = vec3(cs.get("target"))
pos = vec3(cs.get("position"), (0, -8, 3))
if "position" not in cs:
    # cadrage automatique : englobe tous les objets visibles (image 1)
    import mathutils  # type: ignore
    scene.frame_set(scene.frame_end if any((o.get("animation") or {}).get("appear") for o in SPEC.get("objects") or []) else 1)
    bpy.context.view_layer.update()
    pts = [ob.matrix_world @ mathutils.Vector(c) for ob in scene.objects
           if ob.type in ("MESH", "CURVE", "FONT", "SURFACE", "META") for c in ob.bound_box]
    scene.frame_set(1)
    if pts:
        mn = mathutils.Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = mathutils.Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        center = (mn + mx) / 2
        radius = max((mx - mn).length / 2, 0.5)
        aspect = scene.render.resolution_x / scene.render.resolution_y
        half_v = math.atan(18 / cam_data.lens / max(aspect, 1.0))
        half_h = math.atan(18 / cam_data.lens * min(aspect, 1.0)) if aspect < 1 else math.atan(18 / cam_data.lens)
        dist = radius / math.sin(min(half_v, half_h)) * float(cs.get("margin", 0.9))
        if "target" not in cs:
            target.location = center
        pos = (target.location.x, target.location.y - dist * 0.94, target.location.z + dist * 0.34)
pivot = bpy.data.objects.new("Pivot_camera", None)
scene.collection.objects.link(pivot)
pivot.location = target.location
cam.parent = pivot
cam.location = tuple(pos[i] - target.location[i] for i in range(3))
tc = cam.constraints.new("TRACK_TO")
tc.target = target
tc.track_axis = "TRACK_NEGATIVE_Z"
tc.up_axis = "UP_Y"
if cs.get("dof"):
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = target
    cam_data.dof.aperture_fstop = float(cs.get("fstop", 2.8))
if cs.get("orbit"):
    prefs = bpy.context.preferences.edit
    prefs.keyframe_new_interpolation_type = "LINEAR"
    pivot.rotation_euler = (0, 0, 0)
    pivot.keyframe_insert("rotation_euler", frame=1)
    pivot.rotation_euler = (0, 0, math.radians(float(cs["orbit"]) * dur))
    pivot.keyframe_insert("rotation_euler", frame=scene.frame_end)
    prefs.keyframe_new_interpolation_type = "BEZIER"

# ----------------------------------------------------------------------------- sauvegarde & rendu
blend = os.path.join(os.path.dirname(os.path.abspath(OUT)), "scene.blend")
try:
    bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True)
    log("BLEND", blend)
except Exception as e:  # noqa: BLE001
    log(f"Sauvegarde .blend impossible : {e}")


def _post(sc, *_):
    print(f"MVFRAME {sc.frame_current} {sc.frame_end}", flush=True)


bpy.app.handlers.render_post.append(_post)
if not SPEC.get("no_render"):
    bpy.ops.render.render(animation=True)
print("MVDONE", flush=True)
