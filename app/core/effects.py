"""Registre des effets, transitions, animations de texte et « looks ».

Chaque effet décrit :
  * ses paramètres (pour l'inspecteur de l'interface et pour l'IA),
  * sa traduction en filtres FFmpeg (rendu final),
  * l'interface JavaScript reproduit le même effet en prévisualisation (preview.js).
Les plugins peuvent enrichir ces registres via `register_effect` / `register_transition`.
"""
from __future__ import annotations

from typing import Callable


def P(name, label, type_="range", min_=0.0, max_=1.0, step=0.01, default=0.0, options=None):
    d = {"name": name, "label": label, "type": type_, "min": min_, "max": max_, "step": step, "default": default}
    if options:
        d["options"] = options
    return d


# --------------------------------------------------------------------------- effets
# stage "color"  : filtres appliqués sur l'image (avant passage en RGBA)
# stage "alpha"  : filtres appliqués après passage en RGBA (incrustation, etc.)
EFFECTS: dict[str, dict] = {}
_FF: dict[str, Callable[[dict, dict], list[str]]] = {}


def register_effect(eid: str, name: str, category: str, params: list[dict],
                    ffmpeg: Callable[[dict, dict], list[str]], stage: str = "color",
                    description: str = "") -> None:
    EFFECTS[eid] = {"id": eid, "name": name, "category": category, "params": params,
                    "stage": stage, "description": description}
    _FF[eid] = ffmpeg


def effect_defaults(eid: str) -> dict:
    eff = EFFECTS.get(eid)
    if not eff:
        raise ValueError(f"Effet inconnu : {eid}. Disponibles : {', '.join(EFFECTS)}")
    return {p["name"]: p["default"] for p in eff["params"]}


def effect_filters(effect: dict, ctx: dict) -> list[str]:
    fn = _FF.get(effect.get("type", ""))
    if not fn or effect.get("enabled") is False:
        return []
    params = effect_defaults(effect["type"])
    params.update(effect.get("params") or {})
    return fn(params, ctx)


def _g(p, k):
    return float(p.get(k, 0))


register_effect("brightness", "Luminosité", "Couleur", [P("value", "Luminosité", min_=-1, max_=1, default=0.15)],
                lambda p, c: [f"eq=brightness={_g(p, 'value') * 0.5:.4f}"])
register_effect("contrast", "Contraste", "Couleur", [P("value", "Contraste", min_=0, max_=3, default=1.2)],
                lambda p, c: [f"eq=contrast={_g(p, 'value'):.4f}"])
register_effect("saturation", "Saturation", "Couleur", [P("value", "Saturation", min_=0, max_=3, default=1.3)],
                lambda p, c: [f"eq=saturation={_g(p, 'value'):.4f}"])
register_effect("gamma", "Gamma", "Couleur", [P("value", "Gamma", min_=0.2, max_=3, default=1.2)],
                lambda p, c: [f"eq=gamma={_g(p, 'value'):.4f}"])
register_effect("hue", "Teinte", "Couleur", [P("value", "Rotation (°)", min_=-180, max_=180, step=1, default=30)],
                lambda p, c: [f"hue=h={_g(p, 'value'):.2f}"])
register_effect("temperature", "Température", "Couleur", [P("value", "Froid ↔ Chaud", min_=-1, max_=1, default=0.3)],
                lambda p, c: [f"colorbalance=rs={_g(p, 'value') * 0.25:.3f}:gs={_g(p, 'value') * 0.05:.3f}"
                              f":bs={-_g(p, 'value') * 0.25:.3f}:rm={_g(p, 'value') * 0.15:.3f}:bm={-_g(p, 'value') * 0.15:.3f}"])
register_effect("grayscale", "Noir & blanc", "Couleur", [P("amount", "Intensité", default=1)],
                lambda p, c: [f"hue=s={max(0.0, 1 - _g(p, 'amount')):.3f}"])


def _sepia(p, c):
    a = _g(p, "amount")
    m = [[0.393, 0.769, 0.189], [0.349, 0.686, 0.168], [0.272, 0.534, 0.131]]
    vals = []
    for i, row in enumerate(m):
        for j, v in enumerate(row):
            ident = 1.0 if i == j else 0.0
            vals.append(ident + (v - ident) * a)
    keys = ["rr", "rg", "rb", "gr", "gg", "gb", "br", "bg", "bb"]
    return ["colorchannelmixer=" + ":".join(f"{k}={v:.4f}" for k, v in zip(keys, vals))]


