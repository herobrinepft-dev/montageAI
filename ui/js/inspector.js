// Inspecteur : propriétés du clip sélectionné ou du projet
import { store } from './store.js';
import { $, h, icon, clamp, debounce, rangeFill, fmtDur, kfValue, showMenu } from './util.js';

const RES_PRESETS = [
  ['1920x1080', 'Full HD 16:9'], ['3840x2160', '4K UHD 16:9'], ['2560x1440', 'QHD 16:9'], ['1280x720', 'HD 16:9'],
  ['1080x1920', 'Vertical 9:16 (TikTok, Reels)'], ['1080x1080', 'Carré 1:1'], ['1080x1350', 'Portrait 4:5'], ['2560x1080', 'Cinéma 21:9'],
];
const COLORS = { video: 'var(--c-video)', image: 'var(--c-image)', audio: 'var(--c-audio)', text: 'var(--c-text)', color: 'var(--c-color)' };

export class Inspector {
  constructor(root) {
    this.root = root;
    this.tab = 'props';
    this.collapsed = new Set(JSON.parse(localStorage.inspCollapsed || '[]'));
    this.pending = {};
    this.flush = debounce(() => this._flush(), 140);
    store.on('selection', () => this.render(true));
    store.on('project', () => this.render(false));
    store.on('time', ({ src }) => { if (src !== 'play') this.refreshKfValues(); });
  }

  render(force) {
    const active = document.activeElement;
    if (!force && active && this.root.contains(active) && active.tagName !== 'BUTTON') return; // ne pas perturber la saisie
    const scroll = this.root.querySelector('.insp-body')?.scrollTop || 0;
    this.root.innerHTML = '';
    const ids = [...store.selection];
    if (!store.project) return;
    if (ids.length === 0) this.renderProject();
    else if (ids.length > 1) this.renderMulti(ids);
    else this.renderClip(store.clip(ids[0]));
    const body = this.root.querySelector('.insp-body');
    if (body && !force) body.scrollTop = scroll;
  }

  // ------------------------------------------------------------------ helpers de contrôles
  group(id, title, ...children) {
    const g = h('div', { class: `insp-group ${this.collapsed.has(id) ? 'collapsed' : ''}` },
      h('div', { class: 'gh', onclick: () => { g.classList.toggle('collapsed'); this.collapsed[g.classList.contains('collapsed') ? 'add' : 'delete'](id); localStorage.inspCollapsed = JSON.stringify([...this.collapsed]); } },
        h('span', {}, title), h('span', { class: 'chev', html: icon('chev') })),
      h('div', { class: 'gb' }, ...children));
    return g;
  }
  field(label, ...ctl) { return h('div', { class: 'field' }, h('label', { title: label }, label), h('div', { class: 'ctl' }, ...ctl)); }

  slider({ value, min, max, step = 0.01, onInput, onChange }) {
    const r = rangeFill(h('input', { type: 'range', min, max, step, value }));
    const n = h('input', { type: 'number', min, max, step, value: round(value, step) });
    r.addEventListener('input', () => { n.value = round(+r.value, step); onInput && onInput(+r.value); });
    r.addEventListener('change', () => onChange && onChange(+r.value));
    n.addEventListener('change', () => { const v = clamp(+n.value, -1e9, 1e9); r.value = v; r.dispatchEvent(new Event('input')); onChange && onChange(v); });
    n.addEventListener('keydown', (e) => e.stopPropagation());
    return [r, n];
  }

