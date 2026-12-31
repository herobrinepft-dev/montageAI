// Timeline multipiste interactive
import { store } from './store.js';
import { assetUrl, upload } from './api.js';
import { $, h, icon, clamp, fmtTC, showMenu, toast, debounce, rangeFill } from './util.js';

const RULER_H = 30;
const TYPE_COLORS = { video: 'var(--c-video)', image: 'var(--c-image)', audio: 'var(--c-audio)', text: 'var(--c-text)', color: 'var(--c-color)' };
const waveCache = new Map();   // mediaId -> {rate, peaks}

export class Timeline {
  constructor(root, actions) {
    this.root = root;
    this.actions = actions;
    this.build();
    store.on('project', () => this.render());
    store.on('selection', () => this.paintSelection());
    store.on('time', ({ src }) => { this.updatePlayhead(); if (src === 'play') this.autoScroll(); });
  }

  // ------------------------------------------------------------------ structure
  build() {
    this.root.innerHTML = '';
    const tb = h('div', { class: 'tl-toolbar' });
    const tool = (name, ic, title) => h('button', { class: 'icon-btn tool-btn', 'data-tool': name, title, html: icon(ic), onclick: () => this.setTool(name) });
    this.zoomInput = rangeFill(h('input', { type: 'range', min: 8, max: 600, step: 1, value: store.pps, oninput: (e) => this.setZoom(+e.target.value) }));
    tb.append(
      tool('select', 'cursor', 'Sélection (V)'), tool('razor', 'razor', 'Rasoir (C)'),
      h('div', { class: 'sep' }),
      this.snapBtn = h('button', { class: 'icon-btn on', title: 'Magnétisme (N)', html: icon('magnet'), onclick: () => this.toggleSnap() }),
      this.rippleBtn = h('button', { class: 'icon-btn', title: 'Mode ripple (les suppressions referment les trous)', html: icon('ripple'), onclick: () => { store.ripple = !store.ripple; this.rippleBtn.classList.toggle('on', store.ripple); } }),
      h('div', { class: 'sep' }),
      h('button', { class: 'icon-btn', title: 'Couper à la tête de lecture (S)', html: icon('split'), onclick: () => this.actions.splitAtPlayhead() }),
      h('button', { class: 'icon-btn', title: 'Supprimer la sélection (Suppr)', html: icon('trash'), onclick: () => this.actions.deleteSelection() }),
      h('button', { class: 'icon-btn', title: 'Ajouter un marqueur (M)', html: icon('marker'), onclick: () => this.actions.addMarker() }),
      h('button', { class: 'icon-btn', title: 'Fermer les espaces vides', html: icon('gap'), onclick: () => store.run('close_gaps') }),
      h('div', { class: 'sep' }),
      h('button', { class: 'btn small', html: `${icon('plus')} Piste`, onclick: (e) => {
        const r = e.currentTarget.getBoundingClientRect();
        showMenu(r.left, r.bottom + 4, [
          { label: 'Piste vidéo', icon: 'film', action: () => store.run('add_track', { kind: 'video' }) },
          { label: 'Piste audio', icon: 'music', action: () => store.run('add_track', { kind: 'audio' }) },
          { label: 'Piste texte', icon: 'text', action: () => store.run('add_track', { kind: 'text' }) },
        ]);
      } }),
      h('div', { class: 'zoom' },
        h('button', { class: 'icon-btn', title: 'Ajuster à la fenêtre', html: icon('fit'), onclick: () => this.zoomFit() }),
        this.zoomInput));
    const main = h('div', { class: 'tl-main' });
    this.heads = h('div', { class: 'tl-heads' }, h('div', { class: 'tl-corner' }, h('span', { class: 'dim', style: { fontSize: '11px', fontWeight: 700 } }, 'PISTES')));
    this.headsInner = h('div', { class: 'tl-heads-inner' });
    this.heads.append(this.headsInner);
    this.scroll = h('div', { class: 'tl-scroll' });
    this.content = h('div', { class: 'tl-content' });
    this.ruler = h('div', { class: 'tl-ruler' });
    this.rulerCanvas = h('canvas');
    this.inout = h('div', { class: 'tl-inout', hidden: true });
    this.markersEl = h('div');
    this.ruler.append(this.rulerCanvas, this.inout, this.markersEl);
    this.lanes = h('div', { class: 'tl-lanes' });
    this.playhead = h('div', { class: 'tl-playhead' });
    this.snapLine = h('div', { class: 'tl-snapline', hidden: true });
    this.razorLine = h('div', { class: 'razor-line', hidden: true });
    this.content.append(this.ruler, this.lanes, this.playhead, this.snapLine, this.razorLine);
    this.scroll.append(this.content);
    main.append(this.heads, this.scroll);
    this.root.append(tb, main);
    this.setTool('select');

    this.scroll.addEventListener('scroll', () => { this.headsInner.style.transform = `translateY(${-this.scroll.scrollTop}px)`; this.drawRuler(); });
    this.scroll.addEventListener('wheel', (e) => this.onWheel(e), { passive: false });
    this.ruler.addEventListener('pointerdown', (e) => this.onRulerDown(e));
    this.playhead.addEventListener('pointerdown', (e) => this.onRulerDown(e));
    this.lanes.addEventListener('pointerdown', (e) => this.onLaneDown(e));
    this.lanes.addEventListener('contextmenu', (e) => this.onContext(e));
    this.lanes.addEventListener('pointermove', (e) => this.onHover(e));
    this.lanes.addEventListener('pointerleave', () => { this.razorLine.hidden = true; });
    this.lanes.addEventListener('dragover', (e) => this.onDragOver(e));
    this.lanes.addEventListener('dragleave', () => this.clearDrop());
    this.lanes.addEventListener('drop', (e) => this.onDrop(e));
    new ResizeObserver(() => { this.layoutWidth(); this.drawRuler(); }).observe(this.scroll);
  }

