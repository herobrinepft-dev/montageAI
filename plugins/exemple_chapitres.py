"""Exemple de plugin MontageAI : chapitres automatiques + effet « flash ».

Copiez ce fichier pour créer vos propres fonctions : elles apparaissent automatiquement
dans l'API, et Claude peut les appeler via l'outil MCP `run_operation`.
"""

PLUGIN_NAME = "Chapitres automatiques"


def register(api):
    from app.core.project import clip_end

    @api.op(mutating=True, category="plugins")
    def auto_chapters(ed, min_gap: float = 8.0) -> dict:
        """Ajoute un marqueur de chapitre au début de chaque nouveau plan (écart minimal min_gap secondes)."""
        starts = sorted({round(c["start"], 2) for c in ed.project["clips"].values() if c["type"] in ("video", "image")})
        last = -1e9
        n = 0
        for t in starts:
            if t - last >= min_gap:
                api.Editor.add_marker(ed, t, f"Chapitre {n + 1}", "#3bceac")
                last = t
                n += 1
        return {"chapters": n}

    api.register_effect(
        "flash", "Flash blanc", "Stylisation",
        [{"name": "amount", "label": "Intensité", "type": "range", "min": 0, "max": 1, "step": 0.01, "default": 0.6}],
        lambda p, c: [f"eq=brightness={float(p.get('amount', 0.6)) * 0.6:.3f}:contrast={1 - float(p.get('amount', 0.6)) * 0.3:.3f}"],
        description="Surexposition stylisée (exemple de plugin).",
    )
