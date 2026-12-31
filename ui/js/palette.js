// Palette de commandes (Ctrl+Shift+P) : recherche floue dans toutes les actions du logiciel
import { store } from './store.js';
import { h, icon } from './util.js';

let open = null;

function score(q, text) {
  if (!q) return 1;
  q = q.toLowerCase(); const t = text.toLowerCase();
  const nq = q.normalize('NFD').replace(/[̀-ͯ]/g, ''), nt = t.normalize('NFD').replace(/[̀-ͯ]/g, '');
  const idx = nt.indexOf(nq);
  if (idx >= 0) return 100 - idx + (idx === 0 ? 50 : 0);
  let ti = 0, s = 0, run = 0;
  for (const ch of nq) {
    const f = nt.indexOf(ch, ti);
    if (f < 0) return 0;
    run = f === ti ? run + 1 : 0;
    s += 1 + run * 2;
    ti = f + 1;
  }
  return s;
}

export function openPalette(provider) {
  if (open) return open.close();
  const items = provider();
  const input = h('input', { type: 'text', placeholder: 'Rechercher une commande, un effet, un média… ou « ? » pour demander à l\'IA' });
  const list = h('div', { class: 'pal-list' });
  let sel = 0, shown = [];
  const back = h('div', { class: 'pal-back' });
  const box = h('div', { class: 'pal' }, h('div', { class: 'pal-in', html: icon('search') }, input), list,
    h('div', { class: 'pal-foot' }, h('span', {}, h('kbd', {}, '↑↓'), ' naviguer'), h('span', {}, h('kbd', {}, 'Entrée'), ' exécuter'), h('span', {}, h('kbd', {}, 'Échap'), ' fermer')));
  back.append(box);
  const close = () => { back.remove(); open = null; };
  const run = (it) => { close(); setTimeout(() => it.action(), 10); };
  const draw = () => {
    const q = input.value.trim();
    if (q.startsWith('?')) {
      shown = [{ label: `Demander à l'assistant IA : « ${q.slice(1).trim()} »`, icon: 'ai', group: 'IA', action: () => provider.ask(q.slice(1).trim()) }];
    } else {
      shown = items.map(it => ({ it, s: score(q, `${it.group} ${it.label} ${it.keywords || ''}`) })).filter(x => x.s > 0)
        .sort((a, b) => b.s - a.s).slice(0, 60).map(x => x.it);
      if (q && !shown.length) shown = [{ label: `Demander à l'assistant IA : « ${q} »`, icon: 'ai', group: 'IA', action: () => provider.ask(q) }];
    }
    sel = Math.min(sel, Math.max(0, shown.length - 1));
    list.innerHTML = '';
    let lastGroup = null;
    shown.forEach((it, i) => {
      if (!q && it.group !== lastGroup) { list.append(h('div', { class: 'pal-group' }, it.group)); lastGroup = it.group; }
      const row = h('div', { class: `pal-item ${i === sel ? 'sel' : ''}`, onclick: () => run(it), onpointermove: () => { if (sel !== i) { sel = i; mark(); } },
        html: `${icon(it.icon || 'chev')}<span class="pl">${it.label}</span>${q ? `<span class="pg">${it.group}</span>` : ''}${it.kbd ? `<kbd>${it.kbd}</kbd>` : ''}` });
      list.append(row);
    });
  };
  const mark = () => { [...list.querySelectorAll('.pal-item')].forEach((r, i) => r.classList.toggle('sel', i === sel)); list.querySelector('.pal-item.sel')?.scrollIntoView({ block: 'nearest' }); };
  input.addEventListener('input', () => { sel = 0; draw(); });
  input.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(shown.length - 1, sel + 1); mark(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, sel - 1); mark(); }
    else if (e.key === 'Enter') { e.preventDefault(); if (shown[sel]) run(shown[sel]); }
    else if (e.key === 'Escape') { e.preventDefault(); close(); }
  });
  back.addEventListener('pointerdown', (e) => { if (e.target === back) close(); });
  document.body.append(back);
  draw();
  input.focus();
  open = { close };
}