  // Champ numérique animable (keyframes)
  animField(c, label, prop, getStatic, setStatic, opts) {
    const kfs = c.keyframes?.[prop];
    const local = clamp(store.time - c.start, 0, c.duration);
    const value = kfs?.length ? kfValue(kfs, local, getStatic()) : getStatic();
    const commit = (v) => {
      if (c.keyframes?.[prop]?.length) store.run('set_keyframe', { clip_id: c.id, prop, time: clamp(store.time - c.start, 0, c.duration), value: v });
      else setStatic(v);
    };
    const [r, n] = this.slider({ ...opts, value, onInput: (v) => { if (!c.keyframes?.[prop]?.length) this.live(c, setStatic, v); }, onChange: commit });
    r.dataset.kfProp = prop; r.dataset.clip = c.id;
    const has = !!kfs?.length;
    const atKf = has && kfs.some(k => Math.abs(k.t - local) < 0.5 / store.fps);
    const kb = h('button', { class: `kf-btn ${has ? 'has' : ''}`, title: has ? (atKf ? 'Supprimer la keyframe ici' : 'Ajouter une keyframe ici') : 'Animer (ajouter une keyframe)', html: icon('diamond') });
    kb.onclick = () => {
      const t = clamp(store.time - c.start, 0, c.duration);
      if (atKf) store.run('remove_keyframe', { clip_id: c.id, prop, time: kfs.find(k => Math.abs(k.t - t) < 0.5 / store.fps).t });
      else store.run('set_keyframe', { clip_id: c.id, prop, time: t, value: +r.value });
    };
    kb.oncontextmenu = (e) => { e.preventDefault(); showMenu(e.clientX, e.clientY, [{ label: 'Supprimer toutes les keyframes', danger: true, action: () => store.run('remove_keyframe', { clip_id: c.id, prop }) }]); };
    return this.field(label, r, n, kb);
  }

  refreshKfValues() {
    for (const r of this.root.querySelectorAll('input[type=range][data-kf-prop]')) {
      const c = store.clip(r.dataset.clip); if (!c) continue;
      const kfs = c.keyframes?.[r.dataset.kfProp];
      if (!kfs?.length) continue;
      const v = kfValue(kfs, clamp(store.time - c.start, 0, c.duration), +r.value);
      r.value = v; r.dispatchEvent(new Event('input'));
    }
  }

  // Mise à jour immédiate de l'aperçu, puis envoi groupé au moteur
  live(c, setter, v) { setter(v, true); }
  queue(clipId, props) {
    const cur = this.pending[clipId] || {};
    this.pending[clipId] = deepMerge(cur, props);
    const c = store.clip(clipId);
    if (c) { deepMerge(c, props); store.emit('time', { t: store.time, src: 'inspector' }); }
    this.flush();
  }
  _flush() {
    const p = this.pending; this.pending = {};
    for (const [id, props] of Object.entries(p)) store.run('update_clip', { clip_id: id, props }).catch(() => {});
  }

  // ------------------------------------------------------------------ projet
  renderProject() {
    const p = store.project, s = p.settings;
    const head = h('div', { class: 'insp-head' }, h('div', { class: 'type-dot', style: { background: 'linear-gradient(135deg,var(--accent),var(--accent2))' } }), h('h3', {}, 'Projet'));
    const name = h('input', { type: 'text', value: p.name, onchange: (e) => store.run('set_project_settings', { name: e.target.value }) });
    const cur = `${s.width}x${s.height}`;
    const res = h('select', { onchange: (e) => { if (e.target.value === 'custom') return; const [w, hh] = e.target.value.split('x').map(Number); store.run('set_project_settings', { width: w, height: hh }); } },
      ...RES_PRESETS.map(([v, l]) => h('option', { value: v, selected: v === cur }, `${l} — ${v.replace('x', '×')}`)),
      h('option', { value: 'custom', selected: !RES_PRESETS.some(r => r[0] === cur) }, `Personnalisée (${s.width}×${s.height})`));
    const wIn = h('input', { type: 'number', value: s.width, step: 2, style: { width: '70px' }, onchange: (e) => store.run('set_project_settings', { width: +e.target.value }) });
    const hIn = h('input', { type: 'number', value: s.height, step: 2, style: { width: '70px' }, onchange: (e) => store.run('set_project_settings', { height: +e.target.value }) });
    const fps = h('select', { onchange: (e) => store.run('set_project_settings', { fps: +e.target.value }) },
      ...[23.976, 24, 25, 29.97, 30, 50, 59.94, 60].map(f => h('option', { value: f, selected: Math.abs(f - s.fps) < 0.01 }, `${f} i/s`)));
    const bg = h('input', { type: 'color', value: s.background || '#000000', onchange: (e) => store.run('set_project_settings', { background: e.target.value }) });
    const clips = Object.values(p.clips);
    const stats = h('div', { class: 'card', style: { marginTop: '8px' } },
      statRow('Durée', fmtDur(store.duration)), statRow('Clips', clips.length), statRow('Médias', Object.keys(p.media).length),
      statRow('Pistes', p.tracks.length), statRow('Fichier', p.path ? p.path.split(/[\\/]/).pop() : 'non enregistré'));
    this.root.append(head, h('div', { class: 'insp-body' },
      this.group('p-gen', 'Général', this.field('Nom', name)),
      this.group('p-fmt', 'Format', this.field('Résolution', res), this.field('Taille', wIn, h('span', { class: 'dim' }, '×'), hIn), this.field('Images/s', fps), this.field('Fond', bg)),
      this.group('p-stats', 'Statistiques', stats),
      h('p', { class: 'ctx-hint' }, 'Sélectionnez un clip dans la timeline pour modifier ses propriétés. Astuce : Claude peut aussi tout régler via MCP.')));
  }

