"""MontageAI Studio — logiciel de montage vidéo piloté par l'IA.

Lancement :
    python main.py              interface complète (Tkinter + TkWebView, fenêtre sans bordure)
    python main.py --browser    ouvre l'interface dans le navigateur (développement)
    python main.py --headless   moteur seul (pilotage par Claude via MCP, sans interface)
    python main.py projet.mvproj

Connexion de Claude (MCP) : voir README.md — serveur `mcp_server.py`.
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import APP_NAME, __version__, config  # noqa: E402
from app.core.editor import editor  # noqa: E402
from app.core.events import bus  # noqa: E402

# Enregistrement des opérations (import = déclaration des @op)
import app.ai.ops  # noqa: E402,F401
import app.generators.ops  # noqa: E402,F401
import app.integrations.ops  # noqa: E402,F401   voix off, IA locales, Blender
import app.ai.director  # noqa: E402,F401          directeur de montage IA locale
import app.motion.ops  # noqa: E402,F401           motion design (style TROISCOUPS)
import app.ai.autopilot  # noqa: E402,F401         montage automatique de A à Z
import app.ai.features  # noqa: E402,F401          recadrage, voix claire, accueil…
from app.plugins import load_plugins  # noqa: E402
from app.server import AppServer  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=APP_NAME)
    ap.add_argument("project", nargs="?", help="Projet .mvproj à ouvrir")
    ap.add_argument("--browser", action="store_true", help="Interface dans le navigateur")
    ap.add_argument("--headless", action="store_true", help="Sans interface (serveur seul)")
    args = ap.parse_args()

    if not config.FFMPEG:
        print("ATTENTION : FFmpeg est introuvable. Installez-le : winget install Gyan.FFmpeg")

    plugins = load_plugins()
    server = AppServer()
    port = server.start()
    print(f"{APP_NAME} {__version__} — serveur local sur http://127.0.0.1:{port}")
    print(f"Plugins chargés : {', '.join(p['name'] for p in plugins) or 'aucun'}")
    bus.log("app", f"{APP_NAME} {__version__} démarré (port {port})")

    if args.project:
        try:
            editor.open_project(args.project)
        except Exception as e:  # noqa: BLE001
            print("Impossible d'ouvrir le projet :", e)

    if args.headless:
        print("Mode sans interface : Claude peut piloter le logiciel via MCP. Ctrl+C pour quitter.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            server.stop()
        return

    if args.browser:
        webbrowser.open(server.ui_url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            server.stop()
        return

    from app.window import MainWindow
    try:
        def _close():
            from app.integrations import voices
            voices.stop_server()
            server.stop()
        win = MainWindow(server.ui_url, on_close=_close)
        win.run()
    except Exception as e:  # noqa: BLE001
        print(f"Fenêtre TkWebView indisponible ({e}) — ouverture dans le navigateur.")
        webbrowser.open(server.ui_url)
        threading.Event().wait()


if __name__ == "__main__":
    main()
