// =====================================================================
// MontageAI Motion — moteur de motion design « High-End SaaS » (style TROISCOUPS)
// Rendu DÉTERMINISTE : renderAt(t) fixe l'état exact de chaque élément au temps t.
// Le même moteur sert à l'aperçu dans le logiciel et au rendu vidéo image par image.
// =====================================================================

export const PALETTE = {
  bg0: '#0A0F2D', bg1: '#1A0B3C', accent: '#4D7CFF', accent2: '#00D4FF', white: '#FFFFFF',
};

// ---------------------------------------------------------------- courbes d'animation
const clamp01 = (x) => Math.max(0, Math.min(1, x));
export const Ease = {
  linear: (x) => x,
  outCubic: (x) => 1 - Math.pow(1 - x, 3),
  outQuint: (x) => 1 - Math.pow(1 - x, 5),
  outExpo: (x) => (x >= 1 ? 1 : 1 - Math.pow(2, -10 * x)),
  inOutCubic: (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2),
  inCubic: (x) => x * x * x,
  outBack: (x) => { const c1 = 1.25, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); },
};
const P = (t, start, dur, ease = Ease.outExpo) => ease(clamp01((t - start) / Math.max(1e-6, dur)));
const lerp = (a, b, k) => a + (b - a) * k;

// ---------------------------------------------------------------- utilitaires DOM
function el(tag, cls, html) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html != null) e.innerHTML = html;
  return e;
}
function set(e, { o, x = 0, y = 0, s = 1, r = 0, blur = 0, rx = 0, ry = 0 }) {
  if (o != null) e.style.opacity = o.toFixed(4);
  const persp = rx || ry ? `perspective(1400px) rotateX(${rx}deg) rotateY(${ry}deg) ` : '';
  e.style.transform = `${persp}translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0) scale(${s.toFixed(4)}) rotate(${r.toFixed(3)}deg)`;
  e.style.filter = blur > 0.05 ? `blur(${blur.toFixed(2)}px)` : 'none';
}
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// Petit générateur pseudo-aléatoire reproductible
function rng(seed) { let s = seed >>> 0 || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

// ---------------------------------------------------------------- icônes minimalistes
export const ICONS = {
  audience: '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19a5.5 5.5 0 0111 0"/><circle cx="17" cy="9" r="2.4"/><path d="M15.5 14.2A4.5 4.5 0 0121 19"/>',
  money: '<rect x="3" y="6" width="18" height="12" rx="3"/><circle cx="12" cy="12" r="2.6"/><path d="M6.5 9.5v5M17.5 9.5v5"/>',
  time: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  clients: '<path d="M4 20v-1a5 5 0 015-5h6a5 5 0 015 5v1"/><circle cx="12" cy="8" r="3.6"/>',
  product: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12L4 7.5M12 12v9"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  spark: '<path d="M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  play: '<path d="M8 5v14l11-7z"/>',
  bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  heart: '<path d="M12 20s-7-4.4-7-10a4 4 0 017-2.6A4 4 0 0119 10c0 5.6-7 10-7 10z"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.2 3 14.8 0 18M12 3c-3 3.2-3 14.8 0 18"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2.5"/><path d="M8 11V8a4 4 0 018 0v3"/>',
  rocket: '<path d="M12 15l-3-3c1.5-4.5 4.5-8 10-9-1 5.5-4.5 8.5-9 10z"/><path d="M9 12l-4 1-1 4 4-1M12 15l-1 4-4 1"/>',
  video: '<rect x="3" y="6" width="13" height="12" rx="3"/><path d="M16 10l5-3v10l-5-3z"/>',
  ai: '<path d="M12 2l2.2 5.6L20 10l-5.8 2.4L12 18l-2.2-5.6L4 10l5.8-2.4z"/>',
};
const svg = (name, cls = 'mx-ico') => `<svg class="${cls}" viewBox="0 0 24 24">${ICONS[name] || ICONS.spark}</svg>`;

// ---------------------------------------------------------------- texte riche : **mot** => pill lumineuse
function richText(container, text) {
  // Jetons : segments **pill** et mots ; une espace n'est insérée que si le texte source en contient une
  // (pas d'espace parasite avant « . , ! ? : ; » ni après une apostrophe).
  const src = String(text ?? '');
  const re = /\*\*(.+?)\*\*|\n|[^\s*]+|\*/g;
  const units = [];
  let m, prevEnd = 0, first = true;
  while ((m = re.exec(src))) {
    const gap = src.slice(prevEnd, m.index);
    prevEnd = m.index + m[0].length;
    if (m[0] === '\n') { container.append(el('br')); first = true; continue; }
    if (!first && /\s/.test(gap)) container.append(document.createTextNode(' '));
    first = false;
    if (m[1] != null) {
      const pill = el('span', 'mx-pill', `<span class="mx-pill-glow"></span><span class="mx-pill-txt">${esc(m[1])}</span>`);
      container.append(pill);
      units.push({ el: pill, pill: true });
    } else {
      const sp = el('span', 'mx-word', esc(m[0]));
      container.append(sp);
      units.push({ el: sp, pill: false });
    }
  }
  return units;
}
function animateWords(units, t, start, stagger = 0.085, dur = 0.6) {
  units.forEach((u, i) => {
    const k = P(t, start + i * stagger, dur, Ease.outExpo);
    if (u.pill) {
      const kb = P(t, start + i * stagger, dur * 1.1, Ease.outBack);
      set(u.el, { o: k, y: (1 - k) * 22, s: lerp(0.82, 1, kb), blur: (1 - k) * 8 });
      const glow = P(t, start + i * stagger + 0.15, 0.9, Ease.outCubic);
      u.el.style.setProperty('--glow', (0.35 + 0.65 * glow * (0.85 + 0.15 * Math.sin(t * 2.4))).toFixed(3));
    } else set(u.el, { o: k, y: (1 - k) * 26, blur: (1 - k) * 10 });
  });
  return start + units.length * stagger + dur;
}

// Valeur numérique animée (« 12,4k », « 10 000 », « 87 % », « 3,2 M€ »)
function parseNumber(v) {
  const s = String(v ?? '');
  const m = s.match(/^([^\d-]*)(-?[\d\s.,]+)(.*)$/);
  if (!m) return null;
  const raw = m[2].replace(/\s/g, '');
  const dec = raw.includes(',') ? ',' : (raw.split('.').length === 2 && raw.split('.')[1].length !== 3 ? '.' : null);
  const n = parseFloat(dec === ',' ? raw.replace(/\./g, '').replace(',', '.') : raw.replace(/[.,](?=\d{3}\b)/g, ''));
  if (isNaN(n)) return null;
  const decimals = dec ? (raw.split(dec)[1] || '').length : 0;
  return { prefix: m[1], n, decimals, suffix: m[3], sep: dec || ',', group: /\d[\s.]\d{3}/.test(m[2]) };
}
function formatNumber(p, k) {
  let v = (p.n * k).toFixed(p.decimals);
  let [a, b] = v.split('.');
  if (p.group) a = a.replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  return p.prefix + a + (b ? p.sep + b : '') + p.suffix;
}
// Interrupteur / coche animés de façon déterministe (aucune transition CSS : rendu image par image fiable)
function toggleAt(row, t, ts) {
  const k = P(t, ts, 0.35, Ease.outCubic), kb = P(t, ts, 0.45, Ease.outBack);
  const sw = row.querySelector('.mx-toggle');
  if (sw) { sw.style.setProperty('--on', k.toFixed(3)); sw.style.setProperty('--knob', Math.max(0, kb).toFixed(3)); }
}
function checkAt(row, t, ts) {
  const c = row.querySelector('.mx-check');
  c.style.setProperty('--on', P(t, ts, 0.3, Ease.outCubic).toFixed(3));
  c.style.setProperty('--pop', P(t, ts, 0.45, Ease.outBack).toFixed(3));
}
function countUp(e, value, k) {
  const p = parseNumber(value);
  e.textContent = p ? formatNumber(p, k) : String(value ?? '');
}

// ---------------------------------------------------------------- MODÈLES
// Chaque modèle : { label, desc, duration, fields, build(root, props, ctx) -> update(localT, dur) }
export const TEMPLATES = {
  hook: {
    label: 'Accroche', desc: 'Titre percutant mot par mot, mots-clés en pills lumineuses.', duration: 3.2,
    fields: [
      { key: 'kicker', label: 'Surtitre', type: 'text', default: 'MontageAI Studio' },
      { key: 'text', label: 'Titre (**mot** = pill)', type: 'textarea', default: 'Le montage vidéo **réinventé** par l’**IA**.' },
    ],
    build(root, p) {
      const wrap = el('div', 'mx-center mx-col');
      const kicker = p.kicker ? el('div', 'mx-kicker', `<span class="mx-dot"></span>${esc(p.kicker)}`) : null;
      const h = el('div', 'mx-h1');
      const units = richText(h, p.text);
      const line = el('div', 'mx-underline');
      if (kicker) wrap.append(kicker);
      wrap.append(h, line);
      root.append(wrap);
      return (t, d) => {
        if (kicker) { const k = P(t, 0.05, 0.6); set(kicker, { o: k, y: (1 - k) * 14, blur: (1 - k) * 6 }); }
        const end = animateWords(units, t, 0.22, 0.085);
        const kl = P(t, end - 0.25, 0.9, Ease.outQuint);
        line.style.transform = `scaleX(${kl.toFixed(3)})`; line.style.opacity = kl.toFixed(3);
        set(h, { s: 1 + 0.035 * P(t, 0, d, Ease.linear) });
      };
    },
  },

  statement: {
    label: 'Phrase clé', desc: 'Une phrase forte, un sous-texte discret. Idéal pour le développement.', duration: 3,
    fields: [
      { key: 'text', label: 'Phrase (**mot** = pill)', type: 'textarea', default: 'Chaque **seconde** compte.' },
      { key: 'sub', label: 'Sous-texte', type: 'text', default: 'Un rythme maîtrisé, image par image.' },
    ],
    build(root, p) {
      const wrap = el('div', 'mx-center mx-col');
      const h = el('div', 'mx-h2');
      const units = richText(h, p.text);
      const sub = p.sub ? el('div', 'mx-sub', esc(p.sub)) : null;
      wrap.append(h); if (sub) wrap.append(sub);
      root.append(wrap);
      return (t) => {
        const end = animateWords(units, t, 0.15, 0.09);
        if (sub) { const k = P(t, end - 0.2, 0.7); set(sub, { o: k * 0.78, y: (1 - k) * 12, blur: (1 - k) * 5 }); }
      };
    },
  },

  quote: {
    label: 'Citation', desc: 'Déclaration élégante, ton froid et confiant.', duration: 3.6,
    fields: [
      { key: 'text', label: 'Citation', type: 'textarea', default: 'Oui, cette vidéo est faite avec l’**IA**. Mais l’IA n’a **rien décidé**.' },
      { key: 'author', label: 'Signature', type: 'text', default: '— L’équipe créative' },
    ],
    build(root, p) {
      const wrap = el('div', 'mx-center mx-col');
      const q = el('div', 'mx-quote-mark', '“');
      const h = el('div', 'mx-h2 mx-quote');
      const units = richText(h, p.text);
      const a = el('div', 'mx-sub', esc(p.author || ''));
      wrap.append(q, h, a); root.append(wrap);
      return (t) => {
        const kq = P(t, 0, 0.8); set(q, { o: kq * 0.9, s: lerp(0.6, 1, P(t, 0, 0.9, Ease.outBack)), blur: (1 - kq) * 10 });
        const end = animateWords(units, t, 0.3, 0.07);
        const ka = P(t, end - 0.1, 0.7); set(a, { o: ka * 0.7, y: (1 - ka) * 10 });
      };
    },
  },

  ui_cards: {
    label: 'Cartes UI', desc: 'Cartes glass flottantes avec icônes et chiffres animés, profondeur de champ.', duration: 3.6,
    fields: [
      { key: 'title', label: 'Titre (**mot** = pill)', type: 'text', default: 'Vos **résultats**, en temps réel.' },
      { key: 'cards', label: 'Cartes (icône | libellé | valeur, une par ligne)', type: 'lines',
        default: 'audience | Audience | 12,4k\nmoney | Revenus | 3 280 €\ntime | Temps gagné | 6 h' },
    ],
    build(root, p, ctx) {
      const cards = parseLines(p.cards, ['icon', 'label', 'value']).slice(0, 4);
      const title = p.title ? el('div', 'mx-h3 mx-top') : null;
      const tu = title ? richText(title, p.title) : [];
      const row = el('div', `mx-cards ${ctx.portrait ? 'mx-vert' : ''}`);
      const items = cards.map((c, i) => {
        const card = el('div', 'mx-card mx-glass', `${svg(c.icon)}<div class="mx-card-label">${esc(c.label)}</div><div class="mx-card-value"></div><div class="mx-mini-bar"><i></i></div>`);
        row.append(card);
        return { card, c, val: card.querySelector('.mx-card-value'), bar: card.querySelector('.mx-mini-bar i'), i };
      });
      if (title) root.append(title);
      root.append(row);
      const mid = (items.length - 1) / 2;
      return (t) => {
        if (title) animateWords(tu, t, 0.05, 0.07);
        items.forEach(({ card, c, val, bar, i }) => {
          const st = 0.25 + i * 0.16;
          const k = P(t, st, 0.9, Ease.outExpo);
          const depth = Math.abs(i - mid);
          const bob = Math.sin(t * 1.6 + i * 1.3) * 7 * ctx.u;
          set(card, { o: k * (1 - depth * 0.12), y: (1 - k) * 80 * ctx.u + bob, s: lerp(0.88, 1 - depth * 0.05, k), blur: (1 - k) * 12 + depth * 1.2, ry: (i - mid) * -6 * (ctx.portrait ? 0 : 1) });
          countUp(val, c.value, P(t, st + 0.2, 1.4, Ease.outCubic));
          bar.style.width = (P(t, st + 0.3, 1.3, Ease.outQuint) * (55 + ((i * 17) % 40))).toFixed(1) + '%';
        });
      };
    },
  },

  progress: {
    label: 'Progression', desc: 'Carte glass : barre de progression lumineuse, compteur et toggles.', duration: 3.4,
    fields: [
      { key: 'title', label: 'Titre de la carte', type: 'text', default: 'Rendu de la vidéo' },
      { key: 'label', label: 'Libellé', type: 'text', default: 'Montage automatique' },
      { key: 'value', label: 'Pourcentage final', type: 'number', default: 100 },
      { key: 'toggles', label: 'Options (une par ligne)', type: 'lines', default: 'Sous-titres\nVoix off\nMusique' },
      { key: 'caption', label: 'Texte à côté (**mot** = pill)', type: 'text', default: 'Prêt en **quelques secondes**.' },
    ],
    build(root, p, ctx) {
      const layout = el('div', `mx-split ${ctx.portrait ? 'mx-vert' : ''}`);
      const card = el('div', 'mx-panel mx-glass');
      card.innerHTML = `<div class="mx-panel-head"><span class="mx-led"></span>${esc(p.title)}</div>
        <div class="mx-row"><span>${esc(p.label)}</span><b class="mx-pct">0 %</b></div>
        <div class="mx-progress"><i><span class="mx-head"></span></i></div>
        <div class="mx-toggles"></div>`;
      const tg = card.querySelector('.mx-toggles');
      const toggles = parseLines(p.toggles, ['label']).slice(0, 4).map((r) => {
        const row = el('div', 'mx-toggle-row', `<span>${esc(r.label)}</span><span class="mx-toggle"><i></i></span>`);
        tg.append(row); return row;
      });
      const cap = el('div', 'mx-h3 mx-caption');
      const cu = richText(cap, p.caption || '');
      layout.append(card, cap); root.append(layout);
      const fill = card.querySelector('.mx-progress i'), pct = card.querySelector('.mx-pct');
      const target = Math.max(0, Math.min(100, Number(p.value) || 0));
      return (t) => {
        const k = P(t, 0.05, 0.8); set(card, { o: k, y: (1 - k) * 50 * ctx.u + Math.sin(t * 1.4) * 5 * ctx.u, s: lerp(0.94, 1, k), blur: (1 - k) * 10, ry: ctx.portrait ? 0 : lerp(10, 4, k) });
        const kp = P(t, 0.45, Math.max(1, (ctx.dur || 3) - 1.2), Ease.inOutCubic);
        fill.style.width = (kp * target).toFixed(2) + '%';
        pct.textContent = Math.round(kp * target) + ' %';
        toggles.forEach((row, i) => toggleAt(row, t, 0.8 + i * 0.35));
        toggles.forEach((row, i) => { const kk = P(t, 0.4 + i * 0.12, 0.6); set(row, { o: kk, x: (1 - kk) * -18 }); });
        animateWords(cu, t, 0.55, 0.08);
      };
    },
  },

  timeline: {
    label: 'Timeline', desc: 'Timeline horizontale avec miniatures et curseur qui avance.', duration: 3.6,
    fields: [
      { key: 'title', label: 'Titre (**mot** = pill)', type: 'text', default: 'De l’idée à l’**export**.' },
      { key: 'steps', label: 'Étapes (une par ligne)', type: 'lines', default: 'Script\nTournage\nMontage\nVoix off\nExport' },
    ],
    build(root, p, ctx) {
      const steps = parseLines(p.steps, ['label']).slice(0, 6);
      const title = el('div', 'mx-h3 mx-top');
      const tu = richText(title, p.title || '');
      const track = el('div', 'mx-timeline mx-glass');
      const lane = el('div', 'mx-lane');
      const cursor = el('div', 'mx-cursor', '<i></i>');
      const tiles = steps.map((s, i) => {
        const tile = el('div', 'mx-tile', `<div class="mx-thumb" style="--h:${(i * 47) % 360}"><span></span></div><div class="mx-tile-label">${esc(s.label)}</div>`);
        lane.append(tile); return tile;
      });
      track.append(lane, cursor);
      root.append(title, track);
      return (t, d) => {
        animateWords(tu, t, 0.05, 0.07);
        const k = P(t, 0.15, 0.8); set(track, { o: k, y: (1 - k) * 40 * ctx.u, s: lerp(0.95, 1, k), blur: (1 - k) * 10 });
        tiles.forEach((tile, i) => { const kt = P(t, 0.3 + i * 0.09, 0.6, Ease.outBack); set(tile, { o: P(t, 0.3 + i * 0.09, 0.5), s: lerp(0.7, 1, kt) }); });
        const kc = P(t, 0.6, Math.max(1, d - 1.1), Ease.inOutCubic);
        cursor.style.left = `calc(${(4 + kc * 92).toFixed(2)}% - 1px)`;
        const active = Math.min(tiles.length - 1, Math.floor(kc * tiles.length));
        tiles.forEach((tile, i) => tile.classList.toggle('active', i === active && kc > 0.02));
      };
    },
  },

  counter: {
    label: 'Chiffre clé', desc: 'Grand nombre qui compte, libellé en pill lumineuse.', duration: 3,
    fields: [
      { key: 'value', label: 'Valeur', type: 'text', default: '10 000' },
      { key: 'label', label: 'Libellé', type: 'text', default: 'vidéos créées chaque mois' },
      { key: 'icon', label: 'Icône', type: 'icon', default: 'video' },
    ],
    build(root, p) {
      const wrap = el('div', 'mx-center mx-col');
      const ic = el('div', 'mx-orb', svg(p.icon || 'spark'));
      const n = el('div', 'mx-big');
      const lab = el('div', 'mx-pill mx-pill-lg', `<span class="mx-pill-glow"></span><span class="mx-pill-txt">${esc(p.label)}</span>`);
      wrap.append(ic, n, lab); root.append(wrap);
      return (t) => {
        const ko = P(t, 0, 0.8, Ease.outBack); set(ic, { o: P(t, 0, 0.5), s: lerp(0.5, 1, ko) });
        const k = P(t, 0.15, 0.7); set(n, { o: k, y: (1 - k) * 30, blur: (1 - k) * 10 });
        countUp(n, p.value, P(t, 0.15, 1.6, Ease.outQuint));
        const kl = P(t, 0.9, 0.7, Ease.outBack); set(lab, { o: P(t, 0.9, 0.5), s: lerp(0.8, 1, kl) });
        lab.style.setProperty('--glow', (0.6 + 0.4 * Math.sin(t * 2.2)).toFixed(3));
      };
    },
  },

  checklist: {
    label: 'Bénéfices', desc: 'Liste d’avantages qui se cochent un à un.', duration: 3.6,
    fields: [
      { key: 'title', label: 'Titre (**mot** = pill)', type: 'text', default: 'Tout ce qu’il vous **faut**.' },
      { key: 'items', label: 'Avantages (un par ligne, **mot** = pill)', type: 'lines', default: 'Montage **automatique**\nVoix off **naturelles**\nExport **4K** en un clic' },
    ],
    build(root, p, ctx) {
      const title = el('div', 'mx-h3 mx-top');
      const tu = richText(title, p.title || '');
      const list = el('div', 'mx-list');
      const rows = parseLines(p.items, ['text']).slice(0, 5).map((r) => {
        const row = el('div', 'mx-check-row mx-glass', `<span class="mx-check">${svg('check')}</span><span class="mx-check-txt"></span>`);
        const units = richText(row.querySelector('.mx-check-txt'), r.text);
        list.append(row); return { row, units };
      });
      root.append(title, list);
      return (t) => {
        animateWords(tu, t, 0.05, 0.07);
        rows.forEach(({ row, units }, i) => {
          const st = 0.35 + i * 0.32;
          const k = P(t, st, 0.7); set(row, { o: k, x: (1 - k) * -40 * ctx.u, blur: (1 - k) * 8 });
          checkAt(row, t, st + 0.25);
          units.forEach((u) => { if (u.pill) u.el.style.setProperty('--glow', (P(t, st + 0.3, 0.6)).toFixed(3)); });
        });
      };
    },
  },

  toggles: {
    label: 'Réglages UI', desc: 'Carte de réglages : toggles qui s’activent et slider qui glisse.', duration: 3.4,
    fields: [
      { key: 'title', label: 'Titre de la carte', type: 'text', default: 'Paramètres du montage' },
      { key: 'items', label: 'Options (une par ligne)', type: 'lines', default: 'Recadrage intelligent\nSous-titres auto\nMusique sur le rythme' },
      { key: 'slider', label: 'Slider (libellé | valeur %)', type: 'text', default: 'Intensité | 80' },
      { key: 'caption', label: 'Texte à côté (**mot** = pill)', type: 'text', default: 'Vous gardez le **contrôle**.' },
    ],
    build(root, p, ctx) {
      const layout = el('div', `mx-split ${ctx.portrait ? 'mx-vert' : ''}`);
      const card = el('div', 'mx-panel mx-glass', `<div class="mx-panel-head"><span class="mx-led"></span>${esc(p.title)}</div>`);
      const rows = parseLines(p.items, ['label']).slice(0, 5).map((r) => {
        const row = el('div', 'mx-toggle-row', `<span>${esc(r.label)}</span><span class="mx-toggle"><i></i></span>`);
        card.append(row); return row;
      });
      const [sl, sv] = String(p.slider || '').split('|').map((x) => x.trim());
      const slider = el('div', 'mx-slider', `<div class="mx-row"><span>${esc(sl || 'Valeur')}</span><b>0 %</b></div><div class="mx-slider-track"><i></i><span class="mx-knob"></span></div>`);
      card.append(slider);
      const cap = el('div', 'mx-h3 mx-caption');
      const cu = richText(cap, p.caption || '');
      layout.append(card, cap); root.append(layout);
      const target = Math.max(0, Math.min(100, parseFloat(sv) || 70));
      const fill = slider.querySelector('i'), knob = slider.querySelector('.mx-knob'), val = slider.querySelector('b');
      return (t) => {
        const k = P(t, 0.05, 0.8); set(card, { o: k, y: (1 - k) * 50 * ctx.u + Math.sin(t * 1.3) * 5 * ctx.u, s: lerp(0.94, 1, k), blur: (1 - k) * 10, ry: ctx.portrait ? 0 : lerp(-10, -4, k) });
        rows.forEach((row, i) => { toggleAt(row, t, 0.7 + i * 0.4); const kk = P(t, 0.3 + i * 0.1, 0.6); set(row, { o: kk, x: (1 - kk) * 18 }); });
        const ks = P(t, 0.9 + rows.length * 0.3, 1.1, Ease.inOutCubic);
        fill.style.width = (ks * target) + '%'; knob.style.left = (ks * target) + '%'; val.textContent = Math.round(ks * target) + ' %';
        animateWords(cu, t, 0.5, 0.08);
      };
    },
  },

  chart: {
    label: 'Graphique', desc: 'Carte glass : barres qui montent, courbe et gain mis en avant.', duration: 3.4,
    fields: [
      { key: 'title', label: 'Titre de la carte', type: 'text', default: 'Engagement' },
      { key: 'values', label: 'Valeurs (séparées par des virgules)', type: 'text', default: '32, 41, 38, 55, 63, 71, 92' },
      { key: 'delta', label: 'Gain affiché', type: 'text', default: '+187 %' },
      { key: 'caption', label: 'Texte à côté (**mot** = pill)', type: 'text', default: 'Des vidéos qui **performent**.' },
    ],
    build(root, p, ctx) {
      const vals = String(p.values || '').split(/[,;]/).map((v) => parseFloat(v)).filter((v) => !isNaN(v)).slice(0, 12);
      const mx = Math.max(1, ...vals);
      const layout = el('div', `mx-split ${ctx.portrait ? 'mx-vert' : ''}`);
      const card = el('div', 'mx-panel mx-glass mx-chart', `<div class="mx-panel-head"><span class="mx-led"></span>${esc(p.title)}<b class="mx-delta">${esc(p.delta || '')}</b></div><div class="mx-bars"></div>`);
      const bars = vals.map((v) => { const b = el('div', 'mx-bar', '<i></i>'); card.querySelector('.mx-bars').append(b); return { b, h: v / mx }; });
      const cap = el('div', 'mx-h3 mx-caption');
      const cu = richText(cap, p.caption || '');
      layout.append(card, cap); root.append(layout);
      const delta = card.querySelector('.mx-delta');
      return (t) => {
        const k = P(t, 0.05, 0.8); set(card, { o: k, y: (1 - k) * 50 * ctx.u + Math.sin(t * 1.5) * 5 * ctx.u, s: lerp(0.94, 1, k), blur: (1 - k) * 10, ry: ctx.portrait ? 0 : lerp(10, 4, k) });
        bars.forEach(({ b, h }, i) => { const kb = P(t, 0.35 + i * 0.09, 0.9, Ease.outBack); b.firstChild.style.height = (Math.max(0, kb) * h * 100).toFixed(2) + '%'; b.classList.toggle('hi', i === bars.length - 1 && t > 0.35 + i * 0.09 + 0.4); });
        const kd = P(t, 0.35 + bars.length * 0.09, 0.6, Ease.outBack); set(delta, { o: P(t, 0.35 + bars.length * 0.09, 0.4), s: lerp(0.6, 1, kd) });
        animateWords(cu, t, 0.6, 0.08);
      };
    },
  },

  phone: {
    label: 'Téléphone 3D', desc: 'Mockup de téléphone 3D soft, écran animé et texte en pills.', duration: 3.8,
    fields: [
      { key: 'app', label: 'Nom de l’app à l’écran', type: 'text', default: 'MontageAI' },
      { key: 'metric', label: 'Chiffre à l’écran', type: 'text', default: '+48 %' },
      { key: 'caption', label: 'Texte à côté (**mot** = pill)', type: 'textarea', default: 'Votre studio, **dans la poche**.' },
    ],
    build(root, p, ctx) {
      const layout = el('div', `mx-split ${ctx.portrait ? 'mx-vert' : ''}`);
      const phone = el('div', 'mx-phone', `<div class="mx-phone-screen"><div class="mx-phone-notch"></div>
        <div class="mx-phone-app">${svg('ai')}<b>${esc(p.app)}</b></div>
        <div class="mx-phone-metric"></div><div class="mx-phone-bars">${'<i></i>'.repeat(6)}</div>
        <div class="mx-phone-card mx-glass"><span class="mx-led"></span><span>Export terminé</span></div></div>`);
      const cap = el('div', 'mx-h2 mx-caption');
      const cu = richText(cap, p.caption || '');
      layout.append(phone, cap); root.append(layout);
      const metric = phone.querySelector('.mx-phone-metric'), pb = [...phone.querySelectorAll('.mx-phone-bars i')], pcard = phone.querySelector('.mx-phone-card');
      return (t, d) => {
        const k = P(t, 0, 1.0, Ease.outExpo);
        set(phone, { o: k, y: (1 - k) * 120 * ctx.u + Math.sin(t * 1.2) * 8 * ctx.u, ry: lerp(-32, -14, P(t, 0, d, Ease.outCubic)), rx: 6, s: lerp(0.9, 1, k), blur: (1 - k) * 8 });
        countUp(metric, p.metric, P(t, 0.5, 1.3, Ease.outCubic));
        pb.forEach((b, i) => { b.style.height = (P(t, 0.55 + i * 0.08, 0.8, Ease.outBack) * (30 + ((i * 23) % 60))).toFixed(1) + '%'; });
        const kc = P(t, 1.5, 0.6, Ease.outBack); set(pcard, { o: P(t, 1.5, 0.4), y: (1 - kc) * 30, s: lerp(0.8, 1, kc) });
        animateWords(cu, t, 0.45, 0.09);
      };
    },
  },

  outro: {
    label: 'Outro logo', desc: 'Punchline + logo lumineux + claim. Pour finir fort.', duration: 3.4,
    fields: [
      { key: 'brand', label: 'Marque', type: 'text', default: 'MontageAI' },
      { key: 'claim', label: 'Claim (**mot** = pill)', type: 'text', default: 'Créez **plus vite**. Créez **mieux**.' },
      { key: 'url', label: 'URL / mention', type: 'text', default: 'montageai.studio' },
      { key: 'icon', label: 'Icône du logo', type: 'icon', default: 'play' },
    ],
    build(root, p) {
      const wrap = el('div', 'mx-center mx-col');
      const logo = el('div', 'mx-logo', `<span class="mx-ring"></span><span class="mx-ring r2"></span>${svg(p.icon || 'play', 'mx-logo-ico')}`);
      const brand = el('div', 'mx-brand', esc(p.brand));
      const claim = el('div', 'mx-h3');
      const cu = richText(claim, p.claim || '');
      const url = el('div', 'mx-url', esc(p.url || ''));
      wrap.append(logo, brand, claim, url); root.append(wrap);
      const rings = logo.querySelectorAll('.mx-ring');
      return (t) => {
        const kl = P(t, 0, 0.9, Ease.outBack); set(logo, { o: P(t, 0, 0.5), s: lerp(0.4, 1, kl), r: (1 - kl) * -25 });
        rings.forEach((r, i) => { const kr = ((t * 0.55 + i * 0.5) % 1); r.style.transform = `scale(${1 + kr * 0.9})`; r.style.opacity = ((1 - kr) * 0.55 * P(t, 0.3, 0.5)).toFixed(3); });
        const kb = P(t, 0.35, 0.9, Ease.outExpo);
        set(brand, { o: kb, y: (1 - kb) * 20, blur: (1 - kb) * 8 }); brand.style.letterSpacing = `${lerp(0.4, 0.02, kb).toFixed(3)}em`;
        const end = animateWords(cu, t, 0.75, 0.08);
        const ku = P(t, end - 0.2, 0.6); set(url, { o: ku * 0.6, y: (1 - ku) * 8 });
      };
    },
  },

  lower_third: {
    label: 'Bandeau', desc: 'Lower third glass (nom, fonction) — parfait en incrustation transparente.', duration: 4,
    fields: [
      { key: 'name', label: 'Nom', type: 'text', default: 'Camille Martin' },
      { key: 'role', label: 'Fonction (**mot** = pill)', type: 'text', default: 'Directrice **créative**' },
    ],
    build(root, p, ctx) {
      const box = el('div', 'mx-lower mx-glass', `<span class="mx-lower-bar"></span><div><div class="mx-lower-name">${esc(p.name)}</div><div class="mx-lower-role"></div></div>`);
      const ru = richText(box.querySelector('.mx-lower-role'), p.role || '');
      root.append(box);
      const bar = box.querySelector('.mx-lower-bar');
      return (t, d) => {
        const k = P(t, 0, 0.8); const kout = P(t, d - 0.5, 0.5, Ease.inCubic);
        set(box, { o: k * (1 - kout), x: (1 - k) * -60 * ctx.u, blur: (1 - k) * 8 });
        bar.style.transform = `scaleY(${P(t, 0.1, 0.6, Ease.outBack).toFixed(3)})`;
        animateWords(ru, t, 0.35, 0.07);
      };
    },
  },
};

function parseLines(src, keys) {
  return String(src ?? '').split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
    const parts = keys.length > 1 ? l.split('|').map((x) => x.trim()) : [l];
    const o = {}; keys.forEach((k, i) => { o[k] = parts[i] ?? ''; });
    if (keys[0] === 'icon' && !ICONS[o.icon]) { o.label = o.label || o.icon; o.icon = 'spark'; }
    return o;
  });
}