  renderMulti(ids) {
    const clips = ids.map(id => store.clip(id)).filter(Boolean);
    const head = h('div', { class: 'insp-head' }, h('div', { class: 'type-dot', style: { background: 'var(--accent)' } }), h('h3', {}, `${clips.length} clips sélectionnés`));
    const looks = h('select', { onchange: (e) => { if (e.target.value) store.run('apply_look', { clip_ids: ids, look: e.target.value }); e.target.value = ''; } },
      h('option', { value: '' }, 'Appliquer un look…'), ...Object.entries(store.catalog.looks).map(([k, v]) => h('option', { value: k }, v.name)));
    const trans = h('select', { onchange: (e) => { if (e.target.value) ids.forEach(id => store.run('set_transition', { clip_id: id, type: e.target.value, duration: 0.6 })); e.target.value = ''; } },
      h('option', { value: '' }, 'Transition d\'entrée…'), ...Object.entries(store.catalog.transitions).map(([k, v]) => h('option', { value: k }, v)));
    const [vr, vn] = this.slider({ value: 1, min: 0, max: 2, onChange: (v) => store.run('update_clips', { clip_ids: ids, props: { volume: v } }) });
    const [sr, sn] = this.slider({ value: 1, min: 0.25, max: 4, step: 0.05, onChange: (v) => ids.forEach(id => store.run('update_clip', { clip_id: id, props: { speed: v } })) });
    this.root.append(head, h('div', { class: 'insp-body' },
      this.group('m-batch', 'Actions groupées', this.field('Look', looks), this.field('Transition', trans), this.field('Volume', vr, vn), this.field('Vitesse', sr, sn),
        h('div', { class: 'row gap', style: { marginTop: '10px' } },
          h('button', { class: 'btn small', onclick: () => store.run('update_clips', { clip_ids: ids, props: { fadeIn: 0.5, fadeOut: 0.5 } }) }, 'Fondus 0,5 s'),
          h('button', { class: 'btn small danger', onclick: () => store.run('delete_clips', { clip_ids: ids, ripple: store.ripple }) }, 'Supprimer')))));
  }