  setTool(t) {
    store.tool = t;
    this.root.querySelectorAll('.tool-btn').forEach(b => b.classList.toggle('on', b.dataset.tool === t));
    this.scroll.classList.toggle('razor', t === 'razor');
  }
  toggleSnap() { store.snap = !store.snap; this.snapBtn.classList.toggle('on', store.snap); }
  setZoom(pps, anchorTime = null) {
    const oldPps = store.pps;
    store.pps = clamp(pps, 4, 800);
    this.zoomInput.value = store.pps; this.zoomInput.style.setProperty('--p', ((store.pps - 8) / (600 - 8) * 100) + '%');
    const at = anchorTime ?? store.time;
    const screenX = at * oldPps - this.scroll.scrollLeft;
    this.render();
    this.scroll.scrollLeft = at * store.pps - screenX;
    document.getElementById('sb-zoom').textContent = `Zoom ${Math.round(store.pps)} px/s`;
  }
  zoomFit() {
    const w = this.scroll.clientWidth - 40;
    this.setZoom(w / Math.max(20, store.duration * 1.05), 0);
    this.scroll.scrollLeft = 0;
  }
  timeAt(clientX) {
    const r = this.lanes.getBoundingClientRect();
    return Math.max(0, (clientX - r.left) / store.pps);
  }
  layoutWidth() {
    const w = Math.max(this.scroll.clientWidth, (Math.max(store.duration, 10) + 30) * store.pps);
    this.content.style.width = w + 'px';
    this.width = w;
  }

  // ------------------------------------------------------------------ rendu
  render() {
    const p = store.project; if (!p) return;
    this.layoutWidth();
    this.headsInner.innerHTML = '';
    this.lanes.innerHTML = '';
    this.clipEls = new Map();
    for (const tr of p.tracks) {
      const hgt = tr.height || 64;
      this.headsInner.append(this.trackHead(tr, hgt));
      const lane = h('div', { class: `lane ${tr.hidden ? 'hidden-track' : ''} ${tr.locked ? 'locked-track' : ''}`, 'data-track': tr.id, style: { height: hgt + 'px' } });
      for (const c of store.clipsOn(tr.id)) lane.append(this.clipEl(c, tr));
      this.lanes.append(lane);
    }
    const spacer = h('div', { style: { height: '60px' } });
    this.lanes.append(spacer);
    this.drawRuler();
    this.renderMarkers();
    this.updatePlayhead();
    this.paintSelection();
  }

