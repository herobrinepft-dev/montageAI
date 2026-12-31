// Panneaux latéraux : Médias, Effets, Transitions, Texte, Générateurs (3D/VFX), IA & MCP
import { store } from './store.js';
import { assetUrl, mediaUrl, fileUrl, win, upload } from './api.js';
import { $, h, icon, fmtDur, toast, showMenu, modal, rangeFill, copyText, clamp } from './util.js';
import { voicePanel, localAiPanel, blenderPanel } from './panels_ext.js';
import { motionPanel } from './motion_ui.js';

const TABS = [
  ['media', 'media', 'Médias'], ['fx', 'fx', 'Effets'], ['transitions', 'transition', 'Transitions'],
  ['text', 'text', 'Texte'], ['motion', 'motion', 'Motion design'], ['voice', 'mic', 'Voix off'], ['gen', 'sparkle', 'Générateurs 3D & VFX'],
  ['blender', 'blender', 'Blender'], ['localai', 'cpu', 'IA locale (Ollama / llama.cpp)'], ['ai', 'ai', 'IA & MCP (Claude)'],
];

export class Panels {
  constructor(rail, panel, actions) {
    this.rail = rail; this.panel = panel; this.actions = actions;
    this.tab = localStorage.leftTab || 'media';
    this.filter = { q: '', kind: 'all' };
    this.genTab = 'scene';
    this.scene = defaultScene();
    this.activity = [];
    for (const [id, ic, label] of TABS) {
      this.rail.append(h('button', { class: `rail-btn ${id === 'ai' ? 'ai' : ''}`, 'data-tab': id, html: `${icon(ic)}<span class="tip">${label}</span>`, onclick: () => this.show(id) }));
    }
    this.rail.append(h('div', { class: 'rail-spacer' }),
      h('button', { class: 'rail-btn', html: `${icon('settings')}<span class="tip">Paramètres</span>`, onclick: () => actions.settings() }));
    store.on('project', () => { if (['media', 'ai'].includes(this.tab)) this.renderSoft(); });
    store.on('activity', (a) => { this.activity.push(a); if (this.activity.length > 200) this.activity.shift(); this.appendLog(a); });
    this.show(this.tab);
  }

  show(tab) {
    this.tab = tab; localStorage.leftTab = tab;
    this.rail.querySelectorAll('.rail-btn[data-tab]').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
    this.render();
  }
  renderSoft() {
    if (this.panel.contains(document.activeElement) && document.activeElement.matches('input,textarea,select')) return;
    const body = this.panel.querySelector('.panel-body'); const s = body?.scrollTop || 0;
    this.render(false);
    const nb = this.panel.querySelector('.panel-body'); if (nb) nb.scrollTop = s;
  }
  render(anim = true) {
    this.panel.innerHTML = '';
    const wrap = h('div', { class: anim ? 'panel-anim' : '', style: { display: 'flex', flexDirection: 'column', minHeight: 0, height: '100%' } });
    this.panel.append(wrap);
    ({ media: () => this.media(wrap), fx: () => this.fx(wrap), transitions: () => this.transitions(wrap), text: () => this.text(wrap), gen: () => this.gen(wrap), ai: () => this.ai(wrap),
       motion: () => motionPanel(this, wrap), voice: () => voicePanel(this, wrap), localai: () => localAiPanel(this, wrap), blender: () => blenderPanel(this, wrap) }[this.tab] || (() => this.media(wrap)))();
  }