  // ------------------------------------------------------------------ clip
  renderClip(c) {
    if (!c) return this.renderProject();
    const m = store.media(c.mediaId);
    const title = c.type === 'text' ? (c.text?.content || 'Texte').split('\n')[0] : (c.name || m?.name || c.type);
    const head = h('div', { class: 'insp-head' }, h('div', { class: 'type-dot', style: { background: COLORS[c.type] } }), h('h3', { title }, title),
      h('button', { class: 'icon-btn', title: 'Supprimer', html: icon('trash'), onclick: () => store.run('delete_clips', { clip_ids: [c.id], ripple: store.ripple }) }));
    const tabs = h('div', { class: 'insp-tabs' });
    const visual = c.type !== 'audio';
    const list = [['props', 'Propriétés']];
    if (visual) list.push(['fx', `Effets${c.effects?.length ? ` (${c.effects.length})` : ''}`]);
    if (c.type === 'video' || c.type === 'audio') list.push(['audio', 'Audio']);
    if (!list.find(l => l[0] === this.tab)) this.tab = 'props';
    for (const [k, l] of list) tabs.append(h('button', { class: this.tab === k ? 'active' : '', onclick: () => { this.tab = k; this.render(true); } }, l));
    const body = h('div', { class: 'insp-body' });
    if (this.tab === 'props') this.clipProps(c, m, body);
    if (this.tab === 'fx') this.clipFx(c, body);
    if (this.tab === 'audio') this.clipAudio(c, m, body);
    this.root.append(head, tabs, body);
  }

  clipProps(c, m, body) {
    const upd = (props) => this.queue(c.id, props);
    const timing = [
      this.field('Début', ...this.slider({ value: c.start, min: 0, max: Math.max(60, store.duration + 30), step: 1 / store.fps, onChange: (v) => store.run('move_clip', { clip_id: c.id, start: v }) })),
      this.field('Durée', ...this.slider({ value: c.duration, min: 1 / store.fps, max: Math.max(c.duration * 2, 30), step: 1 / store.fps, onChange: (v) => store.run('trim_clip', { clip_id: c.id, end: c.start + v }) })),
    ];
    if (c.type === 'video' || c.type === 'audio')
      timing.push(this.field('Vitesse', ...this.slider({ value: c.speed || 1, min: 0.1, max: 8, step: 0.05, onChange: (v) => store.run('update_clip', { clip_id: c.id, props: { speed: v } }) })));
    if (m) timing.push(h('div', { class: 'ctx-hint' }, `Source : ${m.name} · entrée ${c.in.toFixed(2)} s · ${m.width ? `${m.width}×${m.height}` : ''} ${m.fps ? `· ${m.fps} i/s` : ''}`));
    body.append(this.group('c-time', 'Temps', ...timing));

    if (c.type === 'text') body.append(this.textGroup(c));
    if (c.type === 'color') body.append(this.group('c-color', 'Couleur', this.field('Couleur', h('input', { type: 'color', value: c.color || '#000000', oninput: (e) => upd({ color: e.target.value }) }))));

    if (c.type !== 'audio') {
      const tf = c.transform || {};
      const setTf = (k) => (v) => upd({ transform: { [k]: v } });
      const g = [
        this.animField(c, 'Position X', 'x', () => tf.x || 0, setTf('x'), { min: -store.project.settings.width, max: store.project.settings.width, step: 1 }),
        this.animField(c, 'Position Y', 'y', () => tf.y || 0, setTf('y'), { min: -store.project.settings.height, max: store.project.settings.height, step: 1 }),
      ];
      if (c.type !== 'text') {
        g.push(this.animField(c, 'Échelle', 'scale', () => tf.scale ?? 1, setTf('scale'), { min: 0.05, max: 4, step: 0.01 }));
        g.push(this.animField(c, 'Rotation', 'rotation', () => tf.rotation || 0, setTf('rotation'), { min: -180, max: 180, step: 0.5 }));
      }
      g.push(this.animField(c, 'Opacité', 'opacity', () => c.opacity ?? 1, (v) => upd({ opacity: v }), { min: 0, max: 1, step: 0.01 }));
      if (c.type === 'video' || c.type === 'image') {
        g.push(this.field('Ajustement', h('select', { onchange: (e) => upd({ fit: e.target.value }) },
          ...[['fit', 'Ajuster (bandes)'], ['fill', 'Remplir (recadrer)'], ['stretch', 'Étirer'], ['none', 'Taille réelle']].map(([v, l]) => h('option', { value: v, selected: c.fit === v }, l)))));
        const cr = c.crop || {};
        for (const [k, l] of [['left', 'Rognage G'], ['right', 'Rognage D'], ['top', 'Rognage H'], ['bottom', 'Rognage B']])
          g.push(this.field(l, ...this.slider({ value: cr[k] || 0, min: 0, max: 0.45, step: 0.005, onInput: (v) => upd({ crop: { [k]: v } }) })));
        g.push(h('div', { class: 'row gap', style: { marginTop: '6px' } },
          h('button', { class: 'btn small', onclick: () => store.run('ken_burns', { clip_id: c.id }) }, 'Ken Burns'),
          h('button', { class: 'btn small', onclick: () => upd({ transform: { x: 0, y: 0, scale: 1, rotation: 0 }, crop: { left: 0, right: 0, top: 0, bottom: 0 } }) }, 'Réinitialiser')));
      }
      body.append(this.group('c-tf', 'Transformation', ...g));

      const tr = c.transitionIn || {};
      body.append(this.group('c-tr', 'Transitions & fondus',
        this.field('Entrée', h('select', { onchange: (e) => store.run('set_transition', { clip_id: c.id, type: e.target.value || null, duration: tr.duration || 0.6 }) },
          h('option', { value: '' }, 'Aucune'), ...Object.entries(store.catalog.transitions).map(([k, v]) => h('option', { value: k, selected: tr.type === k }, v)))),
        tr.type ? this.field('Durée trans.', ...this.slider({ value: tr.duration, min: 0.1, max: 3, step: 0.05, onChange: (v) => store.run('update_clip', { clip_id: c.id, props: { transitionIn: { type: tr.type, duration: v } } }) })) : null,
        this.field('Fondu entrée', ...this.slider({ value: c.fadeIn || 0, min: 0, max: Math.min(5, c.duration), step: 0.05, onInput: (v) => upd({ fadeIn: v }) })),
        this.field('Fondu sortie', ...this.slider({ value: c.fadeOut || 0, min: 0, max: Math.min(5, c.duration), step: 0.05, onInput: (v) => upd({ fadeOut: v }) }))));
    } else {
      this.clipAudio(c, m, body);
    }
  }

