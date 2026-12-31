"""Générateur de musique de fond procédurale (synthèse numpy, aucun échantillon externe).

Produit une vraie piste stéréo 44,1 kHz à la durée exacte demandée, avec une structure
(intro → montée → partie principale → outro), un tempo connu (utile pour caler les coupes) et
plusieurs ambiances : energetic, chill, cinematic, corporate, ambient.
"""
from __future__ import annotations

import time
import uuid
import wave

import numpy as np

from .. import config

SR = 44100

MOODS = {
    "energetic": {"bpm": 124, "minor": True, "drums": "four", "arp": 16, "bright": 1.0, "label": "Énergique"},
    "corporate": {"bpm": 112, "minor": False, "drums": "pop", "arp": 8, "bright": 0.85, "label": "Corporate / positif"},
    "chill": {"bpm": 86, "minor": True, "drums": "lofi", "arp": 4, "bright": 0.55, "label": "Chill / lo-fi"},
    "cinematic": {"bpm": 72, "minor": True, "drums": "epic", "arp": 0, "bright": 0.6, "label": "Cinématique"},
    "ambient": {"bpm": 70, "minor": False, "drums": None, "arp": 0, "bright": 0.45, "label": "Ambiant"},
}
PROGRESSIONS = {True: [(0, "m"), (8, "M"), (3, "M"), (10, "M")],      # i – VI – III – VII
                False: [(0, "M"), (7, "M"), (9, "m"), (5, "M")]}      # I – V – vi – IV