  // ================================================================== médias
  media(wrap) {
    const p = store.project; if (!p) return;
    const all = Object.values(p.media);
    wrap.append(h('div', { class: 'panel-head' }, h('h3', {}, `Médias du projet`), h('span', { class: 'chip' }, all.length),
      h('div', { class: 'grow' }),
      h('button', { class: 'btn small primary', html: `${icon('plus')} Importer`, onclick: () => this.actions.importMedia() })));
    const q = h('input', { type: 'text', placeholder: 'Rechercher…', value: this.filter.q, oninput: (e) => { this.filter.q = e.target.value; this.fillGrid(grid); } });
    q.addEventListener('keydown', e => e.stopPropagation());
    wrap.append(h('div', { class: 'search', html: icon('search') }, q));
    const chips = h('div', { class: 'chips', style: { padding: '0 14px' } });
    for (const [k, l] of [['all', 'Tout'], ['video', 'Vidéos'], ['image', 'Images'], ['audio', 'Audio'], ['gen', 'Générés']])
      chips.append(h('span', { class: `chip clickable ${this.filter.kind === k ? 'sel' : ''}`, onclick: () => { this.filter.kind = k; this.render(false); } }, l));
    wrap.append(chips);
    const body = h('div', { class: 'panel-body' });
    const grid = h('div', { class: 'media-grid' });
    body.append(grid);
    wrap.append(body);
    this.fillGrid(grid);
    body.addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); } });
  }
  fillGrid(grid) {
    const p = store.project;
    grid.innerHTML = '';
    const q = this.filter.q.toLowerCase();
    const items = Object.values(p.media).filter(m => (!q || m.name.toLowerCase().includes(q)) &&
      (this.filter.kind === 'all' || (this.filter.kind === 'gen' ? m.generated : m.kind === this.filter.kind)));
    if (!items.length) {
      grid.style.display = 'block';
      grid.append(h('div', { class: 'empty-panel', html: `${icon('folder')}<div><b>Aucun média</b></div><div class="ctx-hint">Importez des fichiers ou glissez-les dans la fenêtre.</div>` }));
      return;
    }
    grid.style.display = '';
    for (const m of items) grid.append(this.mediaCard(m));
  }
  mediaCard(m) {
    const thumb = h('div', { class: `media-thumb ${m.kind === 'audio' ? 'audio' : ''}` });
    if (m.thumb) thumb.style.backgroundImage = `url("${assetUrl(m.id, 'thumb', m.key)}")`;
    else if (m.kind === 'audio') thumb.innerHTML = icon('music');
    if (m.status === 'processing') thumb.append(h('div', { class: 'spinner' }));
    if (m.status === 'missing') thumb.append(h('span', { class: 'badge', style: { background: '#e5484d' } }, 'INTROUVABLE'));
    const badges = h('div', { class: 'media-badges' });
    if (m.generated) badges.append(h('span', { class: 'badge gen' }, m.generated.kind === 'scene3d' ? '3D' : 'VFX'));
    if (m.analysis) badges.append(h('span', { class: 'badge ai', title: 'Analysé par l\'IA' }, 'IA'));
    if (m.transcript) badges.append(h('span', { class: 'badge ai', title: 'Transcrit' }, 'TXT'));
    if (m.proxy) badges.append(h('span', { class: 'badge', title: 'Proxy de lecture' }, 'PROXY'));
    thumb.append(badges);
    if (m.kind !== 'image') thumb.append(h('span', { class: 'media-dur' }, fmtDur(m.duration)));
    const card = h('div', { class: `media-card ${store.selectedMedia === m.id ? 'sel' : ''}`, draggable: 'true', title: m.path },
      thumb,
      h('button', { class: 'media-add', title: 'Ajouter à la timeline', html: icon('plus'), onclick: (e) => { e.stopPropagation(); store.run('add_clip', { media_id: m.id }); } }),
      h('div', { class: 'media-name' }, m.name),
      h('div', { class: 'media-meta' }, [m.width ? `${m.width}×${m.height}` : null, m.fps ? `${Math.round(m.fps)} i/s` : null, m.kind === 'audio' ? `${(m.sampleRate / 1000).toFixed(1)} kHz` : null].filter(Boolean).join(' · ')));
    card.addEventListener('dragstart', (e) => { e.dataTransfer.setData('application/x-media', m.id); e.dataTransfer.effectAllowed = 'copy'; });
    card.addEventListener('click', () => { store.selectedMedia = m.id; this.panel.querySelectorAll('.media-card').forEach(c => c.classList.remove('sel')); card.classList.add('sel'); });
    card.addEventListener('dblclick', () => this.actions.sourceMonitor(m));
    card.addEventListener('contextmenu', (e) => { e.preventDefault(); this.mediaMenu(e, m); });
    return card;
  }
  mediaMenu(e, m) {
    const av = m.kind !== 'image';
    showMenu(e.clientX, e.clientY, [
      { label: 'Ajouter à la timeline', icon: 'plus', action: () => store.run('add_clip', { media_id: m.id }) },
      { label: 'Insérer à la tête de lecture', icon: 'film', action: () => store.run('add_clip', { media_id: m.id, start: store.time }) },
      m.kind === 'audio' ? { label: 'Utiliser comme musique de fond', icon: 'music', action: () => store.run('add_music', { media_id: m.id }) } : null,
      av ? { label: 'Moniteur source (points d\'entrée/sortie)', icon: 'play', action: () => this.actions.sourceMonitor(m) } : null,
      '-',
      av ? { label: 'Analyser avec l\'IA', icon: 'ai', action: () => store.run('analyze_media', { media_ids: [m.id], force: true }) } : null,
      m.kind === 'video' ? { label: 'Meilleurs moments…', icon: 'sparkle', action: () => this.actions.bestMoments(m) } : null,
      m.hasAudio ? { label: 'Transcrire (Whisper)', icon: 'sub', action: () => store.run('transcribe_media', { media_id: m.id, wait: false }).then(() => toast('Transcription lancée')) } : null,
      m.kind === 'audio' ? { label: 'Marqueurs sur les temps (tempo)', icon: 'marker', action: async () => { const r = await store.run('add_beat_markers', { media_id: m.id, every: 4 }); toast(`${r.markers} marqueurs · ${r.bpm} BPM`, 'success'); } } : null,
      m.kind === 'audio' ? { label: 'Détecter le tempo', icon: 'music', action: async () => { const r = await store.run('detect_beats', { media_id: m.id }); toast(`${m.name} : ${r.bpm} BPM, ${r.beatCount} temps`, 'success'); } } : null,
      '-',
      { label: 'Renommer', action: () => { const n = prompt('Nouveau nom', m.name); if (n) store.run('rename_media', { media_id: m.id, name: n }); } },
      { label: 'Afficher dans l\'explorateur', icon: 'folder', action: () => win.dialog('reveal', { path: m.path }) },
      { label: 'Retirer du projet', icon: 'trash', danger: true, action: () => store.run('remove_media', { media_id: m.id }) },
    ]);
  }

  // ================================================================== effets
  fx(wrap) {
    wrap.append(h('div', { class: 'panel-head' }, h('h3', {}, 'Effets & étalonnage')));
    const body = h('div', { class: 'panel-body' });
    body.append(h('div', { class: 'ctx-hint', style: { marginBottom: '8px' } }, 'Glissez sur un clip, ou cliquez pour l\'appliquer à la sélection.'));
    body.append(h('div', { class: 'section-title' }, 'Looks'));
    const lg = h('div', { class: 'look-grid' });
    const swatches = { cinematic: 'linear-gradient(135deg,#1c3b4a,#c88a4a)', warm: 'linear-gradient(135deg,#ff9a3c,#ffcf70)', cold: 'linear-gradient(135deg,#1b4b8f,#7fd3ff)',
      vintage: 'linear-gradient(135deg,#8a6a43,#d9c19a)', noir: 'linear-gradient(135deg,#000,#bbb)', vivid: 'linear-gradient(135deg,#ff2e63,#08d9d6)',
      dream: 'linear-gradient(135deg,#f9c5ff,#b1e5ff)', cyber: 'linear-gradient(135deg,#ff00c8,#00f0ff)' };
    for (const [k, v] of Object.entries(store.catalog.looks)) {
      const el = h('div', { class: 'look', draggable: 'true', onclick: () => this.applyToSel('apply_look', { look: k }) },
        h('div', { class: 'sw', style: { background: swatches[k] || 'var(--bg3)' } }), h('span', {}, v.name));
      el.addEventListener('dragstart', (e) => e.dataTransfer.setData('application/x-look', k));
      lg.append(el);
    }
    body.append(lg);
    const cats = {};
    for (const e of store.catalog.effects) (cats[e.category] ||= []).push(e);
    for (const [cat, list] of Object.entries(cats)) {
      body.append(h('div', { class: 'section-title' }, cat));
      const g = h('div', { class: 'fx-list' });
      for (const e of list) {
        const el = h('div', { class: 'fx-item', draggable: 'true', title: e.description || e.name, onclick: () => this.applyToSel('add_effect', { effect: e.id }) },
          h('div', { class: 'fx-ico', html: icon(e.category === 'Couleur' ? 'palette' : e.category === 'Incrustation' ? 'layers' : 'fx') }), e.name);
        el.addEventListener('dragstart', (ev) => ev.dataTransfer.setData('application/x-effect', e.id));
        g.append(el);
      }
      body.append(g);
    }
    wrap.append(body);
  }
  applyToSel(method, params) {
    const ids = [...store.selection].filter(id => store.clip(id)?.type !== 'audio');
    if (!ids.length) return toast('Sélectionnez d\'abord un ou plusieurs clips dans la timeline.', 'warning');
    store.run(method, { clip_ids: ids, ...params }).then(() => toast('Appliqué', 'success', 1500));
  }

  // ================================================================== transitions
  transitions(wrap) {
    wrap.append(h('div', { class: 'panel-head' }, h('h3', {}, 'Transitions')));
    const body = h('div', { class: 'panel-body' });
    const dur = rangeFill(h('input', { type: 'range', min: 0.1, max: 3, step: 0.05, value: localStorage.trDur || 0.6 }));
    const lbl = h('b', {}, `${(+dur.value).toFixed(2)} s`);
    dur.addEventListener('input', () => { localStorage.trDur = dur.value; lbl.textContent = `${(+dur.value).toFixed(2)} s`; });
    body.append(h('div', { class: 'field' }, h('label', {}, 'Durée'), h('div', { class: 'ctl' }, dur, lbl)));
    body.append(h('div', { class: 'ctx-hint', style: { marginBottom: '10px' } }, 'Déposez une transition sur le clip entrant : il chevauche alors le précédent pour un véritable enchaînement.'));
    const g = h('div', { class: 'tr-grid' });
    for (const [k, v] of Object.entries(store.catalog.transitions)) {
      const el = h('div', { class: 'tr', 'data-t': k, draggable: 'true', onclick: () => {
        const ids = [...store.selection]; if (!ids.length) return toast('Sélectionnez le clip entrant.', 'warning');
        ids.forEach(id => store.run('set_transition', { clip_id: id, type: k, duration: +dur.value }));
      } }, h('div', { class: 'tr-prev' }, h('i')), h('span', {}, v));
      el.addEventListener('dragstart', (e) => e.dataTransfer.setData('application/x-transition', k));
      g.append(el);
    }
    body.append(g);
    body.append(h('div', { class: 'section-title' }, 'Automatique'));
    body.append(h('button', { class: 'btn block', onclick: async () => {
      const tr = [...store.project.tracks].reverse().find(t => t.kind === 'video');
      const clips = store.clipsOn(tr.id).slice(1);
      for (const c of clips) await store.run('set_transition', { clip_id: c.id, type: 'fade', duration: +dur.value });
      toast(`${clips.length} fondus enchaînés ajoutés`, 'success');
    } }, 'Fondus entre tous les plans de « Vidéo 1 »'));
    wrap.append(body);
  }

  // ================================================================== textes
  text(wrap) {
    wrap.append(h('div', { class: 'panel-head' }, h('h3', {}, 'Titres & textes')));
    const body = h('div', { class: 'panel-body' });
    body.append(h('div', { class: 'ctx-hint', style: { marginBottom: '8px' } }, 'Cliquez pour ajouter à la tête de lecture, ou glissez sur la timeline.'));
    const g = h('div', { class: 'txt-grid' });
    for (const [k, v] of Object.entries(store.catalog.textPresetsFull)) {
      const t = v.text;
      const sample = h('div', { style: { fontFamily: t.font || 'Segoe UI', fontWeight: t.bold ? 700 : 400, color: t.color, fontSize: '16px', textAlign: 'center', padding: '0 6px', lineHeight: 1.1,
        WebkitTextStroke: t.stroke ? `${Math.min(1.5, t.stroke / 3)}px ${t.strokeColor || '#000'}` : '', background: t.bg ? t.bg : '', borderRadius: '3px', textShadow: t.glow ? `0 0 10px ${t.color}` : (t.shadow ? '2px 2px 0 rgba(0,0,0,.5)' : '') } }, t.content.split('\n')[0]);
      const el = h('div', { class: 'txt-card', draggable: 'true', onclick: () => store.run('add_text', { content: t.content, preset: k }).then(r => store.select(r.clipId)) }, sample, h('span', { class: 'lbl' }, v.name));
      el.addEventListener('dragstart', (e) => e.dataTransfer.setData('application/x-textpreset', k));
      g.append(el);
    }
    body.append(g);
    body.append(h('div', { class: 'section-title' }, 'Titre 3D extrudé'));
    body.append(h('button', { class: 'btn block', html: `${icon('cube')} Ouvrir le générateur de titres 3D`, onclick: () => { this.genTab = 'title'; this.show('gen'); } }));
    body.append(h('div', { class: 'section-title' }, 'Sous-titres'));
    body.append(h('button', { class: 'btn block grad', html: `${icon('sub')} Sous-titres automatiques (IA)`, onclick: () => this.actions.autoSubs() }));
    body.append(h('button', { class: 'btn block', style: { marginTop: '8px' }, html: `${icon('download')} Exporter en .srt`, onclick: async () => {
      const path = await win.dialog('save_srt'); if (path) { const r = await store.run('export_srt', { path }); toast(`${r.count} sous-titres exportés`, 'success'); }
    } }));
    wrap.append(body);
  }

  // ================================================================== générateurs
  gen(wrap) {
    wrap.append(h('div', { class: 'panel-head' }, h('h3', {}, 'Générateurs 3D & VFX')));
    const body = h('div', { class: 'panel-body' });
    const tabs = h('div', { class: 'gen-tabs' });
    for (const [k, l] of [['scene', 'Scène 3D'], ['title', 'Titre 3D'], ['particles', 'Particules'], ['bg', 'Fonds']])
      tabs.append(h('button', { class: this.genTab === k ? 'active' : '', onclick: () => { this.genTab = k; this.render(false); } }, l));
    body.append(tabs);
    ({ scene: () => this.genScene(body), title: () => this.genTitle(body), particles: () => this.genParticles(body), bg: () => this.genBg(body) })[this.genTab]();
    wrap.append(body);
  }
  f(label, ...ctl) { return h('div', { class: 'field' }, h('label', {}, label), h('div', { class: 'ctl' }, ...ctl)); }
  num(obj, key, min, max, step) {
    const r = rangeFill(h('input', { type: 'range', min, max, step, value: obj[key] }));
    const n = h('input', { type: 'number', min, max, step, value: obj[key] });
    r.oninput = () => { obj[key] = +r.value; n.value = r.value; };
    n.onchange = () => { obj[key] = +n.value; r.value = n.value; r.dispatchEvent(new Event('input')); };
    return [r, n];
  }
  genScene(body) {
    const s = this.scene;
    body.append(h('div', { class: 'section-title' }, 'Modèles prêts'));
    const pre = h('div', { class: 'chips' });
    for (const [k, l] of Object.entries(SCENE_PRESETS)) pre.append(h('span', { class: 'chip clickable', onclick: () => { this.scene = structuredClone(SCENE_PRESETS[k].scene); this.render(false); } }, SCENE_PRESETS[k].name));
    body.append(pre);
    body.append(h('div', { class: 'section-title' }, 'Objets'));
    const list = h('div', { class: 'obj-list' });
    s.objects.forEach((o, i) => {
      const shape = h('select', { onchange: (e) => { o.shape = e.target.value; } }, ...SHAPES.map(([v, l]) => h('option', { value: v, selected: o.shape === v }, l)));
      const color = h('input', { type: 'color', value: o.color, oninput: (e) => o.color = e.target.value });
      const anim = h('select', { onchange: (e) => applyAnim(o, e.target.value) }, ...[['spin', 'Rotation'], ['float', 'Flottement'], ['bounce', 'Rebond'], ['appear', 'Apparition'], ['still', 'Fixe']].map(([v, l]) => h('option', { value: v, selected: animOf(o) === v }, l)));
      const wire = h('input', { type: 'checkbox', checked: !!o.wireframe, title: 'Fil de fer', onchange: (e) => o.wireframe = e.target.checked });
      const pos = h('input', { type: 'text', value: o.position.join(', '), title: 'Position x, y, z', style: { width: '78px' }, onchange: (e) => o.position = e.target.value.split(',').map(Number).map(v => v || 0) });
      list.append(h('div', { class: 'obj-row' }, shape, color, anim, pos, wire,
        h('button', { class: 'icon-btn', html: icon('close'), onclick: () => { s.objects.splice(i, 1); this.render(false); } })));
      if (o.shape === 'model') list.append(h('div', { class: 'ctx-hint', style: { margin: '-2px 0 4px 6px' } }, o.path ? o.path.split(/[\\/]/).pop() : 'aucun fichier'));
    });
    body.append(list);
    body.append(h('div', { class: 'row gap' },
      h('button', { class: 'btn small', html: `${icon('plus')} Objet`, onclick: () => { s.objects.push({ shape: 'sphere', color: randColor(), position: [rand(-2, 2), rand(-0.8, 0.8), rand(-1, 1)], scale: 0.8, spin: [0, 60, 0], metallic: 0.4 }); this.render(false); } }),
      h('button', { class: 'btn small', html: `${icon('folder')} Modèle .obj/.glb/.stl`, onclick: async () => { const p = await win.dialog('open_model'); if (p) { s.objects.push({ shape: 'model', path: p, color: '#d8d8e8', position: [0, 0, 0], scale: 1.4, spin: [0, 40, 0], metallic: 0.5 }); this.render(false); } } })));
    body.append(h('div', { class: 'section-title' }, 'Caméra & rendu'));
    body.append(this.f('Durée (s)', ...this.num(s, 'duration', 1, 30, 0.5)));
    body.append(this.f('Orbite (°/s)', ...this.num(s.camera, 'orbit', -120, 120, 1)));
    body.append(this.f('Distance', ...this.num(s.camera, 'distance', 2, 20, 0.1)));
    body.append(this.f('Hauteur', ...this.num(s.camera, 'height', -5, 8, 0.1)));
    const bgSel = h('select', { onchange: (e) => { s.background = e.target.value === 'none' ? null : e.target.value === 'grad' ? { gradient: ['#0b1030', '#3a0d5c'] } : '#101018'; this.render(false); } },
      h('option', { value: 'none', selected: !s.background }, 'Transparent (incrustation)'), h('option', { value: 'color', selected: typeof s.background === 'string' }, 'Couleur unie'), h('option', { value: 'grad', selected: !!s.background?.gradient }, 'Dégradé'));
    body.append(this.f('Fond', bgSel));
    if (typeof s.background === 'string') body.append(this.f('Couleur fond', h('input', { type: 'color', value: s.background, oninput: (e) => s.background = e.target.value })));
    if (s.background?.gradient) body.append(this.f('Dégradé', h('input', { type: 'color', value: s.background.gradient[0], oninput: (e) => s.background.gradient[0] = e.target.value }), h('input', { type: 'color', value: s.background.gradient[1], oninput: (e) => s.background.gradient[1] = e.target.value })));
    const glow = h('input', { type: 'checkbox', checked: !!s.glow, onchange: (e) => s.glow = e.target.checked });
    body.append(this.f('Lueur', glow));
    body.append(h('button', { class: 'btn block grad', style: { marginTop: '12px' }, html: `${icon('cube')} Générer la scène 3D`, onclick: () => this.runGen('generate_3d', { scene: structuredClone(s) }) }));
    body.append(h('div', { class: 'ctx-hint' }, 'Rendu logiciel anticrénelé, fond transparent par défaut (WebM VP9 alpha), placé à la tête de lecture.'));
  }
  genTitle(body) {
    const t = this.title3d ||= { text: 'MONTAGE AI', duration: 4, color: '#ffffff', side_color: '#7c5cff', font: 'Impact', size: 200, depth: 24, animation: 'rise' };
    const txt = h('input', { type: 'text', value: t.text, oninput: (e) => t.text = e.target.value });
    txt.addEventListener('keydown', e => e.stopPropagation());
    body.append(this.f('Texte', txt));
    body.append(this.f('Police', h('select', { onchange: (e) => t.font = e.target.value }, ...store.catalog.fonts.map(f => h('option', { value: f, selected: f === t.font }, f)))));
    body.append(this.f('Couleurs', h('input', { type: 'color', value: t.color, oninput: (e) => t.color = e.target.value }), h('span', { class: 'dim' }, 'face'),
      h('input', { type: 'color', value: t.side_color, oninput: (e) => t.side_color = e.target.value }), h('span', { class: 'dim' }, 'relief')));
    body.append(this.f('Taille', ...this.num(t, 'size', 40, 400, 1)));
    body.append(this.f('Profondeur', ...this.num(t, 'depth', 2, 80, 1)));
    body.append(this.f('Durée (s)', ...this.num(t, 'duration', 1, 20, 0.5)));
    body.append(this.f('Animation', h('select', { onchange: (e) => t.animation = e.target.value }, ...[['rise', 'Montée'], ['zoom', 'Zoom'], ['none', 'Aucune']].map(([v, l]) => h('option', { value: v, selected: t.animation === v }, l)))));
    body.append(h('button', { class: 'btn block grad', style: { marginTop: '12px' }, html: `${icon('text')} Générer le titre 3D`, onclick: () => this.runGen('generate_title3d', { ...t }) }));
  }
  genParticles(body) {
    const p = this.particles ||= { type: 'confetti', duration: 5, speed: 1, colors: [] };
    const types = { snow: 'Neige', confetti: 'Confettis', sparks: 'Étincelles', bokeh: 'Bokeh', stars: 'Étoiles', rain: 'Pluie', fireflies: 'Lucioles', bubbles: 'Bulles', dust: 'Poussière' };
    const g = h('div', { class: 'shape-grid' });
    for (const [k, l] of Object.entries(types)) g.append(h('button', { class: 'shape-btn', style: p.type === k ? { borderColor: 'var(--accent)', color: 'var(--text)' } : {}, onclick: () => { p.type = k; this.render(false); } }, l));
    body.append(g);
    body.append(this.f('Durée (s)', ...this.num(p, 'duration', 1, 30, 0.5)));
    body.append(this.f('Vitesse', ...this.num(p, 'speed', 0.2, 3, 0.1)));
    const c1 = h('input', { type: 'color', value: p.colors[0] || '#ffffff' });
    const use = h('input', { type: 'checkbox', checked: p.colors.length > 0, onchange: (e) => { p.colors = e.target.checked ? [c1.value] : []; } });
    c1.oninput = () => { if (use.checked) p.colors = [c1.value]; };
    body.append(this.f('Couleur perso.', use, c1));
    body.append(h('button', { class: 'btn block grad', style: { marginTop: '12px' }, html: `${icon('sparkle')} Générer les particules`, onclick: () => this.runGen('generate_particles', { ...p, colors: p.colors.length ? p.colors : undefined }) }));
    body.append(h('div', { class: 'ctx-hint' }, 'Calque transparent ajouté sur une piste au-dessus de vos images.'));
  }
  genBg(body) {
    const b = this.bg ||= { type: 'aurora', duration: 6, speed: 1, colors: ['#1a0b3d', '#7c5cff', '#00d4ff'] };
    const types = { gradient: 'Dégradé', aurora: 'Aurore', synthwave: 'Synthwave', plasma: 'Plasma', starfield: 'Étoiles', waves: 'Vagues' };
    const g = h('div', { class: 'shape-grid' });
    for (const [k, l] of Object.entries(types)) g.append(h('button', { class: 'shape-btn', style: b.type === k ? { borderColor: 'var(--accent)', color: 'var(--text)' } : {}, onclick: () => { b.type = k; this.render(false); } }, l));
    body.append(g);
    body.append(this.f('Couleurs', ...b.colors.map((c, i) => h('input', { type: 'color', value: c, oninput: (e) => b.colors[i] = e.target.value }))));
    body.append(this.f('Durée (s)', ...this.num(b, 'duration', 1, 60, 0.5)));
    body.append(this.f('Vitesse', ...this.num(b, 'speed', 0.2, 3, 0.1)));
    body.append(h('button', { class: 'btn block grad', style: { marginTop: '12px' }, html: `${icon('layers')} Générer le fond animé`, onclick: () => this.runGen('generate_background', { ...b }) }));
  }
  async runGen(method, params) {
    toast('Génération lancée… (voir la barre d\'état)');
    try { await store.run(method, { ...params, start: store.time, wait: false }); } catch {}
  }

  // ================================================================== IA & MCP
  ai(wrap) {
    wrap.append(h('div', { class: 'panel-head' }, h('h3', { html: `${icon('ai')} Intelligence artificielle` })));
    const body = h('div', { class: 'panel-body' });
    const p = store.project;
    const audio = Object.values(p.media).filter(m => m.kind === 'audio');
    const a = this.auto ||= { style: 'dynamic', target_duration: 30, music_media_id: '', title: '', subtitles: false, aspect: '', look: 'auto' };
    const hero = h('div', { class: 'ai-hero' },
      h('h4', { html: `${icon('wand')} Montage automatique` }),
      h('p', {}, 'Analyse vos rushes, choisit les meilleurs passages, monte, étalonne, ajoute titre, musique calée sur le rythme et sous-titres.'));
    const style = h('select', { onchange: (e) => a.style = e.target.value }, ...[['dynamic', 'Dynamique'], ['cinematic', 'Cinématique'], ['vlog', 'Vlog (parole)'], ['social', 'Réseaux sociaux 9:16'], ['documentary', 'Documentaire']].map(([v, l]) => h('option', { value: v, selected: a.style === v }, l)));
    const music = h('select', { onchange: (e) => a.music_media_id = e.target.value }, h('option', { value: '' }, 'Sans musique'), ...audio.map(m => h('option', { value: m.id, selected: a.music_media_id === m.id }, m.name)));
    const title = h('input', { type: 'text', placeholder: 'Titre d\'ouverture (facultatif)', value: a.title, oninput: (e) => a.title = e.target.value });
    title.addEventListener('keydown', e => e.stopPropagation());
    const aspect = h('select', { onchange: (e) => a.aspect = e.target.value }, ...[['', 'Format du projet'], ['16:9', '16:9 paysage'], ['9:16', '9:16 vertical'], ['1:1', '1:1 carré'], ['4:5', '4:5 portrait']].map(([v, l]) => h('option', { value: v, selected: a.aspect === v }, l)));
    const look = h('select', { onchange: (e) => a.look = e.target.value }, h('option', { value: 'auto' }, 'Look automatique'), h('option', { value: 'none', selected: a.look === 'none' }, 'Aucun'), ...Object.entries(store.catalog.looks).map(([k, v]) => h('option', { value: k, selected: a.look === k }, v.name)));
    const subs = h('input', { type: 'checkbox', checked: a.subtitles, onchange: (e) => a.subtitles = e.target.checked });
    hero.append(this.f('Style', style), this.f('Durée visée', ...this.num(a, 'target_duration', 5, 600, 1)), this.f('Musique', music), this.f('Titre', title), this.f('Format', aspect), this.f('Look', look), this.f('Sous-titres', subs),
      h('button', { class: 'btn block grad', style: { marginTop: '10px', position: 'relative', zIndex: 1 }, html: `${icon('ai')} Lancer le montage IA`, onclick: async () => {
        if (!Object.values(p.media).some(m => m.kind !== 'audio')) return toast('Importez d\'abord des vidéos ou des images.', 'warning');
        const params = { ...a, music_media_id: a.music_media_id || undefined, title: a.title || undefined, aspect: a.aspect || undefined, wait: false };
        await store.run('auto_edit', params); toast('Montage IA lancé : analyse en cours…');
      } }));
    body.append(hero);

    body.append(h('div', { class: 'section-title' }, 'Outils IA sur la sélection'));
    const sel = () => [...store.selection];
    const need = (fn) => () => { const ids = sel(); if (!ids.length) return toast('Sélectionnez un clip.', 'warning'); fn(ids); };
    const tools = h('div', { class: 'fx-list' });
    const tool = (ic, label, fn) => tools.append(h('div', { class: 'fx-item', onclick: fn }, h('div', { class: 'fx-ico', html: icon(ic) }), label));
    tool('sub', 'Sous-titres auto', () => this.actions.autoSubs());
    tool('ripple', 'Supprimer silences', need(async (ids) => { for (const id of ids) { const r = await store.run('remove_silences', { clip_id: id }); toast(`${r.removedSeconds} s de silence supprimées`, 'success'); } }));
    tool('scissors', 'Couper aux plans', need(async (ids) => { for (const id of ids) { const r = await store.run('split_at_scenes', { clip_id: id }); toast(`${r.clips.length} plans`, 'success'); } }));
    tool('music', 'Caler sur le rythme', () => { const m = audio[0]; if (!m) return toast('Importez une musique.', 'warning'); store.run('cut_to_beats', { music_media_id: a.music_media_id || m.id }).then(r => toast(`Coupes calées à ${r.bpm} BPM`, 'success')); });
    tool('sparkle', 'Meilleurs moments', () => { const m = store.media(store.selectedMedia) || Object.values(p.media).find(x => x.kind === 'video'); if (m) this.actions.bestMoments(m); else toast('Aucune vidéo.', 'warning'); });
    tool('fit', 'Recadrage 9:16', () => store.run('smart_reframe', { aspect: '9:16' }).then(() => toast('Recadrage intelligent lancé (suivi des visages)…')));
    tool('mic', 'Voix claire', need((ids) => store.run('enhance_voice', { clip_ids: ids }).then(() => toast('Voix claire appliquée', 'success'))));
    tool('refresh', 'Analyser les médias', () => store.run('analyze_media', {}).then(r => toast(`${r.jobIds.length} analyses lancées`)));
    body.append(tools);

    body.append(h('div', { class: 'section-title' }, 'Connexion de Claude (MCP)'));
    const mcpPath = (store.settings.rootDir || '').replace(/\\/g, '/') + '/mcp_server.py';
    const cc = `claude mcp add montageai -- python "${mcpPath}"`;
    const desk = JSON.stringify({ mcpServers: { montageai: { command: 'python', args: [mcpPath] } } }, null, 2);
    body.append(h('p', { class: 'ctx-hint', style: { marginTop: 0 } }, 'Claude peut piloter ce logiciel en direct : import, analyse, montage, effets, 3D, sous-titres, export. Chaque action apparaît ici et reste annulable.'));
    body.append(h('div', { class: 'muted', style: { fontSize: '11.5px', margin: '6px 0 4px' } }, 'Claude Code (terminal)'));
    body.append(h('div', { class: 'code' }, cc, h('button', { class: 'icon-btn copy', html: icon('copy'), onclick: () => copyText(cc) })));
    body.append(h('div', { class: 'muted', style: { fontSize: '11.5px', margin: '10px 0 4px' } }, 'Claude Desktop (claude_desktop_config.json)'));
    body.append(h('div', { class: 'code' }, desk, h('button', { class: 'icon-btn copy', html: icon('copy'), onclick: () => copyText(desk) })));
    body.append(h('div', { class: 'muted', style: { fontSize: '11.5px', margin: '10px 0 4px' } }, 'Exemples de demandes'));
    const ex = ['« Importe le dossier D:/Vacances et fais-moi un montage dynamique de 45 s avec la musique, en 9:16 »',
      '« Analyse mes rushes et garde seulement les 8 meilleurs plans, avec des fondus »',
      '« Ajoute des sous-titres style TikTok et un titre 3D “ÉTÉ 2026” au début »',
      '« Génère une scène 3D avec un cube violet qui tourne sur fond transparent et place-la à 10 s »',
      '« Exporte en 4K H.265 dans Vidéos »'];
    body.append(h('div', { class: 'log' }, ...ex.map(e => h('div', { class: 'le' }, e))));
    body.append(h('div', { class: 'section-title' }, 'Journal d\'activité IA'));
    this.logEl = h('div', { class: 'log' });
    for (const a2 of this.activity.slice(-60)) this.appendLog(a2, false);
    if (!this.activity.length) this.logEl.append(h('div', { class: 'ctx-hint' }, 'Aucune activité pour l\'instant.'));
    body.append(this.logEl);
    wrap.append(body);
  }
  appendLog(a, scroll = true) {
    if (!this.logEl || !this.logEl.isConnected) return;
    const d = new Date(a.t * 1000);
    const el = h('div', { class: `le ${a.source} ${a.level}` }, h('time', {}, d.toLocaleTimeString()), h('b', {}, a.source.toUpperCase() + ' '), a.message);
    this.logEl.querySelector('.ctx-hint')?.remove();
    this.logEl.append(el);
    if (scroll) this.logEl.scrollTop = this.logEl.scrollHeight;
  }
}

