// Motion design : panneau latéral + Studio Motion (aperçu temps réel = moteur de rendu)
import { store } from './store.js';
import { h, icon, toast, modal, copyText, clamp } from './util.js';
import { MotionEngine, TEMPLATES, ICONS as MX_ICONS, defaultSequence } from '/ui/motion/engine.js';

const S = { brief: '', duration: 15, voice: '', background: 'style', lastStoryboard: null, voices: null };

// ------------------------------------------------------------------ mini-aperçus vivants
function miniPreview(tpl, w = 250) {
  const p = store.project?.settings || { width: 1920, height: 1080 };
  const W = 1920, H = 1080;
  const box = h('div', { class: 'mx-mini', style: { width: w + 'px', height: Math.round(w * H / W) + 'px' } });
  const inner = h('div', { class: 'mx-mini-inner', style: { transform: `scale(${w / W})` } });
  box.append(inner);
  const eng = new MotionEngine(inner);
  const dur = TEMPLATES[tpl].duration;
  let raf = 0, t0 = 0, loaded = false;
  const ensure = () => { if (!loaded) { eng.load({ width: W, height: H, scenes: [{ template: tpl, duration: dur }] }); loaded = true; } };
  const still = () => { ensure(); eng.renderAt(dur * 0.82); };
  const loop = (now) => { const t = ((now - t0) / 1000) % (dur + 0.4); eng.renderAt(Math.min(t, dur)); raf = requestAnimationFrame(loop); };
  box.addEventListener('pointerenter', () => { ensure(); t0 = performance.now(); cancelAnimationFrame(raf); raf = requestAnimationFrame(loop); });
  box.addEventListener('pointerleave', () => { cancelAnimationFrame(raf); still(); });
  // rendu différé (le panneau reste fluide)
  ('requestIdleCallback' in window ? requestIdleCallback : setTimeout)(() => { if (box.isConnected) still(); });
  void p;
  return box;
}

// ------------------------------------------------------------------ panneau
export async function motionPanel(P, wrap) {
  wrap.append(h('div', { class: 'panel-head' }, h('h3', { html: `${icon('motion')} Motion design` }), h('span', { class: 'chip' }, 'Style TROISCOUPS')));
  const body = h('div', { class: 'panel-body' });
  wrap.append(body);
  if (!S.voices) { store.run('list_voices', {}, { silent: true }).then(v => { S.voices = v.profiles || []; if (P.tab === 'motion') P.render(false); }).catch(() => { S.voices = []; }); }

  const hero = h('div', { class: 'ai-hero mx-hero' },
    h('h4', { html: `${icon('wand')} Vidéo motion design par l'IA` }),
    h('p', {}, 'Décrivez votre produit ou votre message : l’IA écrit le storyboard (accroche, développement, démonstration, punchline) puis anime chaque plan dans le style High-End SaaS.'));
  const ta = h('textarea', { rows: 3, style: { width: '100%' }, placeholder: 'ex. « Présenter MontageAI : un logiciel qui monte vos vidéos tout seul grâce à l’IA »' }, S.brief);
  ta.addEventListener('input', () => { S.brief = ta.value; });
  ta.addEventListener('keydown', (e) => e.stopPropagation());
  const f = (label, ...c) => h('div', { class: 'field' }, h('label', {}, label), h('div', { class: 'ctl' }, ...c));
  const dur = h('select', { onchange: (e) => S.duration = +e.target.value }, ...[10, 15, 20, 30, 45].map(d => h('option', { value: d, selected: S.duration === d }, `${d} s`)));
  const voice = h('select', { onchange: (e) => S.voice = e.target.value }, h('option', { value: '' }, 'Sans voix off'),
    ...(S.voices || []).map(v => h('option', { value: v.id, selected: S.voice === v.id }, `${v.name} (${v.language})`)));
  const bg = h('select', { onchange: (e) => S.background = e.target.value },
    h('option', { value: 'style', selected: S.background === 'style' }, 'Fond nuit animé'), h('option', { value: 'transparent', selected: S.background === 'transparent' }, 'Transparent (incrustation)'));
  hero.append(ta, f('Durée', dur), f('Voix off', voice), f('Fond', bg),
    h('div', { class: 'row gap', style: { marginTop: '10px', position: 'relative', zIndex: 1 } },
      h('button', { class: 'btn grad grow', html: `${icon('motion')} Générer la vidéo`, onclick: async () => {
        if (!S.brief.trim()) return toast('Décrivez votre vidéo.', 'warning');
        await store.run('motion_video', { brief: S.brief, duration: S.duration, voice: S.voice || undefined, background: S.background, start: store.time });
        toast('Storyboard puis rendu en cours… suivez la progression dans l’assistant (Ctrl+J › Activité).');
      } }),
      h('button', { class: 'btn', title: 'Voir et modifier le storyboard avant le rendu', onclick: async (e) => {
        if (!S.brief.trim()) return toast('Décrivez votre vidéo.', 'warning');
        const b = e.currentTarget; b.disabled = true; b.innerHTML = '<div class="spinner" style="width:14px;height:14px;border-width:2px"></div>';
        try { const sb = await store.run('motion_storyboard', { brief: S.brief, duration: S.duration }); S.lastStoryboard = sb; openStudio({ storyboard: sb }); }
        finally { b.disabled = false; b.textContent = 'Storyboard'; }
      } }, 'Storyboard')));
  body.append(hero);
  body.append(h('button', { class: 'btn block', style: { margin: '2px 0 4px' }, html: `${icon('layers')} Ouvrir le Studio Motion`, onclick: () => openStudio({}) }));
  if (S.lastStoryboard) body.append(h('button', { class: 'btn block small', onclick: () => openStudio({ storyboard: S.lastStoryboard }) }, 'Reprendre le dernier storyboard'));

  body.append(h('div', { class: 'section-title' }, 'Modèles animés'));
  body.append(h('div', { class: 'ctx-hint', style: { marginTop: '-4px', marginBottom: '8px' } }, 'Survolez pour animer · cliquez pour éditer dans le Studio.'));
  const grid = h('div', { class: 'mx-gallery' });
  for (const [k, T] of Object.entries(TEMPLATES)) {
    grid.append(h('div', { class: 'mx-gcard', title: T.desc, onclick: () => openStudio({ scenes: [{ template: k, duration: T.duration, props: {} }] }) },
      miniPreview(k, 266), h('div', { class: 'mx-gcap' }, h('b', {}, T.label), h('small', {}, T.desc))));
  }
  body.append(grid);
}