register_effect("sepia", "Sépia", "Couleur", [P("amount", "Intensité", default=1)], _sepia)
register_effect("invert", "Négatif", "Couleur", [], lambda p, c: ["negate"])
register_effect("blur", "Flou", "Flou & netteté", [P("radius", "Rayon (px)", min_=0, max_=60, step=0.5, default=8)],
                lambda p, c: [f"gblur=sigma={max(0.01, _g(p, 'radius') * 0.5):.3f}"] if _g(p, "radius") > 0 else [])
register_effect("sharpen", "Netteté", "Flou & netteté", [P("amount", "Intensité", min_=0, max_=3, default=1)],
                lambda p, c: [f"unsharp=5:5:{_g(p, 'amount'):.3f}:5:5:0"])
register_effect("vignette", "Vignettage", "Stylisation", [P("amount", "Intensité", default=0.6)],
                lambda p, c: [f"vignette=angle={0.2 + _g(p, 'amount') * 0.9:.3f}"])
register_effect("grain", "Grain film", "Stylisation", [P("amount", "Intensité", min_=0, max_=60, step=1, default=18)],
                lambda p, c: [f"noise=alls={int(_g(p, 'amount'))}:allf=t"])
register_effect("pixelate", "Pixellisation", "Stylisation", [P("size", "Taille", min_=2, max_=64, step=1, default=16)],
                lambda p, c: [f"scale=trunc(iw/{int(_g(p, 'size'))}/2)*2:trunc(ih/{int(_g(p, 'size'))}/2)*2",
                              f"scale=iw*{int(_g(p, 'size'))}:ih*{int(_g(p, 'size'))}:flags=neighbor"])
register_effect("glow", "Lueur", "Stylisation", [P("amount", "Intensité", default=0.5), P("radius", "Rayon", min_=1, max_=60, step=1, default=20)],
                lambda p, c: ["format=gbrp", "split[__g0][__g1]", f"[__g1]gblur=sigma={_g(p, 'radius'):.1f}[__g2]",
                              f"[__g0][__g2]blend=all_mode=screen:all_opacity={_g(p, 'amount'):.3f}"])
register_effect("hflip", "Miroir horizontal", "Transformation", [], lambda p, c: ["hflip"])
register_effect("vflip", "Miroir vertical", "Transformation", [], lambda p, c: ["vflip"])


def _hex_to_ff(color: str) -> str:
    color = (color or "#00ff00").lstrip("#")
    return "0x" + color[:6].upper()


register_effect("chromakey", "Incrustation (fond vert)", "Incrustation",
                [P("color", "Couleur", "color", default="#00ff00"),
                 P("similarity", "Tolérance", min_=0.01, max_=1, default=0.3),
                 P("blend", "Adoucissement", min_=0, max_=1, default=0.08)],
                lambda p, c: [f"colorkey=color={_hex_to_ff(p.get('color'))}:similarity={_g(p, 'similarity'):.3f}:blend={_g(p, 'blend'):.3f}"],
                stage="alpha")

# --------------------------------------------------------------------------- looks
LOOKS = {
    "cinematic": {"name": "Cinéma", "effects": [("contrast", {"value": 1.15}), ("saturation", {"value": 0.85}),
                                                 ("temperature", {"value": -0.2}), ("vignette", {"amount": 0.5})]},
    "warm": {"name": "Chaleureux", "effects": [("temperature", {"value": 0.45}), ("saturation", {"value": 1.15})]},
    "cold": {"name": "Glacial", "effects": [("temperature", {"value": -0.5}), ("contrast", {"value": 1.1})]},
    "vintage": {"name": "Vintage", "effects": [("sepia", {"amount": 0.45}), ("grain", {"amount": 14}),
                                               ("vignette", {"amount": 0.65}), ("contrast", {"value": 0.9})]},
    "noir": {"name": "Film noir", "effects": [("grayscale", {"amount": 1}), ("contrast", {"value": 1.45}),
                                              ("vignette", {"amount": 0.7})]},
    "vivid": {"name": "Éclatant", "effects": [("saturation", {"value": 1.6}), ("contrast", {"value": 1.15})]},
    "dream": {"name": "Rêve", "effects": [("glow", {"amount": 0.45, "radius": 25}), ("brightness", {"value": 0.08}),
                                          ("saturation", {"value": 1.1})]},
    "cyber": {"name": "Cyberpunk", "effects": [("hue", {"value": -25}), ("saturation", {"value": 1.5}),
                                               ("contrast", {"value": 1.25}), ("glow", {"amount": 0.3, "radius": 18})]},
}