def _midi(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def _chord(root: int, q: str) -> list[int]:
    return [root, root + (3 if q == "m" else 4), root + 7]


def _lp(x: np.ndarray, cutoff: float) -> np.ndarray:
    """Passe-bas 1 pôle (vectorisé via filtre IIR de scipy)."""
    from scipy.signal import lfilter
    a = np.exp(-2 * np.pi * cutoff / SR)
    return lfilter([1 - a], [1, -a], x)


def _env(n: int, a: float, d: float, s: float, r: float) -> np.ndarray:
    t = np.arange(n) / SR
    att = np.clip(t / max(a, 1e-4), 0, 1)
    dec = s + (1 - s) * np.exp(-np.maximum(t - a, 0) / max(d, 1e-4))
    rel_start = n / SR - r
    rel = np.clip(1 - (t - rel_start) / max(r, 1e-4), 0, 1) if r > 0 else 1
    return att * dec * rel


def _saw(f: float, n: int, detune: float = 0.0, phase: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR
    return 2 * ((t * f * (1 + detune) + phase) % 1.0) - 1


def _add(buf: np.ndarray, start: int, sig: np.ndarray) -> None:
    end = min(buf.shape[-1], start + sig.shape[-1])
    if end > start >= 0:
        buf[..., start:end] += sig[..., : end - start]


def generate(mood: str = "corporate", duration: float = 30.0, bpm: float | None = None, key: int | None = None,
             seed: int = 1) -> dict:
    from scipy.signal import fftconvolve
    cfg = MOODS.get(mood, MOODS["corporate"])
    rng = np.random.default_rng(seed)
    bpm = float(bpm or cfg["bpm"])
    beat = 60.0 / bpm
    bar = beat * 4
    key = int(key if key is not None else rng.choice([57, 60, 62, 64, 65, 55]))   # A3, C4, D4, E4, F4, G3
    n_total = int((duration + 0.05) * SR)
    L = np.zeros((2, n_total))
    prog = PROGRESSIONS[cfg["minor"]]
    n_bars = int(np.ceil(duration / bar)) + 1
    beats_total = int(np.ceil(duration / beat))
    intro_bars, outro_bars = (1 if duration < 20 else 2), (1 if duration < 20 else 2)

    def section(b: int) -> str:
        if b < intro_bars:
            return "intro"
        if b >= n_bars - outro_bars - 1:
            return "outro"
        return "main" if b >= intro_bars + 1 or duration < 20 else "build"

    # ---------------------------------------------------------------- nappes (pads)
    for b in range(n_bars):
        root, q = prog[b % len(prog)]
        notes = _chord(key - 12 + root, q) + [key + root + (3 if q == "m" else 4)]
        st = int(b * bar * SR)
        n = int(bar * SR * 1.05)
        pad = np.zeros(n)
        for nt in notes:
            f = _midi(nt)
            pad += 0.5 * _saw(f, n, -0.004, rng.random()) + 0.5 * _saw(f, n, 0.004, rng.random())
        pad = _lp(pad, 600 + 1400 * cfg["bright"]) * _env(n, 0.25 * bar, 1.0, 0.85, 0.3 * bar)
        amp = 0.05 if section(b) == "intro" else 0.065
        L[0, st:st + n] += pad[: max(0, min(n, n_total - st))] * amp if st < n_total else 0
        _add(L[1:2], st, (np.roll(pad, 220) * amp)[None, :])
    # ---------------------------------------------------------------- basse
    if cfg["drums"]:
        step = beat / 2 if cfg["drums"] in ("four", "pop") else beat
        for i in range(int(duration / step) + 1):
            t = i * step
            b = int(t // bar)
            if section(b) == "intro":
                continue
            root, q = prog[b % len(prog)]
            f = _midi(key - 24 + root)
            n = int(step * SR * 0.95)
            tt = np.arange(n) / SR
            sig = np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt)
            sig = np.tanh(1.6 * sig) * _env(n, 0.005, step * 0.6, 0.5, 0.03) * 0.16
            _add(L, int(t * SR), np.vstack([sig, sig]))
    # ---------------------------------------------------------------- arpège
    if cfg["arp"]:
        step = bar / cfg["arp"]
        for i in range(int(duration / step) + 1):
            t = i * step
            b = int(t // bar)
            if section(b) in ("intro", "outro") and duration >= 20:
                continue
            root, q = prog[b % len(prog)]
            ch = _chord(key + root, q) + [key + root + 12]
            nt = ch[[0, 1, 2, 3, 2, 1][i % 6] % len(ch)] + 12 * (i % 8 == 7)
            n = int(min(step * 2.5, 0.6) * SR)
            tt = np.arange(n) / SR
            f = _midi(nt)
            sig = (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(4 * np.pi * f * tt) + 0.12 * np.sin(6 * np.pi * f * tt))
            sig *= np.exp(-tt / (0.12 + 0.1 * cfg["bright"])) * 0.07
            pan = 0.5 + 0.3 * np.sin(i * 0.9)
            _add(L, int(t * SR), np.vstack([sig * (1 - pan) * 2, sig * pan * 2]))
    # ---------------------------------------------------------------- batterie
    kick_env = np.ones(n_total)
    if cfg["drums"]:
        def kick():
            n = int(0.45 * SR); tt = np.arange(n) / SR
            f = 45 + 110 * np.exp(-tt / 0.045)
            ph = 2 * np.pi * np.cumsum(f) / SR
            return np.sin(ph) * np.exp(-tt / 0.16) * 0.55

        def noise_hit(dur, hp, decay, amp):
            n = int(dur * SR)
            x = rng.standard_normal(n)
            x = x - _lp(x, hp)
            return x * np.exp(-np.arange(n) / SR / decay) * amp
        K = kick()
        for i in range(beats_total + 1):
            t = i * beat
            b = int(t // bar)
            sec = section(b)
            pos = i % 4
            if sec == "intro" or (sec == "outro" and b == n_bars - 1):
                continue
            style = cfg["drums"]
            hit_kick = (style in ("four", "pop")) or (style == "lofi" and pos in (0, 2)) or (style == "epic" and pos == 0)
            if sec == "build" and pos != 0:
                hit_kick = False
            if hit_kick:
                _add(L, int(t * SR), np.vstack([K, K]))
                s0 = int(t * SR)
                e0 = min(n_total, s0 + int(0.25 * SR))
                kick_env[s0:e0] = np.minimum(kick_env[s0:e0], 1 - 0.55 * np.exp(-np.arange(e0 - s0) / SR / 0.09))
            if pos in (1, 3) and sec != "build" and style in ("pop", "lofi", "four"):
                sn = noise_hit(0.22, 900, 0.07 if style != "lofi" else 0.05, 0.12 if style != "lofi" else 0.08)
                _add(L, int(t * SR), np.vstack([sn, sn]))
            if style in ("four", "pop") and sec != "build":
                for k, off in enumerate((0.5,) if style == "pop" else (0.25, 0.5, 0.75)):
                    hh = noise_hit(0.05, 7000, 0.02, 0.05 if off == 0.5 else 0.025)
                    _add(L, int((t + off * beat) * SR), np.vstack([hh * 0.8, hh]))
            if style == "epic" and pos == 2 and sec == "main":
                tom = noise_hit(0.6, 120, 0.25, 0.1) + np.sin(2 * np.pi * 70 * np.arange(int(0.6 * SR)) / SR) * np.exp(-np.arange(int(0.6 * SR)) / SR / 0.3) * 0.25
                _add(L, int(t * SR), np.vstack([tom, tom]))
    # sidechain (pompage léger) sur l'ensemble hors batterie : approximation globale
    L *= (0.75 + 0.25 * kick_env)[None, :]
    # ---------------------------------------------------------------- réverbération (IR bruit décroissant)
    ir_n = int(1.6 * SR)
    ir = rng.standard_normal((2, ir_n)) * np.exp(-np.arange(ir_n) / SR / 0.45)[None, :]
    ir[:, : int(0.01 * SR)] = 0
    ir /= np.abs(ir).sum(axis=1, keepdims=True) / 6
    wet = np.vstack([fftconvolve(L[c], ir[c])[:n_total] for c in range(2)])
    mix = L + 0.22 * wet
    # ---------------------------------------------------------------- mastering
    fade_in, fade_out = min(1.5, duration * 0.08), min(3.0, duration * 0.15)
    t = np.arange(n_total) / SR
    mix *= np.clip(t / max(fade_in, 1e-3), 0, 1) * np.clip((duration - t) / max(fade_out, 1e-3), 0, 1)
    mix = np.tanh(mix * 2.2) / np.tanh(2.2)
    peak = np.abs(mix).max() or 1
    mix = mix / peak * 0.85
    out = config.GENERATED_DIR / f"musique_{mood}_{int(bpm)}bpm_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}.wav"
    pcm = (np.clip(mix.T, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    beats = [round(i * beat, 4) for i in range(int(duration / beat) + 1)]
    return {"path": str(out), "bpm": bpm, "beats": beats, "mood": mood, "duration": duration}