  trackHead(tr, hgt) {
    const btn = (ic, on, title, fn) => h('button', { class: on ? 'on' : '', title, html: icon(ic), onclick: (e) => { e.stopPropagation(); fn(); } });
    const color = { video: 'var(--c-video)', audio: 'var(--c-audio)', text: 'var(--c-text)' }[tr.kind];
    const name = h('div', { class: 'tname', title: tr.name }, tr.name);
    name.addEventListener('dblclick', () => {
      const inp = h('input', { type: 'text', value: tr.name });
      name.replaceChildren(inp); inp.focus(); inp.select();
      const done = () => { if (inp.value && inp.value !== tr.name) store.run('update_track', { track_id: tr.id, props: { name: inp.value } }); else this.render(); };
      inp.addEventListener('blur', done); inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') inp.blur(); if (e.key === 'Escape') { inp.value = tr.name; inp.blur(); } e.stopPropagation(); });
    });
    const el = h('div', { class: `th ${tr.locked ? 'locked' : ''}`, style: { height: hgt + 'px' } },
      h('div', { class: 'tcolor', style: { background: color } }), name,
      h('div', { class: 'tbtns' },
        tr.kind !== 'audio' ? btn(tr.hidden ? 'eyeoff' : 'eye', tr.hidden, 'Masquer la piste', () => store.run('update_track', { track_id: tr.id, props: { hidden: !tr.hidden } })) : null,
        tr.kind !== 'text' ? btn(tr.muted ? 'mute' : 'vol', tr.muted, 'Couper le son', () => store.run('update_track', { track_id: tr.id, props: { muted: !tr.muted } })) : null,
        btn(tr.locked ? 'lock' : 'unlock', tr.locked, 'Verrouiller', () => store.run('update_track', { track_id: tr.id, props: { locked: !tr.locked } }))));
    el.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      const idx = store.project.tracks.indexOf(tr);
      showMenu(e.clientX, e.clientY, [
        { label: 'Renommer', action: () => name.dispatchEvent(new Event('dblclick')) },
        { label: 'Monter', disabled: idx === 0, action: () => store.run('move_track', { track_id: tr.id, index: idx - 1 }) },
        { label: 'Descendre', disabled: idx === store.project.tracks.length - 1, action: () => store.run('move_track', { track_id: tr.id, index: idx + 1 }) },
        { label: 'Hauteur : compacte', action: () => store.run('update_track', { track_id: tr.id, props: { height: 40 } }) },
        { label: 'Hauteur : normale', action: () => store.run('update_track', { track_id: tr.id, props: { height: 64 } }) },
        { label: 'Hauteur : grande', action: () => store.run('update_track', { track_id: tr.id, props: { height: 96 } }) },
        '-',
        { label: 'Sélectionner tous les clips', action: () => store.select(store.clipsOn(tr.id).map(c => c.id)) },
        { label: 'Supprimer la piste', icon: 'trash', danger: true, action: () => store.run('remove_track', { track_id: tr.id }) },
      ]);
    });
    return el;
  }

  clipEl(c, tr) {
    const p = store.project, pps = store.pps;
    const m = p.media[c.mediaId];
    const kind = m && m.generated ? 'gen' : c.type;
    const el = h('div', { class: `clip ${c.type} ${c.muted ? 'muted' : ''}`, 'data-clip': c.id,
      style: { left: c.start * pps + 'px', width: Math.max(3, c.duration * pps) + 'px', '--cc': kind === 'gen' ? 'var(--c-gen)' : TYPE_COLORS[c.type] } });
    const speed = c.speed || 1;
    if (m && m.strip && c.type === 'video') {
      const full = (m.duration / speed) * pps;
      el.append(h('div', { class: 'strip', style: { backgroundImage: `url("${assetUrl(m.id, 'strip', m.key)}")`, backgroundSize: `${full}px 100%`, backgroundPosition: `${-(c.in / speed) * pps}px 0` } }));
    } else if (m && c.type === 'image' && m.thumb) {
      el.append(h('div', { class: 'strip', style: { backgroundImage: `url("${assetUrl(m.id, 'thumb', m.key)}")`, backgroundSize: 'auto 100%', backgroundRepeat: 'repeat-x' } }));
    }
    if (m && m.hasAudio && m.waveform && (c.type === 'audio' || (c.type === 'video' && tr.height >= 56))) {
      const cv = h('canvas', { class: 'wave' });
      el.append(cv);
      this.drawWave(cv, c, m, tr);
    }
    const ic = { video: 'film', audio: 'music', image: 'image', text: 'text', color: 'palette' }[c.type];
    let label = c.type === 'text' ? (c.text?.content || '').split('\n')[0] : (c.name || m?.name || c.type);
    const tags = [];
    if (speed !== 1) tags.push(`${speed}×`);
    if (c.effects?.length) tags.push(`fx ${c.effects.length}`);
    el.append(h('div', { class: 'clabel', html: `${icon(ic)}<span>${escapeHtml(label)}</span>${tags.map(t => `<span class="ctag">${t}</span>`).join('')}` }));
    if (c.transitionIn) el.append(h('div', { class: 'trans', title: `Transition : ${c.transitionIn.type}`, style: { width: c.transitionIn.duration * pps + 'px' } }));
    if (c.fadeIn > 0) el.append(h('div', { class: 'fade-l', style: { width: c.fadeIn * pps + 'px' } }));
    if (c.fadeOut > 0) el.append(h('div', { class: 'fade-r', style: { width: c.fadeOut * pps + 'px' } }));
    const kfs = Object.values(c.keyframes || {}).flat();
    if (kfs.length) {
      const row = h('div', { class: 'kfs' });
      for (const k of kfs) if (k.t >= 0 && k.t <= c.duration) row.append(h('i', { style: { left: k.t * pps + 'px' } }));
      el.append(row);
    }
    el.append(h('div', { class: 'handle l', 'data-h': 'l' }), h('div', { class: 'handle r', 'data-h': 'r' }));
    el.title = `${label}\n${fmtTC(c.start, store.fps)} → ${fmtTC(c.start + c.duration, store.fps)} (${c.duration.toFixed(2)} s)`;
    this.clipEls.set(c.id, el);
    return el;
  }

  async drawWave(cv, c, m, tr) {
    let wf = waveCache.get(m.id);
    if (!wf) {
      try { wf = await (await fetch(assetUrl(m.id, 'waveform', m.key))).json(); waveCache.set(m.id, wf); } catch { return; }
    }
    const pps = store.pps, speed = c.speed || 1;
    const w = Math.min(16000, Math.max(2, Math.round(c.duration * pps))), hgt = Math.round((tr.height || 64) * (c.type === 'audio' ? 0.75 : 0.45));
    cv.width = w; cv.height = hgt;
    const x = cv.getContext('2d');
    x.fillStyle = c.type === 'audio' ? 'rgba(255,255,255,.75)' : 'rgba(255,255,255,.55)';
    const vol = Math.min(2, (c.muted ? 0 : (c.volume ?? 1)));
    for (let px = 0; px < w; px++) {
      const srcT = c.in + (px / pps) * speed;
      const i = Math.floor(srcT * wf.rate);
      const i2 = Math.max(i + 1, Math.floor((c.in + ((px + 1) / pps) * speed) * wf.rate));
      let mx = 0;
      for (let k = i; k < i2 && k < wf.peaks.length; k++) mx = Math.max(mx, wf.peaks[k]);
      const a = (mx / 255) * vol * hgt * 0.95;
      x.fillRect(px, (hgt - a) / 2, 1, Math.max(1, a));
    }
  }

  paintSelection() {
    if (!this.clipEls) return;
    for (const [id, el] of this.clipEls) el.classList.toggle('sel', store.selection.has(id));
  }

  drawRuler() {
    const cv = this.rulerCanvas, dpr = devicePixelRatio || 1;
    const vw = this.scroll.clientWidth, x0 = this.scroll.scrollLeft;
    cv.style.left = x0 + 'px'; cv.style.width = vw + 'px';
    cv.width = vw * dpr; cv.height = RULER_H * dpr;
    const ctx = cv.getContext('2d');
    ctx.scale(dpr, dpr);
    const cs = getComputedStyle(document.documentElement);
    ctx.strokeStyle = cs.getPropertyValue('--line2'); ctx.fillStyle = cs.getPropertyValue('--muted');
    ctx.font = '10px Segoe UI';
    const pps = store.pps;
    const steps = [1 / store.fps, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
    const major = steps.find(s => s * pps >= 80) || 600;
    const minor = steps.slice().reverse().find(s => s < major && s * pps >= 8) || major / 5;
    const t0 = x0 / pps, t1 = (x0 + vw) / pps;
    ctx.beginPath();
    for (let t = Math.floor(t0 / minor) * minor; t <= t1; t += minor) {
      const x = Math.round(t * pps - x0) + 0.5;
      const isMajor = Math.abs(t / major - Math.round(t / major)) < 1e-6;
      ctx.moveTo(x, RULER_H); ctx.lineTo(x, isMajor ? 12 : 22);
      if (isMajor) ctx.fillText(rulerLabel(t, major, store.fps), x + 3, 10);
    }
    ctx.stroke();
    const p = store.project;
    if (p && p.inPoint != null) {
      const a = p.inPoint, b = p.outPoint ?? store.duration;
      this.inout.hidden = false;
      this.inout.style.left = a * pps + 'px'; this.inout.style.width = Math.max(2, (b - a) * pps) + 'px';
    } else this.inout.hidden = true;
  }

  renderMarkers() {
    this.markersEl.innerHTML = '';
    for (const mk of store.project.markers || []) {
      const el = h('div', { class: 'marker', title: mk.label || 'Marqueur', style: { left: mk.t * store.pps + 'px', background: mk.color || '#ffb400' } });
      el.addEventListener('pointerdown', (e) => { e.stopPropagation(); store.setTime(mk.t); });
      el.addEventListener('contextmenu', (e) => {
        e.preventDefault(); e.stopPropagation();
        showMenu(e.clientX, e.clientY, [
          { label: 'Renommer', action: () => { const l = prompt('Nom du marqueur', mk.label); if (l != null) store.run('remove_marker', { marker_id: mk.id }).then(() => store.run('add_marker', { time: mk.t, label: l, color: mk.color })); } },
          { label: 'Supprimer', danger: true, icon: 'trash', action: () => store.run('remove_marker', { marker_id: mk.id }) },
        ]);
      });
      this.markersEl.append(el);
      if (mk.label) this.markersEl.append(h('div', { class: 'marker-label', style: { left: mk.t * store.pps + 'px' } }, mk.label));
    }
  }

  updatePlayhead() { this.playhead.style.left = store.time * store.pps + 'px'; }
  autoScroll() {
    const x = store.time * store.pps, l = this.scroll.scrollLeft, w = this.scroll.clientWidth;
    if (x > l + w - 60 || x < l) this.scroll.scrollLeft = x - 80;
  }

  // ------------------------------------------------------------------ interactions
  onWheel(e) {
    if (e.ctrlKey || e.altKey) {
      e.preventDefault();
      const t = this.timeAt(e.clientX);
      this.setZoom(store.pps * (e.deltaY < 0 ? 1.15 : 1 / 1.15), t);
    } else if (e.shiftKey) {
      e.preventDefault();
      this.scroll.scrollLeft += e.deltaY;
    }
  }

  onRulerDown(e) {
    e.preventDefault();
    const move = (ev) => store.setTime(this.timeAt(ev.clientX));
    move(e);
    const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); };
    addEventListener('pointermove', move); addEventListener('pointerup', up);
  }

  snapCandidates(exclude) {
    const pts = [0, store.time];
    for (const c of Object.values(store.project.clips)) {
      if (exclude.has(c.id)) continue;
      pts.push(c.start, c.start + c.duration);
    }
    for (const mk of store.project.markers || []) pts.push(mk.t);
    return pts;
  }
  snap(t, cands, edges = [0]) {
    if (!store.snap) return { t, line: null };
    const thr = 9 / store.pps;
    let best = null;
    for (const off of edges) for (const p of cands) {
      const d = Math.abs(t + off - p);
      if (d < thr && (!best || d < best.d)) best = { d, t: p - off, line: p };
    }
    return best ? { t: best.t, line: best.line } : { t, line: null };
  }
  showSnap(line) {
    if (line == null) { this.snapLine.hidden = true; return; }
    this.snapLine.hidden = false; this.snapLine.style.left = line * store.pps + 'px';
  }

  laneAt(clientY) {
    for (const lane of this.lanes.querySelectorAll('.lane')) {
      const r = lane.getBoundingClientRect();
      if (clientY >= r.top && clientY < r.bottom) return lane;
    }
    return null;
  }

  onHover(e) {
    if (store.tool === 'razor') {
      this.razorLine.hidden = false;
      const t = Math.round(this.timeAt(e.clientX) * store.fps) / store.fps;
      this.razorLine.style.left = t * store.pps + 'px';
    }
  }

  onLaneDown(e) {
    if (e.button === 2) return;
    const clipEl = e.target.closest('.clip');
    if (!clipEl) {
      if (!e.shiftKey && !e.ctrlKey) store.select([]);
      return this.marquee(e);
    }
    const id = clipEl.dataset.clip;
    const c = store.clip(id);
    if (store.tool === 'razor') {
      const t = Math.round(this.timeAt(e.clientX) * store.fps) / store.fps;
      store.run('split_clip', { clip_id: id, time: t });
      return;
    }
    if (e.ctrlKey || e.shiftKey) { store.select(id, true); return; }
    if (!store.selection.has(id)) store.select(id);
    const handle = e.target.dataset.h;
    if (handle) return this.trim(e, c, clipEl, handle);
    this.move(e, c);
  }

  marquee(e) {
    const r0 = this.content.getBoundingClientRect();
    const x0 = e.clientX - r0.left, y0 = e.clientY - r0.top;
    const box = h('div', { class: 'tl-marquee' });
    let started = false;
    const move = (ev) => {
      const x1 = ev.clientX - r0.left, y1 = ev.clientY - r0.top;
      if (!started && Math.hypot(x1 - x0, y1 - y0) < 4) return;
      if (!started) { started = true; this.content.append(box); }
      const L = Math.min(x0, x1), T = Math.min(y0, y1), Wd = Math.abs(x1 - x0), Hd = Math.abs(y1 - y0);
      Object.assign(box.style, { left: L + 'px', top: T + 'px', width: Wd + 'px', height: Hd + 'px' });
      const br = box.getBoundingClientRect();
      const ids = [];
      for (const [id, el] of this.clipEls) {
        const cr = el.getBoundingClientRect();
        if (cr.right > br.left && cr.left < br.right && cr.bottom > br.top && cr.top < br.bottom) ids.push(id);
      }
      store.select(ids, e.shiftKey || e.ctrlKey);
    };
    const up = (ev) => {
      removeEventListener('pointermove', move); removeEventListener('pointerup', up);
      if (!started) store.setTime(this.timeAt(ev.clientX));
      box.remove();
    };
    addEventListener('pointermove', move); addEventListener('pointerup', up);
  }

  move(e, c) {
    const ids = [...store.selection];
    const origins = ids.map(id => ({ id, start: store.clip(id).start, track: store.clip(id).trackId }));
    const exclude = new Set(ids);
    const cands = this.snapCandidates(exclude);
    const minStart = Math.min(...origins.map(o => o.start));
    const sx = e.clientX;
    let dt = 0, targetLane = null, dragging = false;
    const els = ids.map(id => this.clipEls.get(id));
    const move = (ev) => {
      if (!dragging && Math.abs(ev.clientX - sx) < 3 && !this.laneChanged(ev, c)) return;
      dragging = true;
      els.forEach(el => el && el.classList.add('dragging'));
      let raw = (ev.clientX - sx) / store.pps;
      raw = Math.max(raw, -minStart);
      const s = this.snap(c.start + raw, cands, [0, c.duration]);
      dt = s.t - c.start;
      this.showSnap(s.line);
      origins.forEach((o, i) => { if (els[i]) els[i].style.left = (o.start + dt) * store.pps + 'px'; });
      // changement de piste (clip unique)
      if (ids.length === 1) {
        const lane = this.laneAt(ev.clientY);
        const tr = lane && store.track(lane.dataset.track);
        const compatible = tr && !tr.locked && ((c.type === 'audio') === (tr.kind === 'audio'));
        if (compatible && lane !== els[0].parentElement) { lane.append(els[0]); }
        targetLane = compatible ? lane : targetLane;
      }
    };
    const up = () => {
      removeEventListener('pointermove', move); removeEventListener('pointerup', up);
      this.showSnap(null);
      if (!dragging) return;
      const moves = origins.map(o => ({ clip_id: o.id, start: Math.max(0, o.start + dt), track_id: ids.length === 1 && targetLane ? targetLane.dataset.track : undefined }));
      store.run('move_clips', { moves }).catch(() => this.render());
    };
    addEventListener('pointermove', move); addEventListener('pointerup', up);
  }
  laneChanged(ev, c) { const lane = this.laneAt(ev.clientY); return lane && lane.dataset.track !== c.trackId; }

  trim(e, c, el, side) {
    e.stopPropagation();
    const m = store.media(c.mediaId);
    const speed = c.speed || 1;
    const cands = this.snapCandidates(new Set([c.id]));
    const sx = e.clientX;
    const minD = 1 / store.fps;
    let ns = c.start, ne = c.start + c.duration;
    const limited = m && (c.type === 'video' || c.type === 'audio');
    const minStart = limited ? c.start - c.in / speed : 0;
    const maxEnd = limited ? c.start + (m.duration - c.in) / speed : Infinity;
    const move = (ev) => {
      const d = (ev.clientX - sx) / store.pps;
      if (side === 'l') {
        let t = clamp(c.start + d, Math.max(0, minStart), c.start + c.duration - minD);
        const s = this.snap(t, cands); t = clamp(s.t, Math.max(0, minStart), c.start + c.duration - minD); this.showSnap(s.line);
        ns = t;
      } else {
        let t = clamp(c.start + c.duration + d, c.start + minD, maxEnd);
        const s = this.snap(t, cands); t = clamp(s.t, c.start + minD, maxEnd); this.showSnap(s.line);
        ne = t;
      }
      el.style.left = ns * store.pps + 'px';
      el.style.width = (ne - ns) * store.pps + 'px';
    };
    const up = () => {
      removeEventListener('pointermove', move); removeEventListener('pointerup', up);
      this.showSnap(null);
      if (Math.abs(ns - c.start) > 1e-6 || Math.abs(ne - c.start - c.duration) > 1e-6)
        store.run('trim_clip', { clip_id: c.id, start: ns, end: ne }).catch(() => this.render());
    };
    addEventListener('pointermove', move); addEventListener('pointerup', up);
  }

  onContext(e) {
    e.preventDefault();
    const clipEl = e.target.closest('.clip');
    const t = this.timeAt(e.clientX);
    if (!clipEl) {
      const lane = e.target.closest('.lane');
      const tr = lane && store.track(lane.dataset.track);
      return showMenu(e.clientX, e.clientY, [
        { label: 'Ajouter un texte ici', icon: 'text', action: () => store.run('add_text', { content: 'Texte', start: t, track_id: tr?.kind === 'text' ? tr.id : undefined }) },
        { label: 'Ajouter un plan de couleur', icon: 'palette', action: () => store.run('add_color', { color: '#101018', start: t, track_id: tr?.kind === 'video' ? tr.id : undefined }) },
        { label: 'Ajouter un marqueur', icon: 'marker', action: () => store.run('add_marker', { time: t }) },
        '-',
        { label: 'Fermer les espaces de la piste', icon: 'gap', action: () => store.run('close_gaps', { track_id: tr?.id }) },
        { label: 'Point d\'entrée ici', action: () => store.run('set_in_out', { in_point: t, out_point: store.project.outPoint }) },
        { label: 'Point de sortie ici', action: () => store.run('set_in_out', { in_point: store.project.inPoint ?? 0, out_point: t }) },
        { label: 'Effacer entrée/sortie', action: () => store.run('set_in_out', {}) },
      ]);
    }
    const id = clipEl.dataset.clip;
    if (!store.selection.has(id)) store.select(id);
    const c = store.clip(id);
    const m = store.media(c.mediaId);
    const av = c.type === 'video' || c.type === 'audio';
    this.actions.clipMenu(e.clientX, e.clientY, c, m, t, av);
  }

  // ------------------------------------------------------------------ glisser-déposer
  dragPayload(e) {
    for (const type of ['x-media', 'x-effect', 'x-look', 'x-transition', 'x-textpreset'])
      if (e.dataTransfer.types.includes('application/' + type)) return type;
    if (e.dataTransfer.types.includes('Files')) return 'files';
    return null;
  }
  onDragOver(e) {
    const kind = this.dragPayload(e); if (!kind) return;
    e.preventDefault(); e.stopPropagation();
    e.dataTransfer.dropEffect = 'copy';
    this.clearDrop();
    const lane = this.laneAt(e.clientY);
    if (['x-effect', 'x-look', 'x-transition'].includes(kind)) {
      const ce = e.target.closest('.clip'); if (ce) ce.classList.add('sel');
    } else if (lane) lane.classList.add('drop-ok');
    const s = this.snap(this.timeAt(e.clientX), this.snapCandidates(new Set()));
    this.showSnap(s.line);
  }
  clearDrop() { this.lanes.querySelectorAll('.drop-ok').forEach(l => l.classList.remove('drop-ok')); this.showSnap(null); this.paintSelection(); }
  async onDrop(e) {
    const kind = this.dragPayload(e); if (!kind) return;
    e.preventDefault(); e.stopPropagation();
    this.clearDrop();
    const lane = this.laneAt(e.clientY);
    const tr = lane && store.track(lane.dataset.track);
    const t = this.snap(this.timeAt(e.clientX), this.snapCandidates(new Set())).t;
    const clipEl = e.target.closest('.clip');
    const data = kind === 'files' ? null : e.dataTransfer.getData('application/' + kind);
    if (kind === 'x-media') {
      const m = store.media(data); if (!m) return;
      const audio = m.kind === 'audio';
      const ok = tr && (tr.kind === 'audio') === audio && tr.kind !== 'text';
      store.run('add_clip', { media_id: data, start: t, track_id: ok ? tr.id : undefined }).then(r => store.select(r.clipId));
    } else if (kind === 'x-effect' && clipEl) {
      store.run('add_effect', { clip_ids: [clipEl.dataset.clip], effect: data });
    } else if (kind === 'x-look' && clipEl) {
      store.run('apply_look', { clip_ids: [clipEl.dataset.clip], look: data });
    } else if (kind === 'x-transition' && clipEl) {
      store.run('set_transition', { clip_id: clipEl.dataset.clip, type: data, duration: +(localStorage.trDur || 0.6) });
    } else if (kind === 'x-textpreset') {
      store.run('add_text', { content: store.catalog.textPresetsFull[data].text.content, start: t, preset: data, track_id: tr?.kind === 'text' ? tr.id : undefined });
    } else if (kind === 'files') {
      for (const f of e.dataTransfer.files) {
        try { const r = await upload(f); for (const mid of r.mediaIds) await store.run('add_clip', { media_id: mid, start: t }); }
        catch (err) { toast(err.message, 'error'); }
      }
    }
  }
}

function rulerLabel(t, step, fps) {
  const m = Math.floor(t / 60), s = Math.floor(t % 60);
  if (step < 1) { const f = Math.round((t % 1) * fps); return `${m}:${String(s).padStart(2, '0')}:${String(f).padStart(2, '0')}`; }
  return `${m}:${String(s).padStart(2, '0')}`;
}
function escapeHtml(s) { return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