// ---------------------------------------------------------------------- scènes 3D
const SHAPES = [['cube', 'Cube'], ['sphere', 'Sphère'], ['icosphere', 'Icosaèdre'], ['torus', 'Tore'], ['torusknot', 'Nœud'], ['ring', 'Anneau'], ['cylinder', 'Cylindre'], ['cone', 'Cône'], ['pyramid', 'Pyramide'], ['plane', 'Plan'], ['model', 'Modèle importé']];
const rand = (a, b) => +(a + Math.random() * (b - a)).toFixed(2);
const randColor = () => ['#7c5cff', '#00d4ff', '#ff4d8d', '#ffd23f', '#3bceac', '#ff7a45'][Math.floor(Math.random() * 6)];
function animOf(o) { if (o.appear) return 'appear'; if (o.bounce) return 'bounce'; if (o.float) return 'float'; if (o.spin && o.spin.some(v => v)) return 'spin'; return 'still'; }
function applyAnim(o, a) {
  delete o.appear; delete o.bounce; delete o.float; o.spin = [0, 0, 0];
  if (a === 'spin') o.spin = [20, 70, 0];
  if (a === 'float') { o.float = 0.25; o.spin = [0, 25, 0]; }
  if (a === 'bounce') o.bounce = 0.8;
  if (a === 'appear') { o.appear = 0.7; o.spin = [0, 45, 0]; }
}
function defaultScene() { return structuredClone(SCENE_PRESETS.logo.scene); }
const SCENE_PRESETS = {
  logo: { name: 'Cube logo', scene: { duration: 5, background: null, glow: false, camera: { distance: 5, height: 1.4, fov: 45, orbit: 0 }, objects: [{ shape: 'cube', color: '#7c5cff', position: [0, 0, 0], scale: 1.6, spin: [25, 60, 0], appear: 0.8, metallic: 0.5 }] } },
  planets: { name: 'Planètes', scene: { duration: 6, background: { gradient: ['#05061a', '#1b0b3a'] }, glow: true, camera: { distance: 7, height: 2, fov: 45, orbit: 15 }, objects: [
    { shape: 'sphere', color: '#ffb347', position: [0, 0, 0], scale: 2.2, spin: [0, 20, 0], metallic: 0.2 },
    { shape: 'ring', color: '#ffd8a8', position: [0, 0, 0], scale: 3.4, rotation: [18, 0, 0], spin: [0, 10, 0] },
    { shape: 'sphere', color: '#4fc3ff', position: [3, 0.4, 0.5], scale: 0.7, spin: [0, 60, 0], float: 0.3 },
    { shape: 'sphere', color: '#ff6b9d', position: [-3, -0.4, -0.5], scale: 0.5, spin: [0, 60, 0], float: 0.25 }] } },
  knot: { name: 'Nœud métal', scene: { duration: 5, background: null, glow: false, camera: { distance: 4.5, height: 0.8, fov: 45, orbit: 30 }, objects: [{ shape: 'torusknot', color: '#c0c6ff', position: [0, 0, 0], scale: 2.2, spin: [20, 40, 0], metallic: 0.9 }] } },
  floating: { name: 'Formes flottantes', scene: { duration: 6, background: null, glow: false, camera: { distance: 7, height: 1, fov: 45, orbit: 8 }, objects: [
    { shape: 'icosphere', color: '#7c5cff', position: [-2.2, 0.6, 0], scale: 0.8, spin: [30, 40, 0], float: 0.3 },
    { shape: 'torus', color: '#00d4ff', position: [0, -0.3, 0.6], scale: 1.1, spin: [60, 20, 0], float: 0.25 },
    { shape: 'pyramid', color: '#ff4d8d', position: [2.2, 0.5, -0.4], scale: 1.0, spin: [0, 70, 0], float: 0.35 },
    { shape: 'cone', color: '#ffd23f', position: [1, 1.6, -1.5], scale: 0.6, spin: [40, 0, 40], float: 0.2 }] } },
  grid: { name: 'Fil de fer', scene: { duration: 5, background: '#05050a', glow: true, camera: { distance: 5, height: 1.5, fov: 50, orbit: 25 }, objects: [
    { shape: 'icosphere', color: '#00f0ff', position: [0, 0, 0], scale: 2, spin: [10, 30, 0], wireframe: true },
    { shape: 'plane', color: '#ff00c8', position: [0, -1.4, 0], scale: 4, wireframe: true }] } },
};