# --------------------------------------------------------------------------- transitions
TRANSITIONS = {
    "fade": "Fondu enchaîné",
    "slideleft": "Glissement ←",
    "slideright": "Glissement →",
    "slideup": "Glissement ↑",
    "slidedown": "Glissement ↓",
    "wipeleft": "Volet ←",
    "wiperight": "Volet →",
    "wipeup": "Volet ↑",
    "wipedown": "Volet ↓",
    "zoomin": "Zoom avant",
    "circle": "Cercle",
}

TEXT_ANIMATIONS = {
    "none": "Aucune",
    "fade": "Fondu",
    "slideup": "Montée",
    "slidedown": "Descente",
    "pop": "Pop",
    "typewriter": "Machine à écrire",
}

TEXT_PRESETS = {
    "title": {"name": "Titre", "text": {"content": "Mon titre", "size": 120, "bold": True, "color": "#ffffff",
                                         "stroke": 0, "shadow": True, "y": 0.5, "anim": "pop"}},
    "subtitle": {"name": "Sous-titre", "text": {"content": "Sous-titre", "size": 54, "bold": False, "color": "#ffffff",
                                                 "stroke": 3, "strokeColor": "#000000", "y": 0.86, "anim": "fade"}},
    "lowerthird": {"name": "Bandeau (lower third)", "text": {"content": "Prénom Nom\nFonction", "size": 46, "bold": True,
                                                               "color": "#ffffff", "bg": "#7c5cff", "bgOpacity": 0.85,
                                                               "x": 0.24, "y": 0.8, "align": "left", "anim": "slideup"}},
    "caption": {"name": "Légende sociale", "text": {"content": "INCROYABLE !", "font": "Impact", "size": 96, "bold": True,
                                                     "color": "#ffe14d", "stroke": 6, "strokeColor": "#000000",
                                                     "y": 0.7, "anim": "pop"}},
    "credits": {"name": "Générique", "text": {"content": "Réalisation\nVOTRE NOM\n\nMusique\nARTISTE", "size": 48,
                                               "color": "#ffffff", "y": 0.5, "anim": "fade"}},
    "neon": {"name": "Néon", "text": {"content": "NÉON", "font": "Bahnschrift", "size": 140, "bold": True,
                                       "color": "#ff4df0", "glow": True, "y": 0.5, "anim": "fade"}},
}

DEFAULT_TEXT = {
    "content": "Texte", "font": "Segoe UI", "size": 72, "bold": True, "italic": False, "color": "#ffffff",
    "stroke": 0, "strokeColor": "#000000", "shadow": True, "bg": "", "bgOpacity": 0.6, "align": "center",
    "x": 0.5, "y": 0.5, "anim": "fade", "animDuration": 0.5, "glow": False, "lineSpacing": 1.15,
}


def catalog() -> dict:
    """Catalogue envoyé à l'interface et décrit à l'IA."""
    return {
        "effects": list(EFFECTS.values()),
        "looks": {k: {"name": v["name"], "effects": [e for e, _ in v["effects"]]} for k, v in LOOKS.items()},
        "transitions": TRANSITIONS,
        "textAnimations": TEXT_ANIMATIONS,
        "textPresets": {k: v["name"] for k, v in TEXT_PRESETS.items()},
        "fonts": [
            "Segoe UI", "Arial", "Impact", "Georgia", "Verdana", "Times New Roman", "Courier New",
            "Comic Sans MS", "Trebuchet MS", "Bahnschrift", "Consolas", "Tahoma",
        ],
    }