// Construit la liste dynamique des commandes (menus + effets + médias + onglets…)
export function buildCommands(menus, ctx) {
  const out = [];
  for (const [group, list] of Object.entries(menus)) {
    for (const it of list) if (it && it !== '-' && it.action && !it.disabled) out.push({ group, label: it.label, icon: it.icon, kbd: it.kbd, action: it.action });
  }
  const sel = () => [...store.selection];
  const need = (fn) => () => { const ids = sel(); if (!ids.length) return ctx.toast('Sélectionnez d\'abord un clip.', 'warning'); fn(ids); };
  for (const e of store.catalog.effects) out.push({ group: 'Effets', label: `Ajouter l'effet ${e.name}`, icon: 'fx', keywords: e.category, action: need((ids) => store.run('add_effect', { clip_ids: ids, effect: e.id })) });
  for (const [k, v] of Object.entries(store.catalog.looks)) out.push({ group: 'Étalonnage', label: `Look ${v.name}`, icon: 'palette', action: need((ids) => store.run('apply_look', { clip_ids: ids, look: k })) });
  for (const [k, v] of Object.entries(store.catalog.transitions)) out.push({ group: 'Transitions', label: `Transition ${v}`, icon: 'transition', action: need((ids) => ids.forEach(id => store.run('set_transition', { clip_id: id, type: k, duration: 0.6 }))) });
  for (const [k, v] of Object.entries(store.catalog.textPresetsFull)) out.push({ group: 'Texte', label: `Ajouter : ${v.name}`, icon: 'text', action: () => store.run('add_text', { content: v.text.content, preset: k }) });
  for (const m of Object.values(store.project.media)) out.push({ group: 'Médias', label: `Insérer ${m.name}`, icon: m.kind === 'audio' ? 'music' : m.kind === 'image' ? 'image' : 'film', action: () => store.run('add_clip', { media_id: m.id, start: store.time }) });
  for (const [k, l] of [['media', 'Médias'], ['fx', 'Effets'], ['transitions', 'Transitions'], ['text', 'Texte'], ['voice', 'Voix off'], ['gen', 'Générateurs'], ['blender', 'Blender'], ['localai', 'IA locale'], ['ai', 'IA & MCP']])
    out.push({ group: 'Panneaux', label: `Ouvrir le panneau ${l}`, icon: 'layers', action: () => ctx.panels.show(k) });
  out.push(
    { group: 'IA', label: 'Montage automatique d\'une vidéo (Autopilot)', icon: 'wand', keywords: 'auto montage automatique autopilot', action: () => document.getElementById('btn-autopilot').click() },
    { group: 'IA', label: 'Ouvrir l\'assistant IA', icon: 'ai', kbd: 'Ctrl+J', action: ctx.assistant },
    { group: 'IA', label: 'Recadrage intelligent 9:16 (TikTok, Reels)', icon: 'fit', action: () => store.run('smart_reframe', { aspect: '9:16' }) },
    { group: 'IA', label: 'Recadrage intelligent 1:1 (Instagram)', icon: 'fit', action: () => store.run('smart_reframe', { aspect: '1:1' }) },
    { group: 'IA', label: 'Voix claire sur la sélection', icon: 'mic', action: need((ids) => store.run('enhance_voice', { clip_ids: ids })) },
    { group: 'IA', label: 'Supprimer les silences de la sélection', icon: 'ripple', action: need(async (ids) => { for (const id of ids) await store.run('remove_silences', { clip_id: id }); }) },
    { group: 'IA', label: 'Sous-titres automatiques', icon: 'sub', action: ctx.autoSubs },
    { group: 'Général', label: 'Page d\'accueil', icon: 'media', action: ctx.home },
    { group: 'Motion', label: 'Panneau Motion design (modèles animés, vidéo IA)', icon: 'motion', keywords: 'motion design animation troiscoups studio', action: () => ctx.panels.show('motion') },
  );
  return out;
}
