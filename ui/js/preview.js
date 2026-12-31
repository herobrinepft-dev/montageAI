// Aperçu temps réel : composition des pistes sur <canvas>, synchronisation des vidéos/sons.
// Reproduit la logique du moteur FFmpeg (renderer.py) : ajustement, transformations, keyframes,
// effets, fondus, transitions et animations de texte.
import { store } from './store.js';
import { mediaUrl } from './api.js';
import { clamp, easeVal, kfValue } from './util.js';

const PRELOAD_AHEAD = 4, KEEP_BEHIND = 2, MAX_ELEMENTS = 24;

export class Preview {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d', { alpha: false });
    this.els = new Map();        // clipId -> {el, kind, mediaId}
    this.images = new Map();     // mediaId -> HTMLImageElement
    this.off = document.createElement('canvas');
    this.offCtx = this.off.getContext('2d', { willReadFrequently: true });
    this.small = document.createElement('canvas');
    this.noise = this._makeNoise();
    this.volume = 1; this.muted = false;
    this.quality = 'auto';
    this.dirty = true;
    this.clock = null;
    store.on('project', () => { this.resize(); this.dirty = true; this._gc(); });
    store.on('time', ({ src }) => { if (src !== 'play') { this.sync(true); this.dirty = true; } });
    const loop = () => { this._tick(); requestAnimationFrame(loop); };
    requestAnimationFrame(loop);
  }

  // ------------------------------------------------------------------ dimensions
  resize() {
    const s = store.project?.settings; if (!s) return;
    const q = { full: 1, half: 0.5, quarter: 0.25 }[this.quality] ?? Math.min(1, 1280 / Math.max(s.width, s.height) * (s.width > s.height ? 1 : 1.0));
    const w = Math.max(2, Math.round(s.width * q)), h = Math.max(2, Math.round(s.height * q));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w; this.canvas.height = h;
      this.off.width = w; this.off.height = h;
      this.dirty = true;
    }
    this.scale = w / s.width;
    this.fitStage();
  }
  fitStage() {
    const s = store.project?.settings; if (!s) return;
    const stage = document.getElementById('stage'), inner = document.getElementById('stage-inner');
    const pad = 24;
    const W = stage.clientWidth - pad * 2, H = stage.clientHeight - pad * 2;
    const r = Math.min(W / s.width, H / s.height);
    inner.style.width = Math.max(10, s.width * r) + 'px';
    inner.style.height = Math.max(10, s.height * r) + 'px';
  }

  // ------------------------------------------------------------------ lecture
  play() {
    if (store.playing) return;
    if (store.time >= store.duration - 1 / store.fps) store.setTime(this._loopStart());
    store.playing = true;
    this.clock = { t0: store.time, n0: performance.now() };
    document.body.classList.add('playing');
    this.sync(true);
    store.emit('playstate', true);
  }
  pause() {
    if (!store.playing) return;
    store.playing = false;
    for (const { el } of this.els.values()) if (el.pause) el.pause();
    document.body.classList.remove('playing');
    store.setTime(store.time);
    store.emit('playstate', false);
  }
  toggle() { store.playing ? this.pause() : this.play(); }
  _loopStart() { const p = store.project; return store.loop && p.inPoint != null ? p.inPoint : 0; }

  _tick() {
    const p = store.project; if (!p) return;
    if (store.playing) {
      let t = this.clock.t0 + (performance.now() - this.clock.n0) / 1000;
      const end = store.loop && p.outPoint != null ? p.outPoint : store.duration;
      if (t >= end) {
        if (store.loop) { t = this._loopStart(); this.clock = { t0: t, n0: performance.now() }; this.sync(true); }
        else { store.time = end; this.pause(); return; }
      }
      store.time = t;
      store.emit('time', { t, src: 'play' });
      this.sync(false);
      this.dirty = true;
    }
    if (this.dirty) { this.dirty = false; this.render(store.time); }
  }

  // ------------------------------------------------------------------ éléments média
  _element(c, m) {
    let rec = this.els.get(c.id);
    if (rec && rec.mediaId !== m.id) { this._drop(c.id); rec = null; }
    if (rec) return rec.el;
    if (this.els.size >= MAX_ELEMENTS) this._gc(true);
    const kind = c.type === 'audio' ? 'audio' : 'video';
    const el = document.createElement(kind);
    el.preload = 'auto';
    el.src = mediaUrl(m.id) + (m.proxy ? '&p=1' : '');
    el.playsInline = true;
    el.crossOrigin = 'anonymous';
    el.addEventListener('seeked', () => { this.dirty = true; });
    el.addEventListener('loadeddata', () => { this.dirty = true; });
    this.els.set(c.id, { el, kind, mediaId: m.id });
    return el;
  }
  _drop(id) {
    const rec = this.els.get(id); if (!rec) return;
    try { rec.el.pause(); rec.el.removeAttribute('src'); rec.el.load(); } catch {}
    this.els.delete(id);
  }
  _gc(aggressive = false) {
    const p = store.project; if (!p) return;
    const t = store.time;
    for (const id of [...this.els.keys()]) {
      const c = p.clips[id];
      if (!c || (aggressive && (c.start > t + PRELOAD_AHEAD || c.start + c.duration < t - KEEP_BEHIND))) this._drop(id);
    }
  }
  _image(m) {
    let img = this.images.get(m.id);
    if (!img) { img = new Image(); img.onload = () => { this.dirty = true; }; img.src = mediaUrl(m.id); this.images.set(m.id, img); }
    return img;
  }

  // Synchronise les éléments <video>/<audio> avec la tête de lecture
  sync(force) {
    const p = store.project; if (!p) return;
    const t = store.time;
    const tracks = Object.fromEntries(p.tracks.map(tr => [tr.id, tr]));
    for (const c of Object.values(p.clips)) {
      if (c.type !== 'video' && c.type !== 'audio') continue;
      const m = p.media[c.mediaId]; if (!m) continue;
      const near = t >= c.start - PRELOAD_AHEAD && t < c.start + c.duration + KEEP_BEHIND;
      if (!near) { if (this.els.has(c.id) && Math.abs(t - c.start) > 20) this._drop(c.id); continue; }
      const el = this._element(c, m);
      const speed = c.speed || 1;
      const active = t >= c.start && t < c.start + c.duration;
      const local = t - c.start;
      const src = c.in + clamp(local, 0, c.duration) * speed;
      const tr = tracks[c.trackId] || {};
      // volume (keyframes, fondus audio, piste)
      let vol = kfValue(c.keyframes?.volume, local, c.volume ?? 1) * (tr.volume ?? 1);
      if (c.audioFadeIn > 0) vol *= clamp(local / c.audioFadeIn, 0, 1);
      if (c.audioFadeOut > 0) vol *= clamp((c.duration - local) / c.audioFadeOut, 0, 1);
      el.volume = clamp(vol * this.volume, 0, 1);
      el.muted = this.muted || c.muted || tr.muted || !m.hasAudio;
      el.playbackRate = clamp(speed, 0.0625, 16);
      if (store.playing && active) {
        if (el.paused) { el.currentTime = src; el.play().catch(() => {}); }
        else if (Math.abs(el.currentTime - src) > 0.22) el.currentTime = src;
      } else {
        if (!el.paused) el.pause();
        if (force || !active) {
          const target = active ? src : c.in;
          if (Math.abs(el.currentTime - target) > 0.5 / store.fps) { try { el.currentTime = target; } catch {} }
        }
      }
    }
  }

  // ------------------------------------------------------------------ rendu
  render(t) {
    const p = store.project; if (!p) return;
    const ctx = this.ctx, W = this.canvas.width, H = this.canvas.height;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1; ctx.filter = 'none';
    ctx.fillStyle = p.settings.background || '#000';
    ctx.fillRect(0, 0, W, H);
    const tracks = p.tracks.filter(tr => tr.kind !== 'audio' && !tr.hidden).reverse();
    for (const tr of tracks) {
      const clips = Object.values(p.clips).filter(c => c.trackId === tr.id && c.type !== 'audio' && t >= c.start && t < c.start + c.duration)
        .sort((a, b) => a.start - b.start);
      for (const c of clips) {
        try { this.drawClip(ctx, c, t); } catch (e) { console.warn(e); }
      }
    }
  }

  _alpha(c, local) {
    let a = kfValue(c.keyframes?.opacity, local, c.opacity ?? 1);
    let fi = c.fadeIn || 0;
    const tr = c.transitionIn;
    if (tr && (tr.type === 'fade' || tr.type === 'zoomin')) fi = Math.max(fi, tr.duration);
    if (c.type === 'text' && c.text && ['fade', 'slideup', 'slidedown', 'pop'].includes(c.text.anim)) fi = Math.max(fi, (c.text.animDuration ?? 0.5) * 0.8);
    if (fi > 0) a *= clamp(local / fi, 0, 1);
    if (c.fadeOut > 0) a *= clamp((c.duration - local) / c.fadeOut, 0, 1);
    return clamp(a, 0, 1);
  }

  _cssFilter(effects) {
    const f = [];
    for (const e of effects || []) {
      if (e.enabled === false) continue;
      const p = e.params || {};
      switch (e.type) {
        case 'brightness': f.push(`brightness(${1 + (p.value ?? 0.15) * 0.75})`); break;
        case 'contrast': f.push(`contrast(${p.value ?? 1.2})`); break;
        case 'saturation': f.push(`saturate(${p.value ?? 1.3})`); break;
        case 'gamma': f.push(`brightness(${Math.pow(p.value ?? 1.2, 0.45)})`); break;
        case 'hue': f.push(`hue-rotate(${p.value ?? 30}deg)`); break;
        case 'grayscale': f.push(`grayscale(${p.amount ?? 1})`); break;
        case 'sepia': f.push(`sepia(${p.amount ?? 1})`); break;
        case 'invert': f.push('invert(1)'); break;
        case 'blur': f.push(`blur(${(p.radius ?? 8) * 0.5 * this.scale}px)`); break;
        case 'flash': f.push(`brightness(${1 + (p.amount ?? 0.6) * 0.8})`); break;
      }
    }
    return f.length ? f.join(' ') : 'none';
  }

  drawClip(ctx, c, t) {
    const p = store.project, s = this.scale, W = this.canvas.width, H = this.canvas.height;
    const local = t - c.start;
    const m = p.media[c.mediaId];
    let src = null, sw = W / s, sh = H / s;
    if (c.type === 'video') {
      const el = this.els.get(c.id)?.el || (m && this._element(c, m));
      if (!el || el.readyState < 2) return;
      src = el; sw = el.videoWidth || m.width; sh = el.videoHeight || m.height;
    } else if (c.type === 'image') {
      if (!m) return;
      const img = this._image(m);
      if (!img.complete || !img.naturalWidth) return;
      src = img; sw = img.naturalWidth; sh = img.naturalHeight;
    }
    const alpha = this._alpha(c, local);
    if (alpha <= 0.001) return;
    const fx = c.effects || [];
    const has = (type) => fx.find(e => e.type === type && e.enabled !== false);
    const needsOff = ['vignette', 'grain', 'chromakey', 'temperature', 'glow', 'pixelate'].some(has) && c.type !== 'text';
    const target = needsOff ? this.offCtx : ctx;
    if (needsOff) { target.setTransform(1, 0, 0, 1, 0, 0); target.clearRect(0, 0, W, H); }

    target.save();
    target.globalAlpha = needsOff ? 1 : alpha;
    // transitions : volets et cercle (découpe dans l'espace écran)
    const tr = c.transitionIn;
    const tp = tr && tr.duration > 0 ? clamp(local / tr.duration, 0, 1) : 1;
    if (tr && tp < 1) {
      target.beginPath();
      if (tr.type === 'wipeleft') target.rect(W * (1 - tp), 0, W * tp, H);
      else if (tr.type === 'wiperight') target.rect(0, 0, W * tp, H);
      else if (tr.type === 'wipeup') target.rect(0, H * (1 - tp), W, H * tp);
      else if (tr.type === 'wipedown') target.rect(0, 0, W, H * tp);
      else if (tr.type === 'circle') target.arc(W / 2, H / 2, Math.hypot(W / 2, H / 2) * tp, 0, Math.PI * 2);
      else target.rect(0, 0, W, H);
      target.clip();
    }

    if (c.type === 'text') { this._drawText(target, c, local, alpha); target.restore(); return; }

    const tf = c.transform || {};
    let x = kfValue(c.keyframes?.x, local, tf.x || 0);
    let y = kfValue(c.keyframes?.y, local, tf.y || 0);
    let sc = kfValue(c.keyframes?.scale, local, tf.scale ?? 1);
    const rot = kfValue(c.keyframes?.rotation, local, tf.rotation || 0);
    if (tr && tp < 1) {
      const e = easeVal(tp, 'easeout');
      const PW = p.settings.width, PH = p.settings.height;
      if (tr.type === 'slideleft') x += PW * (1 - e);
      if (tr.type === 'slideright') x -= PW * (1 - e);
      if (tr.type === 'slideup') y += PH * (1 - e);
      if (tr.type === 'slidedown') y -= PH * (1 - e);
      if (tr.type === 'zoomin') sc *= 0.6 + 0.4 * e;
    }
    // ajustement au cadre
    const PW = p.settings.width, PH = p.settings.height;
    const cr = c.crop || {};
    const cl = cr.left || 0, crr = cr.right || 0, ct = cr.top || 0, cb = cr.bottom || 0;
    const srcW = sw * Math.max(0.02, 1 - cl - crr), srcH = sh * Math.max(0.02, 1 - ct - cb);
    let bw, bh;
    if (c.type === 'color') { bw = PW; bh = PH; }
    else if (c.fit === 'stretch') { bw = PW; bh = PH; }
    else if (c.fit === 'none') { bw = srcW; bh = srcH; }
    else { const r = (c.fit === 'fill' ? Math.max : Math.min)(PW / srcW, PH / srcH); bw = srcW * r; bh = srcH * r; }
    bw *= sc * s; bh *= sc * s;
    target.translate(W / 2 + x * s, H / 2 + y * s);
    if (rot) target.rotate(rot * Math.PI / 180);
    const flipH = has('hflip') ? -1 : 1, flipV = has('vflip') ? -1 : 1;
    if (flipH < 0 || flipV < 0) target.scale(flipH, flipV);
    target.filter = this._cssFilter(fx);
    if (c.type === 'color') {
      target.fillStyle = c.color || '#000';
      target.fillRect(-bw / 2, -bh / 2, bw, bh);
    } else {
      const pix = has('pixelate');
      if (pix) {
        const n = pix.params?.size ?? 16;
        const tw = Math.max(1, Math.round(bw / n)), th = Math.max(1, Math.round(bh / n));
        this.small.width = tw; this.small.height = th;
        const sctx = this.small.getContext('2d');
        sctx.drawImage(src, sw * cl, sh * ct, srcW, srcH, 0, 0, tw, th);
        target.imageSmoothingEnabled = false;
        target.drawImage(this.small, -bw / 2, -bh / 2, bw, bh);
        target.imageSmoothingEnabled = true;
      } else {
        target.drawImage(src, sw * cl, sh * ct, srcW, srcH, -bw / 2, -bh / 2, bw, bh);
      }
      const glow = has('glow');
      if (glow) {
        target.globalCompositeOperation = 'lighter';
        target.globalAlpha = (needsOff ? 1 : alpha) * (glow.params?.amount ?? 0.5) * 0.7;
        target.filter = `blur(${(glow.params?.radius ?? 20) * s}px)`;
        target.drawImage(src, sw * cl, sh * ct, srcW, srcH, -bw / 2, -bh / 2, bw, bh);
      }
    }
    target.restore();

    if (needsOff) {
      const o = this.offCtx;
      const ck = has('chromakey');
      if (ck) this._chromaKey(o, ck.params || {});
      o.save();
      o.globalCompositeOperation = 'source-atop';
      const temp = has('temperature');
      if (temp) {
        const v = temp.params?.value ?? 0.3;
        o.globalAlpha = Math.abs(v) * 0.28;
        o.fillStyle = v > 0 ? '#ff9a3c' : '#3c8bff';
        o.fillRect(0, 0, W, H);
      }
      const grain = has('grain');
      if (grain) {
        o.globalAlpha = (grain.params?.amount ?? 18) / 110;
        o.fillStyle = o.createPattern(this.noise, 'repeat');
        o.translate(Math.random() * 128, Math.random() * 128);
        o.fillRect(-128, -128, W + 256, H + 256);
        o.setTransform(1, 0, 0, 1, 0, 0);
      }
      const vig = has('vignette');
      if (vig) {
        const a = vig.params?.amount ?? 0.6;
        const g = o.createRadialGradient(W / 2, H / 2, Math.min(W, H) * (0.55 - a * 0.25), W / 2, H / 2, Math.hypot(W, H) / 2);
        g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, `rgba(0,0,0,${0.35 + a * 0.6})`);
        o.globalAlpha = 1; o.fillStyle = g; o.fillRect(0, 0, W, H);
      }
      o.restore();
      ctx.save(); ctx.globalAlpha = alpha; ctx.drawImage(this.off, 0, 0); ctx.restore();
    }
  }

  _chromaKey(o, params) {
    const W = this.off.width, H = this.off.height;
    const img = o.getImageData(0, 0, W, H), d = img.data;
    const hex = (params.color || '#00ff00').replace('#', '');
    const kr = parseInt(hex.slice(0, 2), 16), kg = parseInt(hex.slice(2, 4), 16), kb = parseInt(hex.slice(4, 6), 16);
    const sim = (params.similarity ?? 0.3) * 442, blend = Math.max(1, (params.blend ?? 0.08) * 442);
    for (let i = 0; i < d.length; i += 4) {
      if (!d[i + 3]) continue;
      const dist = Math.hypot(d[i] - kr, d[i + 1] - kg, d[i + 2] - kb);
      if (dist < sim) d[i + 3] = 0;
      else if (dist < sim + blend) d[i + 3] = d[i + 3] * (dist - sim) / blend;
    }
    o.putImageData(img, 0, 0);
  }

  _drawText(ctx, c, local, alpha) {
    const p = store.project, s = this.scale, W = this.canvas.width, H = this.canvas.height;
    const t = c.text || {};
    const ad = Math.max(0.05, t.animDuration ?? 0.5);
    let content = String(t.content ?? '');
    if (t.anim === 'typewriter' && content) {
      const n = content.length, steps = Math.min(n, 40);
      const dt = ad * Math.max(1, n / 12) / steps;
      const i = Math.min(steps, Math.floor(local / dt) + 1);
      content = content.slice(0, Math.round(n * i / steps));
    }
    let size = (t.size ?? 72) * s;
    if (t.anim === 'pop' && local < ad) {
      const q = clamp(local / ad, 0, 1);
      size *= 0.3 + 0.7 * (1 + 2.70158 * Math.pow(q - 1, 3) + 1.70158 * Math.pow(q - 1, 2));
    }
    let yOff = 0;
    if ((t.anim === 'slideup' || t.anim === 'slidedown') && local < ad) {
      yOff = (t.anim === 'slideup' ? 1 : -1) * H * 0.08 * (1 - easeVal(local / ad, 'easeout'));
    }
    const kx = kfValue(c.keyframes?.x, local, c.transform?.x || 0) * s;
    const ky = kfValue(c.keyframes?.y, local, c.transform?.y || 0) * s;
    ctx.font = `${t.italic ? 'italic ' : ''}${t.bold ? 700 : 400} ${Math.max(1, size)}px "${t.font || 'Segoe UI'}"`;
    ctx.textBaseline = 'alphabetic';
    const lines = content.split('\n');
    const lh = size * (t.lineSpacing ?? 1.15);
    const widths = lines.map(l => ctx.measureText(l).width);
    const bw = Math.max(1, ...widths);
    const bh = lh * (lines.length - 1) + size;
    const cx = (t.x ?? 0.5) * W + kx, cy = (t.y ?? 0.5) * H + yOff + ky;
    const left = cx - bw / 2, top = cy - bh / 2;
    ctx.globalAlpha = alpha;
    if (t.bg) {
      const pad = size * 0.35;
      ctx.fillStyle = hexA(t.bg, t.bgOpacity ?? 0.6);
      ctx.fillRect(left - pad, top - pad, bw + pad * 2, bh + pad * 2);
    }
    const asc = size * 0.8;
    lines.forEach((line, i) => {
      const w = widths[i];
      const lx = t.align === 'left' ? left : t.align === 'right' ? left + bw - w : cx - w / 2;
      const ly = top + i * lh + asc;
      if (t.glow) { ctx.save(); ctx.shadowColor = t.color || '#fff'; ctx.shadowBlur = 28 * s; ctx.fillStyle = t.color || '#fff'; ctx.fillText(line, lx, ly); ctx.restore(); }
      if (t.shadow) { ctx.save(); ctx.fillStyle = 'rgba(0,0,0,.55)'; ctx.fillText(line, lx + 4 * s, ly + 4 * s); ctx.restore(); }
      if (t.stroke > 0) { ctx.lineJoin = 'round'; ctx.lineWidth = t.stroke * 2 * s; ctx.strokeStyle = t.strokeColor || '#000'; ctx.strokeText(line, lx, ly); }
      ctx.fillStyle = t.color || '#fff';
      ctx.fillText(line, lx, ly);
    });
  }

  _makeNoise() {
    const c = document.createElement('canvas'); c.width = c.height = 128;
    const x = c.getContext('2d'); const d = x.createImageData(128, 128);
    for (let i = 0; i < d.data.length; i += 4) { const v = Math.random() * 255; d.data[i] = d.data[i + 1] = d.data[i + 2] = v; d.data[i + 3] = 255; }
    x.putImageData(d, 0, 0); return c;
  }
}

function hexA(hex, a) {
  const h = (hex || '#000').replace('#', '');
  return `rgba(${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)},${a})`;
}
