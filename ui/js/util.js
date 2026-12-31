// Utilitaires communs à l'interface
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') {
      for (const [sk, sv] of Object.entries(v)) {
        if (sv == null) continue;
        if (sk.startsWith('--')) el.style.setProperty(sk, sv); else el.style[sk] = sv;
      }
    }
    else if (k === 'html') el.innerHTML = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
export const lerp = (a, b, t) => a + (b - a) * t;

export function fmtTC(t, fps = 30) {
  t = Math.max(0, t || 0);
  const f = Math.floor((t % 1) * fps + 1e-6);
  const s = Math.floor(t) % 60, m = Math.floor(t / 60) % 60, hh = Math.floor(t / 3600);
  const p = (n) => String(n).padStart(2, '0');
  return `${p(hh)}:${p(m)}:${p(s)}:${p(f)}`;
}
export function fmtDur(t) {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60), s = t % 60;
  return m ? `${m}:${String(Math.floor(s)).padStart(2, '0')}` : `${s.toFixed(1)} s`;
}

export function debounce(fn, ms) {
  let id;
  const d = (...a) => { clearTimeout(id); id = setTimeout(() => fn(...a), ms); };
  d.flush = (...a) => { clearTimeout(id); fn(...a); };
  return d;
}
export function throttle(fn, ms) {
  let last = 0, timer;
  return (...a) => {
    const now = performance.now();
    clearTimeout(timer);
    if (now - last >= ms) { last = now; fn(...a); }
    else timer = setTimeout(() => { last = performance.now(); fn(...a); }, ms - (now - last));
  };
}

export const ICONS = {
  media: '<path d="M3 6h18v12H3z"/><path d="M10 9.5v5l4-2.5z"/>',
  fx: '<path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/><circle cx="12" cy="12" r="3"/>',
  transition: '<rect x="3" y="6" width="8" height="12" rx="1"/><rect x="13" y="6" width="8" height="12" rx="1"/><path d="M9 12h6"/>',
  text: '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>',
  cube: '<path d="M12 2l9 5v10l-9 5-9-5V7z"/><path d="M12 22V12M3 7l9 5 9-5"/>',
  ai: '<path d="M12 2l2.2 5.6L20 10l-5.8 2.4L12 18l-2.2-5.6L4 10l5.8-2.4z"/><path d="M19 16l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeoff: '<path d="M3 3l18 18M10.6 10.6a2 2 0 002.8 2.8M9.9 5.1A9.8 9.8 0 0112 5c6.5 0 10 7 10 7a17 17 0 01-3.2 4M6.6 6.6A17 17 0 002 12s3.5 7 10 7a9.7 9.7 0 005.4-1.6"/>',
  vol: '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9a4 4 0 010 6"/>',
  mute: '<path d="M4 9h4l5-4v14l-5-4H4zM17 9l5 6M22 9l-5 6"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/>',
  unlock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 017.5-2"/>',
  cursor: '<path d="M5 3l14 8-6 2-2 6z"/>',
  razor: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M8.1 8.1L20 20M8.1 15.9L20 4"/>',
  magnet: '<path d="M6 3v8a6 6 0 0012 0V3h-4v8a2 2 0 01-4 0V3z"/><path d="M6 7h4M14 7h4"/>',
  ripple: '<path d="M3 12h4l3-6 4 12 3-6h4"/>',
  scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M8.1 8.1L20 20M8.1 15.9L20 4"/>',
  undo: '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 010 12h-3"/>',
  redo: '<path d="M15 14l5-5-5-5"/><path d="M20 9H10a6 6 0 000 12h3"/>',
  marker: '<path d="M5 3h14v13l-7 5-7-5z"/>',
  fit: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
  music: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  film: '<rect x="2" y="3" width="20" height="18" rx="2"/><path d="M7 3v18M17 3v18M2 8h5M2 16h5M17 8h5M17 16h5"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/>',
  folder: '<path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>',
  save: '<path d="M5 3h11l5 5v11a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2z"/><path d="M7 3v6h8M7 21v-7h10v7"/>',
  download: '<path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 012-2h10"/>',
  split: '<path d="M12 3v18M8 7l-4 5 4 5M16 7l4 5-4 5"/>',
  wand: '<path d="M15 4V2M15 16v-2M8 9h2M20 9h2M17.8 11.8L19 13M17.8 6.2L19 5M3 21l9-9M12.2 6.2L11 5"/>',
  sub: '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 13h4M14 13h4M6 16h8"/>',
  diamond: '<path d="M12 3l9 9-9 9-9-9z"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  chev: '<path d="M6 9l6 6 6-6"/>',
  play: '<path d="M8 5v14l11-7z"/>',
  link: '<path d="M10 13a5 5 0 007.5.5l3-3a5 5 0 00-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 00-7.5-.5l-3 3a5 5 0 007 7l1.7-1.7"/>',
  sparkle: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6"/>',
  layers: '<path d="M12 2l10 6-10 6L2 8z"/><path d="M2 16l10 6 10-6M2 12l10 6 10-6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  keyboard: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  palette: '<circle cx="13.5" cy="6.5" r="1"/><circle cx="17.5" cy="10.5" r="1"/><circle cx="8.5" cy="7.5" r="1"/><circle cx="6.5" cy="12.5" r="1"/><path d="M12 2a10 10 0 000 20 2 2 0 002-2v-.5a2 2 0 012-2h2a4 4 0 004-4C22 6.5 17.5 2 12 2z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
  check: '<path d="M5 12l5 5L20 7"/>',
  refresh: '<path d="M21 12a9 9 0 11-3-6.7L21 8M21 3v5h-5"/>',
  mic: '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0014 0M12 17v4M8 21h8"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 9h6v6H9zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  blender: '<circle cx="14" cy="13" r="6"/><circle cx="14" cy="13" r="2.2"/><path d="M8.5 9.5L3 6M9 13H2M10 16.5L5 20"/>',
  motion: '<path d="M4 17c3-8 6-8 8-4s5 4 8-4"/><circle cx="4" cy="17" r="1.6"/><circle cx="20" cy="9" r="1.6"/><path d="M3 21h18"/>',
  gap: '<path d="M4 6v12M20 6v12M8 12h8M10 9l-2 3 2 3M14 9l2 3-2 3"/>',
};
export const icon = (name, cls = '') => `<svg class="${cls}" viewBox="0 0 24 24">${ICONS[name] || ''}</svg>`;