export function onMotionEvent(ev) {
  if (ev.type === 'storyboard') { S.lastStoryboard = ev.storyboard; }
}

// ------------------------------------------------------------------ Studio Motion
export function openStudio({ scenes, storyboard } = {}) {
  const ps = store.project.settings;
  const st = {
    scenes: (scenes || (storyboard ? storyboard.segments.map(s => ({ template: s.template, duration: +(s.end - s.start).toFixed(2), props: { ...(s.props || {}) } })) : defaultSequence().map(s => ({ ...s, duration: TEMPLATES[s.template].duration }))))
      .map(s => ({ transition: 'float', ...s, props: { ...MotionEngine.defaults(s.template), ...(s.props || {}) } })),
    sel: 0, t: 0, playing: false, background: 'style', accent: '#4D7CFF', accent2: '#00D4FF', storyboard, tab: storyboard ? 'storyboard' : 'props',
  };
  const W = ps.width, H = ps.height;
  const stageBox = h('div', { class: 'mx-studio-stage' });
  const inner = h('div', { class: 'mx-studio-inner' });
  stageBox.append(inner);
  const eng = new MotionEngine(inner);
  const list = h('div', { class: 'mx-seq' });
  const props = h('div', { class: 'mx-props' });
  const tlabel = h('span', { class: 'mx-time' });
  const scrub = h('input', { type: 'range', min: 0, max: 1, step: 0.001, value: 0, class: 'grow' });
  const playBtn = h('button', { class: 'icon-btn play mx-play', html: icon('play') });
  let raf = 0, last = 0;

  const spec = () => ({ width: W, height: H, background: st.background, accent: st.accent, accent2: st.accent2,
    scenes: st.scenes.map(s => ({ template: s.template, duration: s.duration, props: s.props, transition: s.transition })) });
  const fit = () => {
    const r = stageBox.getBoundingClientRect();
    const sc = Math.min(r.width / W, r.height / H);
    inner.style.transform = `translate(-50%, -50%) scale(${sc})`;
  };
  const reload = () => { eng.load(spec()); scrub.max = eng.duration; seek(Math.min(st.t, eng.duration)); };
  const sceneStart = (i) => st.scenes.slice(0, i).reduce((a, s) => a + s.duration, 0);
  const seek = (t) => {
    st.t = clamp(t, 0, eng.duration || 0);
    eng.renderAt(st.t); scrub.value = st.t;
    scrub.style.setProperty('--p', ((st.t / Math.max(0.001, eng.duration || 1)) * 100).toFixed(2) + '%');
    tlabel.textContent = `${st.t.toFixed(1)} / ${(eng.duration || 0).toFixed(1)} s`;
    // scène courante surlignée
    let acc = 0, cur = 0;
    st.scenes.forEach((s, i) => { if (st.t >= acc) cur = i; acc += s.duration; });
    list.querySelectorAll('.mx-seq-item').forEach((el, i) => el.classList.toggle('playing', i === cur && st.playing));
  };
  const tick = (now) => {
    if (!st.playing) return;
    const dt = (now - last) / 1000; last = now;
    let t = st.t + dt;
    if (t >= eng.duration) t = 0;
    seek(t);
    raf = requestAnimationFrame(tick);
  };
  const setPlaying = (p) => {
    st.playing = p;
    playBtn.innerHTML = p ? '<svg viewBox="0 0 24 24"><path d="M7 5h4v14H7zM13 5h4v14h-4z" fill="currentColor" stroke="none"/></svg>' : icon('play');
    cancelAnimationFrame(raf);
    if (p) { last = performance.now(); raf = requestAnimationFrame(tick); }
    seek(st.t);
  };
  playBtn.onclick = () => setPlaying(!st.playing);
  scrub.addEventListener('input', () => { setPlaying(false); seek(+scrub.value); });

  const drawList = () => {
    list.innerHTML = '';
    st.scenes.forEach((s, i) => {
      const T = TEMPLATES[s.template];
      const durIn = h('input', { type: 'number', min: 0.8, max: 12, step: 0.1, value: s.duration, title: 'Durée (s)' });
      durIn.addEventListener('change', () => { s.duration = clamp(+durIn.value || T.duration, 0.8, 12); reload(); });
      durIn.addEventListener('keydown', (e) => e.stopPropagation());
      const item = h('div', { class: `mx-seq-item ${i === st.sel ? 'sel' : ''}`, onclick: (e) => { if (e.target.closest('button, input')) return; st.sel = i; st.tab = 'props'; drawList(); drawProps(); setPlaying(false); seek(sceneStart(i) + Math.min(s.duration * 0.8, s.duration - 0.2)); } },
        h('span', { class: 'mx-seq-n' }, String(i + 1)),
        h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', {}, T.label), h('small', { class: 'ellip' }, String(s.props.text || s.props.title || s.props.brand || s.props.value || s.props.name || '').replace(/\*\*/g, ''))),
        durIn, h('span', { class: 'dim', style: { fontSize: '11px' } }, 's'),
        h('div', { class: 'mx-seq-btns' },
          h('button', { class: 'icon-btn', title: 'Monter', disabled: i === 0, html: '<svg viewBox="0 0 24 24"><path d="M6 15l6-6 6 6"/></svg>', onclick: () => { [st.scenes[i - 1], st.scenes[i]] = [st.scenes[i], st.scenes[i - 1]]; st.sel = i - 1; drawList(); reload(); } }),
          h('button', { class: 'icon-btn', title: 'Descendre', disabled: i === st.scenes.length - 1, html: icon('chev'), onclick: () => { [st.scenes[i + 1], st.scenes[i]] = [st.scenes[i], st.scenes[i + 1]]; st.sel = i + 1; drawList(); reload(); } }),
          h('button', { class: 'icon-btn', title: 'Dupliquer', html: icon('copy'), onclick: () => { st.scenes.splice(i + 1, 0, structuredClone(s)); drawList(); reload(); } }),
          h('button', { class: 'icon-btn', title: 'Supprimer', disabled: st.scenes.length <= 1, html: icon('trash'), onclick: () => { st.scenes.splice(i, 1); st.sel = Math.max(0, Math.min(st.sel, st.scenes.length - 1)); drawList(); drawProps(); reload(); } })));
      list.append(item);
    });
    const add = h('select', { class: 'mx-add', onchange: (e) => {
      const k = e.target.value; if (!k) return;
      st.scenes.splice(st.sel + 1, 0, { template: k, duration: TEMPLATES[k].duration, transition: 'float', props: MotionEngine.defaults(k) });
      st.sel += 1; e.target.value = ''; drawList(); drawProps(); reload(); seek(sceneStart(st.sel) + 0.1); setPlaying(true);
    } }, h('option', { value: '' }, '+ Ajouter un plan…'), ...Object.entries(TEMPLATES).map(([k, T]) => h('option', { value: k }, `${T.label} — ${T.desc.split('.')[0]}`)));
    list.append(add);
    const total = st.scenes.reduce((a, s) => a + s.duration, 0);
    list.append(h('div', { class: 'ctx-hint' }, `${st.scenes.length} plans · ${total.toFixed(1)} s · ${W}×${H}`));
  };

  const fieldCtl = (s, f) => {
    const v = s.props[f.key];
    const onv = (val) => { s.props[f.key] = val; reloadSoft(); };
    let c;
    if (f.type === 'textarea' || f.type === 'lines') { c = h('textarea', { rows: f.type === 'lines' ? 4 : 3 }, v ?? ''); c.addEventListener('input', () => onv(c.value)); }
    else if (f.type === 'number') { c = h('input', { type: 'number', value: v ?? 0 }); c.addEventListener('input', () => onv(+c.value)); }
    else if (f.type === 'icon') { c = h('select', {}, ...Object.keys(MX_ICONS).map(k => h('option', { value: k, selected: k === v }, k))); c.addEventListener('change', () => onv(c.value)); }
    else { c = h('input', { type: 'text', value: v ?? '' }); c.addEventListener('input', () => onv(c.value)); }
    c.addEventListener('keydown', (e) => e.stopPropagation());
    return h('div', { class: 'mx-field' }, h('label', {}, f.label), c);
  };
  let softTimer = 0;
  const reloadSoft = () => { clearTimeout(softTimer); softTimer = setTimeout(() => { const t = st.t; eng.load(spec()); scrub.max = eng.duration; seek(t); drawListLabels(); }, 120); };
  const drawListLabels = () => {
    list.querySelectorAll('.mx-seq-item small').forEach((sm, i) => { const p = st.scenes[i]?.props || {}; sm.textContent = String(p.text || p.title || p.brand || p.value || p.name || '').replace(/\*\*/g, ''); });
  };
  const drawProps = () => {
    props.innerHTML = '';
    const tabs = h('div', { class: 'gen-tabs' });
    for (const [k, l] of [['props', 'Plan'], ['style', 'Style'], ...(st.storyboard ? [['storyboard', 'Storyboard']] : [])])
      tabs.append(h('button', { class: st.tab === k ? 'active' : '', onclick: () => { st.tab = k; drawProps(); } }, l));
    props.append(tabs);
    if (st.tab === 'props') {
      const s = st.scenes[st.sel]; if (!s) return;
      const T = TEMPLATES[s.template];
      props.append(h('div', { class: 'mx-props-head' }, h('b', {}, T.label), h('small', { class: 'dim' }, T.desc)));
      const tpl = h('select', {}, ...Object.entries(TEMPLATES).map(([k, X]) => h('option', { value: k, selected: k === s.template }, X.label)));
      tpl.addEventListener('change', () => { s.template = tpl.value; s.props = { ...MotionEngine.defaults(tpl.value), text: s.props.text || MotionEngine.defaults(tpl.value).text }; if (!s.props.text) delete s.props.text; drawList(); drawProps(); reload(); });
      props.append(h('div', { class: 'mx-field' }, h('label', {}, 'Modèle'), tpl));
      for (const f of T.fields) props.append(fieldCtl(s, f));
      const tr = h('select', {}, ...[['float', 'Flottement (scale + fade)'], ['zoom', 'Zoom doux'], ['slide', 'Glissement']].map(([k, l]) => h('option', { value: k, selected: s.transition === k }, l)));
      tr.addEventListener('change', () => { s.transition = tr.value; reloadSoft(); });
      props.append(h('div', { class: 'mx-field' }, h('label', {}, 'Transition'), tr));
      props.append(h('div', { class: 'ctx-hint' }, 'Astuce : entourez un mot de **astérisques** pour le mettre en pill lumineuse.'));
    } else if (st.tab === 'style') {
      const bg = h('select', {}, h('option', { value: 'style', selected: st.background === 'style' }, 'Fond nuit animé (#0A0F2D → #1A0B3C)'), h('option', { value: 'transparent', selected: st.background === 'transparent' }, 'Transparent (incrustation sur la vidéo)'));
      bg.addEventListener('change', () => { st.background = bg.value; reload(); });
      const a1 = h('input', { type: 'color', value: st.accent }); a1.addEventListener('input', () => { st.accent = a1.value; reloadSoft(); });
      const a2 = h('input', { type: 'color', value: st.accent2 }); a2.addEventListener('input', () => { st.accent2 = a2.value; reloadSoft(); });
      props.append(h('div', { class: 'mx-field' }, h('label', {}, 'Fond'), bg),
        h('div', { class: 'mx-field' }, h('label', {}, 'Accents (bleu électrique → cyan)'), h('div', { class: 'row gap' }, a1, a2,
          h('button', { class: 'btn small', onclick: () => { st.accent = '#4D7CFF'; st.accent2 = '#00D4FF'; a1.value = st.accent; a2.value = st.accent2; reloadSoft(); } }, 'Palette TROISCOUPS'))),
        h('div', { class: 'ctx-hint' }, 'Le style respecte la charte : fond sombre premium, glow subtil, cartes UI flottantes, typographie ultra-clean, mots clés en pills.'));
    } else {
      const sb = st.storyboard;
      props.append(h('div', { class: 'mx-md', html: mdToHtml(sb.markdown || '') }),
        h('div', { class: 'row gap', style: { marginTop: '8px', flexWrap: 'wrap' } },
          h('button', { class: 'btn small', html: `${icon('copy')} Copier le prompt (EN)`, onclick: () => copyText(sb.prompt_en || '') }),
          h('button', { class: 'btn small', html: `${icon('copy')} Copier le storyboard`, onclick: () => copyText(sb.markdown || '') })),
        sb.source === 'secours' ? h('div', { class: 'ctx-hint', style: { color: '#ffb400' } }, 'IA locale indisponible : storyboard de secours. Configurez Ollama / llama.cpp pour un storyboard sur mesure.') : null);
    }
  };

  const voiceSel = h('select', {}, h('option', { value: '' }, 'Sans voix off'), ...(S.voices || []).map(v => h('option', { value: v.id }, `Voix : ${v.name}`)));
  const body = h('div', { class: 'mx-studio' },
    h('div', { class: 'mx-col-left' }, h('div', { class: 'mx-colhead' }, 'Séquence'), list),
    h('div', { class: 'mx-col-center' }, stageBox, h('div', { class: 'mx-transport' }, playBtn, scrub, tlabel)),
    h('div', { class: 'mx-col-right' }, props));
  const dlg = modal({ title: `${icon('motion')} Studio Motion <span class="chip" style="margin-left:6px">High-End SaaS · TROISCOUPS</span>`, body, wide: true,
    onClose: () => { st.playing = false; cancelAnimationFrame(raf); ro.disconnect(); },
    buttons: [
      { label: 'Fermer' },
      ...(st.storyboard ? [{ label: 'Générer avec voix off', keepOpen: true, action: async () => {
        if (!voiceSel.value) { toast('Choisissez une voix dans la liste (à gauche du bouton).', 'warning'); return false; }
        const sb = { ...st.storyboard, segments: st.scenes.map((s, i) => ({ ...(st.storyboard.segments[i] || {}), template: s.template, props: s.props,
          start: sceneStart(i), end: sceneStart(i) + s.duration })) };
        await store.run('motion_video', { storyboard: sb, voice: voiceSel.value, background: st.background, start: store.time });
        toast('Rendu + voix off en cours (Assistant › Activité)…'); dlg.close();
      } }] : []),
      { label: 'Rendre et ajouter à la timeline', primary: true, action: async () => {
        await store.run('motion_render', { scenes: spec().scenes, background: st.background, accent: st.accent, accent2: st.accent2, start: store.time,
          storyboard: st.storyboard ? { concept: st.storyboard.concept } : undefined });
        toast('Rendu motion design lancé : suivez-le dans l’assistant (Activité).');
      } },
    ] });
  dlg.el.classList.add('mx-modal');
  if (st.storyboard) dlg.el.querySelector('.modal-foot').prepend(voiceSel);
  const ro = new ResizeObserver(fit); ro.observe(stageBox);
  inner.style.width = W + 'px'; inner.style.height = H + 'px';
  drawList(); drawProps();
  requestAnimationFrame(() => { fit(); reload(); seek(Math.min(1.2, eng.duration)); setPlaying(true); });
  document.addEventListener('keydown', function onKey(e) {
    if (!dlg.el.isConnected) return document.removeEventListener('keydown', onKey, true);
    if (e.key === ' ' && !e.target.matches('input, textarea, select')) { e.preventDefault(); e.stopPropagation(); setPlaying(!st.playing); }
  }, true);
}

function mdToHtml(md) {
  const escH = (s) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  return md.split('\n').map((l) => {
    let x = escH(l).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\*(.+?)\*/g, '<i>$1</i>');
    if (x.startsWith('### ')) return `<h5>${x.slice(4)}</h5>`;
    if (/^\s{2}- /.test(l)) return `<div class="md-sub">${x.trim().slice(2)}</div>`;
    if (x.startsWith('- ')) return `<div class="md-li">${x.slice(2)}</div>`;
    return x ? `<p>${x}</p>` : '';
  }).join('');
}