  textGroup(c) {
    const t = c.text || {};
    const upd = (props) => this.queue(c.id, { text: props });
    const ta = h('textarea', { rows: 3, style: { width: '100%' } }, t.content || '');
    ta.addEventListener('input', () => upd({ content: ta.value }));
    ta.addEventListener('keydown', (e) => e.stopPropagation());
    const font = h('select', { onchange: (e) => upd({ font: e.target.value }) }, ...store.catalog.fonts.map(f => h('option', { value: f, selected: f === t.font, style: { fontFamily: f } }, f)));
    const toggle = (key, label) => {
      const tg = h('div', { class: `toggle ${t[key] ? 'on' : ''}` });
      return h('label', { class: 'check', onclick: () => { tg.classList.toggle('on'); upd({ [key]: tg.classList.contains('on') }); } }, tg, label);
    };
    const align = h('select', { onchange: (e) => upd({ align: e.target.value }) }, ...[['left', 'Gauche'], ['center', 'Centre'], ['right', 'Droite']].map(([v, l]) => h('option', { value: v, selected: t.align === v }, l)));
    const anim = h('select', { onchange: (e) => upd({ anim: e.target.value }) }, ...Object.entries(store.catalog.textAnimations).map(([k, v]) => h('option', { value: k, selected: t.anim === k }, v)));
    return this.group('c-text', 'Texte',
      ta,
      this.field('Police', font),
      this.field('Taille', ...this.slider({ value: t.size ?? 72, min: 8, max: 400, step: 1, onInput: (v) => upd({ size: v }) })),
      this.field('Couleur', h('input', { type: 'color', value: t.color || '#ffffff', oninput: (e) => upd({ color: e.target.value }) }), toggle('bold', 'Gras'), toggle('italic', 'Ital.')),
      this.field('Contour', ...this.slider({ value: t.stroke || 0, min: 0, max: 20, step: 0.5, onInput: (v) => upd({ stroke: v }) }), h('input', { type: 'color', value: t.strokeColor || '#000000', oninput: (e) => upd({ strokeColor: e.target.value }) })),
      this.field('Fond', h('input', { type: 'color', value: t.bg || '#000000', oninput: (e) => upd({ bg: e.target.value }) }),
        ...this.slider({ value: t.bg ? (t.bgOpacity ?? 0.6) : 0, min: 0, max: 1, onInput: (v) => upd(v > 0 ? { bg: t.bg || '#000000', bgOpacity: v } : { bg: '' }) })),
      this.field('Effets', toggle('shadow', 'Ombre'), toggle('glow', 'Lueur')),
      this.field('Alignement', align),
      this.field('Ancrage X', ...this.slider({ value: t.x ?? 0.5, min: 0, max: 1, step: 0.005, onInput: (v) => upd({ x: v }) })),
      this.field('Ancrage Y', ...this.slider({ value: t.y ?? 0.5, min: 0, max: 1, step: 0.005, onInput: (v) => upd({ y: v }) })),
      this.field('Animation', anim),
      this.field('Durée anim.', ...this.slider({ value: t.animDuration ?? 0.5, min: 0.05, max: 3, step: 0.05, onInput: (v) => upd({ animDuration: v }) })));
  }