export function toast(message, level = 'info', ms = 3800) {
  const t = h('div', { class: `toast ${level}` }, h('div', { class: 'ti' }), h('div', {}, message));
  document.getElementById('toasts').append(t);
  setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 260); }, ms);
}

// ---- menus contextuels / déroulants
let openMenu = null;
export function closeMenus() { if (openMenu) { openMenu.remove(); openMenu = null; document.dispatchEvent(new Event('menuclosed')); } }
export function showMenu(x, y, items) {
  closeMenus();
  const m = h('div', { class: 'dropdown' });
  for (const it of items) {
    if (!it) continue;
    if (it === '-') { m.append(h('div', { class: 'sep' })); continue; }
    const mi = h('div', { class: `mi ${it.disabled ? 'disabled' : ''} ${it.danger ? 'danger' : ''}` });
    mi.innerHTML = `${it.icon ? icon(it.icon) : '<svg viewBox="0 0 24 24"></svg>'}<span>${it.label}</span>${it.kbd ? `<span class="kbd">${it.kbd}</span>` : ''}`;
    if (!it.disabled) mi.addEventListener('click', (e) => { e.stopPropagation(); closeMenus(); it.action && it.action(); });
    m.append(mi);
  }
  document.body.append(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(x, innerWidth - r.width - 6) + 'px';
  m.style.top = Math.min(y, innerHeight - r.height - 6) + 'px';
  openMenu = m;
  return m;
}
document.addEventListener('pointerdown', (e) => { if (openMenu && !openMenu.contains(e.target) && !e.target.closest('.menu-item')) closeMenus(); });

// ---- modales
export function modal({ title, body, buttons = [], wide = false, onClose } = {}) {
  const root = document.getElementById('overlay-root');
  const back = h('div', { class: 'backdrop' });
  const close = () => { back.remove(); onClose && onClose(); document.removeEventListener('keydown', esc, true); };
  const esc = (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
  document.addEventListener('keydown', esc, true);
  const foot = h('div', { class: 'modal-foot' });
  for (const b of buttons) {
    foot.append(h('button', { class: `btn ${b.primary ? 'primary' : ''} ${b.cls || ''}`, onclick: async () => { const r = b.action ? await b.action(close) : null; if (r !== false && !b.keepOpen) close(); } }, b.label));
  }
  const m = h('div', { class: `modal ${wide ? 'wide' : ''}` },
    h('div', { class: 'modal-head' }, h('h2', { html: title }), h('button', { class: 'icon-btn', html: icon('close'), onclick: close })),
    h('div', { class: 'modal-body' }, body),
    buttons.length ? foot : null);
  back.addEventListener('pointerdown', (e) => { if (e.target === back) close(); });
  back.append(m);
  root.append(back);
  return { close, el: m };
}

export function confirmBox(title, text, okLabel = 'Confirmer', danger = false) {
  return new Promise((res) => {
    let done = false;
    modal({ title, body: h('p', { style: { margin: 0, color: 'var(--muted)' } }, text),
      buttons: [{ label: 'Annuler', action: () => { done = true; res(false); } },
                { label: okLabel, primary: !danger, cls: danger ? 'danger' : '', action: () => { done = true; res(true); } }],
      onClose: () => { if (!done) res(false); } });
  });
}

export function rangeFill(input) {
  const set = () => { const p = ((input.value - input.min) / (input.max - input.min)) * 100; input.style.setProperty('--p', p + '%'); };
  input.addEventListener('input', set); set();
  return input;
}

export function easeVal(p, ease) {
  p = clamp(p, 0, 1);
  if (ease === 'ease') return p * p * (3 - 2 * p);
  if (ease === 'easein') return p * p;
  if (ease === 'easeout') return 1 - (1 - p) * (1 - p);
  return p;
}
// Interpolation de keyframes — identique au moteur FFmpeg
export function kfValue(kfs, t, def) {
  if (!kfs || !kfs.length) return def;
  if (kfs.length === 1) return kfs[0].v;
  if (t <= kfs[0].t) return kfs[0].v;
  for (let i = 0; i < kfs.length - 1; i++) {
    const a = kfs[i], b = kfs[i + 1];
    if (t < b.t) {
      if (a.ease === 'hold') return a.v;
      return a.v + (b.v - a.v) * easeVal((t - a.t) / Math.max(1e-6, b.t - a.t), a.ease || 'linear');
    }
  }
  return kfs[kfs.length - 1].v;
}

export async function copyText(t) {
  try { await navigator.clipboard.writeText(t); }
  catch { const ta = h('textarea', {}, t); document.body.append(ta); ta.select(); document.execCommand('copy'); ta.remove(); }
  toast('Copié dans le presse-papiers', 'success', 1800);
}
