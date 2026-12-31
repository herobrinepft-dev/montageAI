"""Chargeur de plugins.

Un plugin est un fichier .py placé dans `plugins/` (dossier du logiciel) ou `~/.montageai/plugins/`
qui définit une fonction `register(api)`. L'objet `api` permet :
  * api.op(...)               — déclarer une nouvelle opération (UI + MCP via `run_operation`)
  * api.register_effect(...)  — ajouter un effet vidéo (FFmpeg)
  * api.editor / api.bus      — accéder au projet et aux événements
Voir plugins/exemple_chapitres.py.
"""
from __future__ import annotations

import importlib.util
import traceback
from types import SimpleNamespace

from . import config
from .core import effects
from .core.editor import Editor, editor, op
from .core.events import bus

loaded: list[dict] = []


def load_plugins() -> list[dict]:
    api = SimpleNamespace(op=op, register_effect=effects.register_effect, register_transition=None,
                          editor=editor, Editor=Editor, bus=bus, config=config)
    for folder in (config.PLUGINS_DIR, config.USER_PLUGINS_DIR):
        if not folder.exists():
            continue
        for f in sorted(folder.glob("*.py")):
            if f.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"montageai_plugin_{f.stem}", f)
                mod = importlib.util.module_from_spec(spec)
                assert spec and spec.loader
                spec.loader.exec_module(mod)
                if hasattr(mod, "register"):
                    mod.register(api)
                loaded.append({"name": getattr(mod, "PLUGIN_NAME", f.stem), "file": str(f), "ok": True})
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                loaded.append({"name": f.stem, "file": str(f), "ok": False, "error": str(e)})
    return loaded


@op(category="plugins")
def list_plugins(ed: Editor) -> list[dict]:
    """Plugins chargés."""
    return loaded