  clipFx(c, body) {
    const add = h('select', { onchange: (e) => { if (e.target.value) store.run('add_effect', { clip_ids: [c.id], effect: e.target.value }); } },
      h('option', { value: '' }, '+ Ajouter un effet…'),
      ...groupBy(store.catalog.effects, 'category').map(([cat, list]) => h('optgroup', { label: cat }, ...list.map(e => h('option', { value: e.id }, e.name)))));
    const looks = h('select', { onchange: (e) => { if (e.target.value) store.run('apply_look', { clip_ids: [c.id], look: e.target.value }); } },
      h('option', { value: '' }, 'Look d\'étalonnage…'), ...Object.entries(store.catalog.looks).map(([k, v]) => h('option', { value: k }, v.name)));
    body.append(h('div', { class: 'row gap', style: { margin: '10px 0' } }, add, looks));
    if (!c.effects?.length) body.append(h('div', { class: 'empty-panel', html: `${icon('fx')}<div>Aucun effet</div><div class="ctx-hint">Glissez un effet depuis le panneau Effets, ou ajoutez-en un ci-dessus.</div>` }));
    for (const e of c.effects || []) {
      const def = store.catalog.effects.find(x => x.id === e.type) || { name: e.type, params: [] };
      const tg = h('div', { class: `toggle ${e.enabled !== false ? 'on' : ''}`, title: 'Activer / désactiver', onclick: () => store.run('update_effect', { clip_id: c.id, effect_id: e.id, enabled: e.enabled === false }) });
      const card = h('div', { class: `fx-card ${e.enabled === false ? 'off' : ''}` },
        h('div', { class: 'fh' }, tg, h('span', { class: 'grow' }, def.name),
          h('button', { class: 'icon-btn', title: 'Retirer', html: icon('close'), onclick: () => store.run('remove_effect', { clip_id: c.id, effect_id: e.id }) })));
      for (const p of def.params) {
        const v = e.params?.[p.name] ?? p.default;
        if (p.type === 'color') card.append(this.field(p.label, h('input', { type: 'color', value: v, oninput: (ev) => this.fxParam(c, e, p.name, ev.target.value) })));
        else card.append(this.field(p.label, ...this.slider({ value: v, min: p.min, max: p.max, step: p.step, onInput: (val) => this.fxParam(c, e, p.name, val) })));
      }
      body.append(card);
    }
  }
  fxParam(c, e, name, value) {
    e.params = { ...(e.params || {}), [name]: value };
    store.emit('time', { t: store.time, src: 'inspector' });
    this.fxFlush ||= debounce((cid, eid, params) => store.run('update_effect', { clip_id: cid, effect_id: eid, params }), 160);
    this.fxFlush(c.id, e.id, e.params);
  }

