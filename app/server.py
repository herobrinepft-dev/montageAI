"""Serveur HTTP local (127.0.0.1) :
  * sert l'interface HTML/CSS/JS et les médias (avec requêtes Range pour la lecture vidéo) ;
  * diffuse les événements temps réel (Server-Sent Events) ;
  * expose l'API JSON-RPC utilisée par l'interface ET par le serveur MCP (pilotage par Claude).
Toutes les routes sensibles exigent le jeton de session.
"""
from __future__ import annotations

import json
import mimetypes
import os
import queue
import secrets
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config
from .core.editor import editor
from .core.events import bus

TOKEN = secrets.token_urlsafe(24)
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("audio/mp4", ".m4a")
mimetypes.add_type("image/svg+xml", ".svg")


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        import sys as _sys
        if isinstance(_sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return                       # le navigateur a fermé la connexion (lecture vidéo, SSE…)
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    server_version = "MontageAI/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # silence
        pass

    # ------------------------------------------------------------------ utilitaires
    def _query(self) -> dict:
        return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}

    def _authorized(self) -> bool:
        tok = self.headers.get("X-Token") or self._query().get("t")
        return bool(tok) and secrets.compare_digest(tok, TOKEN)

    def _json(self, code: int, obj) -> None:
        data = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path: str, cache: bool = False) -> None:
        if not path or not os.path.isfile(path):
            self.send_error(404)
            return
        size = os.path.getsize(path)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            if a:
                start = int(a)
                end = int(b) if b else size - 1
            elif b:
                start = max(0, size - int(b))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        length = end - start + 1
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(path, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(1 << 20, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    # ------------------------------------------------------------------ GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(url.path)
        try:
            if path in ("/", "/index.html"):
                return self._send_file(str(config.UI_DIR / "index.html"))
            if path == "/favicon.ico":
                return self._send_file(str(config.UI_DIR / "assets" / "icon.png"), cache=True)
            if path.startswith("/ui/"):
                target = (config.UI_DIR / path[4:]).resolve()
                if config.UI_DIR.resolve() not in target.parents:
                    return self.send_error(403)
                return self._send_file(str(target))
            if not self._authorized():
                return self.send_error(401)
            if path.startswith("/media/"):
                mid = path.split("/")[2]
                m = editor.project["media"].get(mid)
                if not m:
                    return self.send_error(404)
                src = m.get("proxy") if m.get("proxy") and self._query().get("orig") != "1" else m["path"]
                return self._send_file(src, cache=True)
            if path.startswith("/asset/"):
                _, _, mid, what = path.split("/")[:4]
                m = editor.project["media"].get(mid)
                if not m or what not in ("thumb", "strip", "waveform"):
                    return self.send_error(404)
                return self._send_file(m.get(what) or "", cache=True)
            if path == "/file":
                p = Path(self._query().get("path", "")).resolve()
                allowed = [config.DATA_DIR.resolve()]
                vd = config.settings.get("voices_dir")
                if vd and p.suffix.lower() in (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus"):
                    allowed.append(Path(vd).resolve())     # pré-écoute des voix off
                if not any(a == p or a in p.parents for a in allowed):
                    return self.send_error(403)
                return self._send_file(str(p))
            if path == "/api/events":
                return self._sse()
            if path == "/api/ping":
                return self._json(200, {"ok": True, "app": "MontageAI", "pid": os.getpid()})
            self.send_error(404)
        except Exception:
            traceback.print_exc()
            try:
                self.send_error(500)
            except Exception:
                pass

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = bus.subscribe()
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while True:
                try:
                    payload = q.get(timeout=15)
                    self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            pass
        finally:
            bus.unsubscribe(q)

    # ------------------------------------------------------------------ POST
    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        if not self._authorized():
            return self._json(401, {"ok": False, "error": "Jeton invalide"})
        if url.path == "/api/upload":
            return self._upload()
        if url.path not in ("/api/call", "/rpc"):
            return self._json(404, {"ok": False, "error": "Route inconnue"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            source = "mcp" if url.path == "/rpc" else "ui"
            result = editor.call(body.get("method", ""), body.get("params") or {}, source=source)
            self._json(200, {"ok": True, "result": result})
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, ValueError):
                traceback.print_exc()
            self._json(200, {"ok": False, "error": str(e)})

    def _upload(self):
        q = self._query()
        name = os.path.basename(q.get("name", "fichier"))
        n = int(self.headers.get("Content-Length") or 0)
        dest = config.UPLOADS_DIR / name
        i = 1
        while dest.exists():
            dest = config.UPLOADS_DIR / f"{Path(name).stem}_{i}{Path(name).suffix}"
            i += 1
        remaining = n
        with open(dest, "wb") as f:
            while remaining > 0:
                chunk = self.rfile.read(min(1 << 20, remaining))
                if not chunk:
                    break
                f.write(chunk)
                remaining -= len(chunk)
        try:
            r = editor.call("import_media", {"paths": [str(dest)]})
            self._json(200, {"ok": True, "result": r})
        except Exception as e:  # noqa: BLE001
            self._json(200, {"ok": False, "error": str(e)})


class AppServer:
    def __init__(self) -> None:
        self.httpd: _Server | None = None
        self.port = 0

    def start(self) -> int:
        preferred = int(config.settings.get("rpc_port", 47800))
        for port in (preferred, preferred + 1, preferred + 2, 0):
            try:
                self.httpd = _Server(("127.0.0.1", port), Handler)
                break
            except OSError:
                continue
        assert self.httpd
        self.port = self.httpd.server_address[1]
        config.RUNTIME["port"] = self.port
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="http").start()
        self._write_session()
        threading.Thread(target=self._session_guard, daemon=True, name="session").start()
        return self.port

    def _write_session(self) -> None:
        config.SESSION_FILE.write_text(json.dumps({
            "port": self.port, "token": TOKEN, "pid": os.getpid(), "started": time.time(),
            "url": f"http://127.0.0.1:{self.port}",
        }), "utf-8")

    def _session_guard(self) -> None:
        """Rétablit session.json (utilisé par le serveur MCP) s'il disparaît ou désigne un processus arrêté."""
        import ctypes
        while self.httpd:
            time.sleep(10)
            try:
                data = json.loads(config.SESSION_FILE.read_text("utf-8"))
                pid = int(data.get("pid", 0))
                if pid == os.getpid():
                    continue
                alive = False
                if os.name == "nt":
                    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
                    if h:
                        code = ctypes.c_ulong()
                        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
                        ctypes.windll.kernel32.CloseHandle(h)
                        alive = code.value == 259
                if not alive:
                    self._write_session()
            except Exception:
                try:
                    self._write_session()
                except Exception:
                    pass

    @property
    def ui_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={TOKEN}"

    def stop(self) -> None:
        try:
            data = json.loads(config.SESSION_FILE.read_text("utf-8"))
            if data.get("pid") == os.getpid():
                config.SESSION_FILE.unlink()
        except Exception:
            pass
        if self.httpd:
            self.httpd.shutdown()
