"""IA locales : Ollama et serveurs llama.cpp (API compatible OpenAI).

Interface commune : `chat(messages, schema=None, images=None)` -> texte (JSON si schema),
`list_models()`, `test()`. Le moteur actif est choisi dans les réglages (`ai_engine`).
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from .. import config
from ..core import ffmpeg


class LLMError(RuntimeError):
    pass


def _http(url: str, body: dict | None = None, timeout: float = 30, headers: dict | None = None, method=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    h = {"Content-Type": "application/json"} if data else {}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise LLMError(f"HTTP {e.code} sur {url} : {e.read().decode('utf-8', 'replace')[:400]}") from None
    except urllib.error.URLError as e:
        raise LLMError(f"Serveur injoignable ({url}) : {e.reason}") from None
    except TimeoutError:
        raise LLMError(f"Délai dépassé ({url})") from None
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        return txt


def _b64(path: str) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


# =========================================================================== Ollama
class Ollama:
    name = "ollama"

    def __init__(self, url: str | None = None, model: str | None = None) -> None:
        self.url = (url or config.settings.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
        self.model = model or config.settings.get("ollama_model") or ""

    def ensure_running(self) -> bool:
        try:
            _http(self.url + "/api/version", timeout=3)
            return True
        except LLMError:
            pass
        if not config.settings.get("ollama_autostart", True) or not self.url.startswith(("http://127.0.0.1", "http://localhost")):
            return False
        exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
        if not os.path.exists(exe):
            return False
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, creationflags=ffmpeg.CREATE_NO_WINDOW)
        for _ in range(30):
            time.sleep(0.5)
            try:
                _http(self.url + "/api/version", timeout=2)
                return True
            except LLMError:
                continue
        return False

    def list_models(self) -> list[dict]:
        self.ensure_running()
        d = _http(self.url + "/api/tags", timeout=10)
        return [{"name": m["name"], "size": m.get("size"), "family": (m.get("details") or {}).get("family"),
                 "params": (m.get("details") or {}).get("parameter_size")} for m in d.get("models", [])]

    def _model(self) -> str:
        if self.model:
            return self.model
        models = self.list_models()
        if not models:
            raise LLMError("Aucun modèle Ollama installé (ex. : ollama pull qwen2.5:7b).")
        return models[0]["name"]

    def chat(self, messages: list[dict], schema: dict | None = None, images: list[str] | None = None,
             temperature: float | None = None, max_tokens: int | None = None) -> str:
        self.ensure_running()
        msgs = [dict(m) for m in messages]
        if images:
            msgs[-1]["images"] = [_b64(p) for p in images]
        body = {"model": self._model(), "messages": msgs, "stream": False,
                "options": {"temperature": float(temperature if temperature is not None else config.settings.get("llm_temperature", 0.3)),
                            "num_ctx": int(config.settings.get("llm_ctx", 8192)),
                            "num_predict": int(max_tokens or config.settings.get("llm_max_tokens", 2048))}}
        if schema is not None and config.settings.get("llm_json_mode", True):
            body["format"] = schema or "json"
        d = _http(self.url + "/api/chat", body, timeout=float(config.settings.get("llm_timeout", 300)))
        if isinstance(d, dict) and d.get("error"):
            raise LLMError(d["error"])
        return (d.get("message") or {}).get("content", "") if isinstance(d, dict) else str(d)

    def test(self) -> dict:
        t0 = time.time()
        if not self.ensure_running():
            raise LLMError(f"Ollama ne répond pas sur {self.url}.")
        ver = _http(self.url + "/api/version", timeout=5)
        models = self.list_models()
        model = self._model()
        reply = self.chat([{"role": "user", "content": "Réponds uniquement par le mot OK."}], max_tokens=10)
        return {"ok": True, "engine": "Ollama", "version": ver.get("version") if isinstance(ver, dict) else ver,
                "model": model, "models": [m["name"] for m in models], "reply": reply.strip()[:80],
                "latency": round(time.time() - t0, 2)}


# =========================================================================== llama.cpp
class LlamaCpp:
    name = "llamacpp"

    def __init__(self, url: str | None = None, model: str | None = None, api_key: str | None = None) -> None:
        self.url = (url or config.settings.get("llamacpp_url") or "http://127.0.0.1:8080").rstrip("/")
        if self.url.endswith("/v1"):
            self.url = self.url[:-3]
        self.model = model if model is not None else config.settings.get("llamacpp_model", "")
        self.key = api_key if api_key is not None else config.settings.get("llamacpp_api_key", "")

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    def list_models(self) -> list[dict]:
        d = _http(self.url + "/v1/models", timeout=10, headers=self._headers())
        return [{"name": m.get("id"), "owned_by": m.get("owned_by")} for m in (d.get("data") or [])] if isinstance(d, dict) else []

    def chat(self, messages: list[dict], schema: dict | None = None, images: list[str] | None = None,
             temperature: float | None = None, max_tokens: int | None = None) -> str:
        msgs = [dict(m) for m in messages]
        if images:
            parts = [{"type": "text", "text": msgs[-1]["content"]}]
            parts += [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_b64(p)}"}} for p in images]
            msgs[-1]["content"] = parts
        body = {"messages": msgs, "stream": False,
                "temperature": float(temperature if temperature is not None else config.settings.get("llm_temperature", 0.3)),
                "max_tokens": int(max_tokens or config.settings.get("llm_max_tokens", 2048))}
        if self.model:
            body["model"] = self.model
        if not config.settings.get("llm_thinking", False):
            body["chat_template_kwargs"] = {"enable_thinking": False}   # modèles Qwen3 & co : réponse directe
        if schema is not None and config.settings.get("llm_json_mode", True):
            body["response_format"] = ({"type": "json_schema", "json_schema": {"name": "reponse", "schema": schema}}
                                       if schema else {"type": "json_object"})
        d = _http(self.url + "/v1/chat/completions", body, timeout=float(config.settings.get("llm_timeout", 300)),
                  headers=self._headers())
        if not isinstance(d, dict) or not d.get("choices"):
            raise LLMError(f"Réponse inattendue du serveur llama.cpp : {str(d)[:300]}")
        ch = d["choices"][0]
        content = ch["message"].get("content") or ""
        if not content.strip():
            reasoning = ch["message"].get("reasoning_content") or ""
            if ch.get("finish_reason") == "length":
                raise LLMError("Le modèle a atteint la limite de jetons pendant sa réflexion. Désactivez « Réflexion du modèle » "
                               "ou augmentez « Réponse max » (IA locale › Paramètres).")
            content = reasoning
        return content

    def test(self) -> dict:
        t0 = time.time()
        info: dict = {"ok": True, "engine": "llama.cpp", "url": self.url}
        try:
            h = _http(self.url + "/health", timeout=5, headers=self._headers())
            info["health"] = h.get("status") if isinstance(h, dict) else str(h)[:60]
        except LLMError as e:
            if "HTTP 404" not in str(e):   # certains serveurs compatibles n'ont pas /health
                raise
        try:
            props = _http(self.url + "/props", timeout=5, headers=self._headers())
            if isinstance(props, dict):
                info["ctx"] = (props.get("default_generation_settings") or {}).get("n_ctx")
                info["modelPath"] = props.get("model_path")
        except LLMError:
            pass
        try:
            info["models"] = [m["name"] for m in self.list_models()]
        except LLMError:
            info["models"] = []
        info["model"] = self.model or (info["models"][0] if info["models"] else "(modèle chargé par le serveur)")
        info["reply"] = self.chat([{"role": "user", "content": "Réponds uniquement par le mot OK."}], max_tokens=10).strip()[:80]
        info["latency"] = round(time.time() - t0, 2)
        return info


# =========================================================================== sélection & utilitaires
def provider(engine: str | None = None):
    e = engine or config.settings.get("ai_engine", "ollama")
    if e == "llamacpp":
        return LlamaCpp()
    if e == "ollama":
        return Ollama()
    raise LLMError(f"Moteur d'IA inconnu : {e}")


def extract_json(text: str):
    """Extrait le premier objet/tableau JSON d'une réponse (tolère le texte autour et les ```json)."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        while start != -1:
            depth, in_str, esc = 0, False, False
            for i in range(start, len(text)):
                ch = text[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                elif ch == '"':
                    in_str = True
                elif ch == opener:
                    depth += 1
                elif ch == closer:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start:i + 1])
                        except json.JSONDecodeError:
                            break
            start = text.find(opener, start + 1)
    raise LLMError(f"L'IA n'a pas renvoyé de JSON valide : {text[:300]}")


def ask_json(messages: list[dict], schema: dict | None = None, images: list[str] | None = None, retries: int = 1,
             max_tokens: int | None = None):
    p = provider()
    last = None
    for _ in range(retries + 1):
        txt = p.chat(messages, schema=schema if schema is not None else {}, images=images, max_tokens=max_tokens)
        try:
            return extract_json(txt)
        except LLMError as e:
            last = e
            messages = messages + [{"role": "assistant", "content": txt[:2000]},
                                   {"role": "user", "content": "Ta réponse n'était pas un JSON valide. Renvoie UNIQUEMENT le JSON demandé."}]
    raise last  # type: ignore[misc]