  clipAudio(c, m, body) {
    const upd = (props) => this.queue(c.id, props);
    const tg = h('div', { class: `toggle ${c.muted ? 'on' : ''}` });
    body.append(this.group('c-audio', 'Audio',
      m && !m.hasAudio ? h('div', { class: 'ctx-hint' }, 'Ce média ne contient pas de piste audio.') : null,
      this.animField(c, 'Volume', 'volume', () => c.volume ?? 1, (v) => upd({ volume: v }), { min: 0, max: 2, step: 0.01 }),
      this.field('Muet', h('label', { class: 'check', onclick: () => { tg.classList.toggle('on'); upd({ muted: tg.classList.contains('on') }); } }, tg, 'Couper le son du clip')),
      this.field('Fondu entrée', ...this.slider({ value: c.audioFadeIn || 0, min: 0, max: Math.min(10, c.duration), step: 0.05, onInput: (v) => upd({ audioFadeIn: v }) })),
      this.field('Fondu sortie', ...this.slider({ value: c.audioFadeOut || 0, min: 0, max: Math.min(10, c.duration), step: 0.05, onInput: (v) => upd({ audioFadeOut: v }) })),
      m?.hasAudio ? this.audioFx(c) : null,
      h('div', { class: 'row gap', style: { marginTop: '8px', flexWrap: 'wrap' } },
        c.type === 'video' && m?.hasAudio ? h('button', { class: 'btn small', onclick: () => store.run('detach_audio', { clip_id: c.id }) }, 'Détacher l\'audio') : null,
        m?.hasAudio ? h('button', { class: 'btn small', onclick: () => store.run('remove_silences', { clip_id: c.id }).then(r => store.emit('notify', `${r.segments} segments conservés, ${r.removedSeconds} s de silence supprimées`)) }, 'Supprimer les silences') : null)));
  }
}

Inspector.prototype.audioFx = function (c) {
  const fx = new Set(c.audioFx || []);
  const box = h('div', { class: 'fx-card', style: { marginTop: '10px' } }, h('div', { class: 'fh' }, h('span', { class: 'grow' }, 'Amélioration audio (IA)')));
  for (const [k, label, hint] of [['denoise', 'Réduction de bruit', 'souffle, ventilation, bruit de fond'], ['voice', 'Voix claire', 'filtrage, compression, présence'], ['bass', 'Basses', 'renforce les graves']]) {
    const tg = h('div', { class: `toggle ${fx.has(k) ? 'on' : ''}` });
    box.append(h('label', { class: 'check', style: { margin: '6px 0', display: 'flex' }, onclick: () => {
      tg.classList.toggle('on'); tg.classList.contains('on') ? fx.add(k) : fx.delete(k);
      store.run('update_clip', { clip_id: c.id, props: { audioFx: [...fx] } });
    } }, tg, h('span', {}, label), h('span', { class: 'dim', style: { fontSize: '11px' } }, hint)));
  }
  box.append(h('div', { class: 'ctx-hint' }, "Appliqué à l'export (rendu FFmpeg)."));
  return box;
};

function statRow(k, v) { return h('div', { class: 'row', style: { justifyContent: 'space-between', padding: '3px 0' } }, h('span', { class: 'muted' }, k), h('b', {}, String(v))); }
function round(v, step) { const d = step >= 1 ? 0 : Math.min(4, Math.ceil(-Math.log10(step))); return (+v).toFixed(d); }
function groupBy(list, key) { const m = new Map(); for (const x of list) { if (!m.has(x[key])) m.set(x[key], []); m.get(x[key]).push(x); } return [...m]; }
function deepMerge(a, b) { for (const [k, v] of Object.entries(b)) { if (v && typeof v === 'object' && !Array.isArray(v) && a[k] && typeof a[k] === 'object') deepMerge(a[k], v); else a[k] = v; } return a; }