// ---------------------------------------------------------------- MOTEUR
export class MotionEngine {
  constructor(host) {
    this.host = host;
    this.spec = null;
    this.scenes = [];
  }

  static defaults(tpl) {
    const T = TEMPLATES[tpl];
    const props = {};
    for (const f of T?.fields || []) props[f.key] = f.default;
    return props;
  }

  load(spec) {
    this.spec = { width: 1920, height: 1080, fps: 30, background: 'style', accent: PALETTE.accent, accent2: PALETTE.accent2, ...spec };
    const s = this.spec;
    const W = s.width, H = s.height;
    this.portrait = H > W * 1.05;
    this.u = Math.min(W, H) / 1080;
    this.host.innerHTML = '';
    const stage = el('div', `mx-stage ${this.portrait ? 'portrait' : ''} ${s.background === 'transparent' ? 'transparent' : ''}`);
    stage.style.width = W + 'px'; stage.style.height = H + 'px';
    stage.style.setProperty('--u', this.u);
    stage.style.setProperty('--accent', s.accent || PALETTE.accent);
    stage.style.setProperty('--accent2', s.accent2 || PALETTE.accent2);
    if (s.font) stage.style.setProperty('--mx-font', s.font);
    this.stage = stage;
    // arrière-plan : dégradé nuit, orbes de lumière floues, stries horizontales, particules
    this.bg = null;
    if (s.background !== 'transparent') {
      const bg = el('div', 'mx-bg');
      const orbs = [0, 1, 2].map((i) => { const o = el('div', `mx-orb-bg o${i}`); bg.append(o); return o; });
      const streaks = [0, 1, 2, 3].map((i) => { const st = el('div', 'mx-streak'); bg.append(st); return st; });
      const canvas = el('canvas', 'mx-particles');
      canvas.width = Math.round(W / 2); canvas.height = Math.round(H / 2);
      bg.append(canvas, el('div', 'mx-vignette'));
      const r = rng(7);
      const parts = Array.from({ length: 70 }, () => ({ x: r(), y: r(), z: 0.3 + r() * 0.7, ph: r() * 6.28, sp: 0.004 + r() * 0.012 }));
      this.bg = { el: bg, orbs, streaks, canvas, parts };
      stage.append(bg);
    }
    // scènes
    const layer = el('div', 'mx-layer');
    stage.append(layer);
    let cursor = 0;
    this.scenes = (s.scenes || []).map((sc, i) => {
      const tpl = TEMPLATES[sc.template] ? sc.template : 'statement';
      const T = TEMPLATES[tpl];
      const dur = Math.max(0.6, Number(sc.duration) || T.duration);
      const start = sc.start != null ? Number(sc.start) : cursor;
      cursor = start + dur;
      const root = el('div', `mx-scene mx-t-${tpl}`);
      layer.append(root);
      const props = { ...MotionEngine.defaults(tpl), ...(sc.props || {}) };
      const ctx = { u: this.u, portrait: this.portrait, W, H, dur, index: i };
      let update = () => {};
      try { update = T.build(root, props, ctx) || update; } catch (e) { console.error(e); root.append(el('div', 'mx-h3', esc(String(e)))); }
      return { root, start, dur, update, transition: sc.transition || 'float', template: tpl };
    });
    this.duration = s.duration || Math.max(cursor, 0.5);
    this.host.append(stage);
    this.renderAt(0);
  }

  renderAt(t) {
    const s = this.spec; if (!s) return;
    // arrière-plan animé
    if (this.bg) {
      const { orbs, streaks, canvas, parts } = this.bg;
      orbs.forEach((o, i) => {
        const a = t * (0.07 + i * 0.03) + i * 2.1;
        o.style.transform = `translate3d(${(Math.sin(a) * 9).toFixed(2)}%, ${(Math.cos(a * 0.8) * 7).toFixed(2)}%, 0) scale(${(1 + 0.08 * Math.sin(a * 1.3)).toFixed(3)})`;
      });
      streaks.forEach((st, i) => {
        const period = 7 + i * 2.3;
        const ph = ((t + i * 2.7) % period) / period;
        st.style.top = `${18 + i * 19 + Math.sin(i * 7) * 6}%`;
        st.style.transform = `translateX(${(-60 + ph * 220).toFixed(2)}%)`;
        st.style.opacity = (Math.sin(ph * Math.PI) * (0.35 + (i % 2) * 0.25)).toFixed(3);
      });
      const c = canvas.getContext('2d');
      c.clearRect(0, 0, canvas.width, canvas.height);
      for (const p of parts) {
        const x = ((p.x + t * p.sp * p.z) % 1) * canvas.width;
        const y = ((p.y - t * p.sp * 0.6 + 10) % 1) * canvas.height;
        const tw = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * 1.7 + p.ph));
        c.globalAlpha = 0.5 * tw * p.z;
        c.fillStyle = p.z > 0.8 ? '#bfe9ff' : '#8fa8ff';
        c.beginPath(); c.arc(x, y, 0.6 + p.z * 1.4, 0, 6.283); c.fill();
      }
      c.globalAlpha = 1;
    }
    // scènes + transitions
    const LEAD = 0.3;   // chevauchement : le plan suivant entre pendant que le précédent sort (fondu enchaîné fluide)
    this.scenes.forEach((sc, idx) => {
      const lt = t - sc.start;
      const enter = 0.55, exit = 0.4;
      const lead = idx > 0 ? LEAD : 0;
      const visible = lt >= -lead - 0.001 && lt <= sc.dur + 0.001;
      sc.root.style.visibility = visible ? 'visible' : 'hidden';
      if (!visible) return;
      const ki = P(lt + lead, 0, enter, Ease.outExpo);
      const isLast = sc === this.scenes[this.scenes.length - 1] && sc.start + sc.dur >= this.duration - 0.01;
      const ko = isLast ? 0 : P(lt, sc.dur - exit, exit, Ease.inCubic);
      const tr = sc.transition;
      let x = 0, y = 0, sAmt = 1, blur = 0;
      if (tr === 'slide') { x = (1 - ki) * 70 * this.u - ko * 70 * this.u; }
      else if (tr === 'zoom') { sAmt = lerp(1.12, 1, ki) * lerp(1, 0.92, ko); }
      else { y = (1 - ki) * 18 * this.u; sAmt = lerp(0.965, 1, ki) * lerp(1, 1.025, ko); }
      blur = (1 - ki) * 10 + ko * 9;
      set(sc.root, { o: Math.min(ki, 1 - ko), x, y, s: sAmt, blur });
      try { sc.update(Math.max(0, lt + lead), sc.dur); } catch (e) { console.error(e); }
    });
  }
}

// Brouillon de séquence par défaut (structure du skill : accroche → développement → démonstration → punchline)
export function defaultSequence() {
  return [
    { template: 'hook', props: {} },
    { template: 'statement', props: {} },
    { template: 'ui_cards', props: {} },
    { template: 'timeline', props: {} },
    { template: 'outro', props: {} },
  ];
}
