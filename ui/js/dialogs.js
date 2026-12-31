// Boîtes de dialogue : export, paramètres, moniteur source, meilleurs moments, raccourcis…
import { store } from './store.js';
import { mediaUrl, fileUrl, win } from './api.js';
import { h, icon, modal, toast, rangeFill, fmtDur, fmtTC, clamp } from './util.js';

export const THEMES = {
  midnight: ['Minuit', '#08080e', '#151522', '#1c1c2c'], graphite: ['Graphite', '#0c0c0d', '#1b1b1e', '#2e2e33'],
  oled: ['OLED', '#000', '#0b0b0d', '#1b1b20'], aurora: ['Aurore', '#06100f', '#102220', '#1e3a37'],
  sunset: ['Crépuscule', '#110a0c', '#22151a', '#3a232d'], light: ['Clair', '#e9e9f0', '#fff', '#e2e2ea'],
};
export const ACCENTS = ['#7c5cff', '#4f7cff', '#00b4d8', '#16c79a', '#f5a524', '#ff5c7a', '#e84393', '#a3e635'];

export function applyTheme(s) {
  document.documentElement.dataset.theme = s.theme || 'midnight';
  document.documentElement.style.setProperty('--accent', s.accent || '#7c5cff');
  document.body.classList.toggle('no-anim', s.animations === false);
}

// ------------------------------------------------------------------ export
export function exportDialog() {
  const presets = store.catalog.exportPresets;
  const p = store.project;
  let sel = localStorage.exportPreset || 'youtube1080';
  const o = {};
  const loadPreset = (k) => { Object.assign(o, structuredClone(presets[k])); delete o.name; o.preset = o.preset || 'medium'; };
  loadPreset(sel);
  const body = h('div');
  const grid = h('div', { class: 'preset-grid' });
  const custom = h('div', { style: { marginTop: '14px' } });
  const descr = { youtube1080: 'H.264 · 1920×1080 · AAC', youtube4k: 'H.264 · 3840×2160', hevc1080: 'H.265 · fichiers 2× plus légers', vertical: 'H.264 · 1080×1920', square: 'H.264 · 1080×1080', prores: 'ProRes 422 HQ · PCM · montage pro', webm: 'VP9 · Opus · web', gif: 'Palette optimisée', mp3: 'Audio seulement', wav: 'Audio PCM sans perte' };
  const renderGrid = () => {
    grid.innerHTML = '';
    for (const [k, v] of Object.entries(presets))
      grid.append(h('div', { class: `preset ${k === sel ? 'sel' : ''}`, onclick: () => { sel = k; loadPreset(k); renderGrid(); renderCustom(); } }, h('b', {}, v.name), h('small', {}, descr[k] || '')));
  };
  const f = (label, ...ctl) => h('div', { class: 'field' }, h('label', {}, label), h('div', { class: 'ctl' }, ...ctl));
  const sel_ = (key, opts, cb) => h('select', { onchange: (e) => { o[key] = isNaN(+e.target.value) || e.target.value === '' ? e.target.value : +e.target.value; cb && cb(); } }, ...opts.map(([v, l]) => h('option', { value: v, selected: String(o[key]) === String(v) }, l)));
  const renderCustom = () => {
    custom.innerHTML = '';
    const audioOnly = ['mp3', 'wav'].includes(o.container);
    custom.append(h('div', { class: 'section-title' }, 'Réglages personnalisés'));
    custom.append(f('Conteneur', sel_('container', [['mp4', 'MP4'], ['mov', 'MOV'], ['mkv', 'MKV'], ['webm', 'WebM'], ['gif', 'GIF'], ['mp3', 'MP3'], ['wav', 'WAV']], renderCustom)));
    if (!audioOnly) {
      custom.append(f('Codec vidéo', sel_('vcodec', [['h264', 'H.264 (x264)'], ['h265', 'H.265 / HEVC (x265)'], ['h264_nvenc', 'H.264 NVIDIA (matériel)'], ['prores', 'Apple ProRes 422 HQ'], ['vp9', 'VP9'], ['gif', 'GIF']])));
      custom.append(f('Résolution', sel_('width', [[0, `Projet (${p.settings.width}×${p.settings.height})`], [3840, '3840 (4K)'], [2560, '2560 (QHD)'], [1920, '1920 (Full HD)'], [1280, '1280 (HD)'], [1080, '1080'], [854, '854 (480p)'], [640, '640']], () => { o.height = 0; })));
      custom.append(f('Images/s', sel_('fps', [[0, `Projet (${p.settings.fps})`], [24, '24'], [25, '25'], [30, '30'], [50, '50'], [60, '60'], [15, '15']])));
      custom.append(f('Qualité', sel_('quality', [['max', 'Maximale (quasi sans perte)'], ['high', 'Haute'], ['medium', 'Moyenne'], ['low', 'Basse (léger)']])));
      custom.append(f('Vitesse d\'encodage', sel_('preset', [['ultrafast', 'Ultra-rapide'], ['veryfast', 'Très rapide'], ['fast', 'Rapide'], ['medium', 'Équilibrée'], ['slow', 'Lente (meilleure compression)'], ['veryslow', 'Très lente']])));
    }
    custom.append(f('Débit audio', sel_('abitrate', [[128, '128 kb/s'], [192, '192 kb/s'], [256, '256 kb/s'], [320, '320 kb/s']])));
    const ntg = h('div', { class: `toggle ${o.normalize ? 'on' : ''}` });
    custom.append(f('Volume', h('label', { class: 'check', onclick: () => { ntg.classList.toggle('on'); o.normalize = ntg.classList.contains('on'); } }, ntg, h('span', { class: 'dim' }, 'Normaliser à -14 LUFS (YouTube, Spotify, réseaux)'))));
    const hasIO = p.inPoint != null;
    custom.append(f('Plage', sel_('range', [['all', `Tout le projet (${fmtDur(store.duration)})`], ...(hasIO ? [['inout', 'Zone entrée/sortie']] : [])])));
  };
  o.range = 'all';
  o.normalize = true;
  renderGrid(); renderCustom();
  body.append(grid, custom);
  modal({ title: `${icon('download')} Exporter la vidéo`, body, wide: true, buttons: [
    { label: 'Annuler' },
    { label: 'Exporter…', primary: true, action: async () => {
      if (store.duration <= 0) { toast('La timeline est vide.', 'warning'); return false; }
      localStorage.exportPreset = sel;
      const ext = { mp4: '.mp4', mov: '.mov', mkv: '.mkv', webm: '.webm', gif: '.gif', mp3: '.mp3', wav: '.wav' }[o.container] || '.mp4';
      const path = await win.dialog('save_export', { name: p.name || 'export', ext });
      if (!path) return false;
      const { range, ...options } = o;
      const r = await store.run('export', { path, preset: null, options, range });
      toast(`Export lancé → ${r.path}`, 'info', 5000);
    } },
  ] });
}

// ------------------------------------------------------------------ paramètres
export function settingsDialog() {
  const s = { ...store.settings };
  const body = h('div');
  const save = async (patch) => { Object.assign(s, patch); store.settings = await store.run('update_settings', { values: patch }); store.settings.rootDir = s.rootDir; applyTheme(store.settings); };
  const tg = h('div', { class: 'theme-grid' });
  const drawThemes = () => {
    tg.innerHTML = '';
    for (const [k, [name, a, b, c]] of Object.entries(THEMES))
      tg.append(h('div', { class: `theme-card ${s.theme === k ? 'sel' : ''}`, onclick: () => { save({ theme: k }); s.theme = k; drawThemes(); } },
        h('div', { class: 'tp', style: { background: a } }, h('i', { style: { background: b } }), h('i', { style: { background: c } })), h('div', { style: { marginTop: '6px', fontWeight: 600 } }, name)));
  };
  drawThemes();
  const ac = h('div', { class: 'accent-row' });
  const drawAccents = () => {
    ac.innerHTML = '';
    for (const c of ACCENTS) ac.append(h('div', { class: `accent-dot ${s.accent === c ? 'sel' : ''}`, style: { background: c }, onclick: () => { save({ accent: c }); s.accent = c; drawAccents(); } }));
    ac.append(h('input', { type: 'color', value: s.accent, title: 'Couleur personnalisée', oninput: (e) => { save({ accent: e.target.value }); s.accent = e.target.value; } }));
  };
  drawAccents();
  const toggle = (key, label, hint) => {
    const t = h('div', { class: `toggle ${s[key] ? 'on' : ''}` });
    return h('div', { class: 'field' }, h('label', {}, label), h('label', { class: 'check', onclick: () => { t.classList.toggle('on'); save({ [key]: t.classList.contains('on') }); } }, t, h('span', { class: 'dim', style: { fontSize: '11.5px' } }, hint || '')));
  };
  const select = (key, label, opts) => h('div', { class: 'field' }, h('label', {}, label), h('div', { class: 'ctl' }, h('select', { onchange: (e) => save({ [key]: isNaN(+e.target.value) ? e.target.value : +e.target.value }) }, ...opts.map(([v, l]) => h('option', { value: v, selected: String(s[key]) === String(v) }, l)))));
  body.append(
    h('div', { class: 'section-title', style: { marginTop: 0 } }, 'Thème'), tg,
    h('div', { class: 'section-title' }, 'Couleur d\'accent'), ac,
    h('div', { class: 'section-title' }, 'Interface'),
    toggle('animations', 'Animations', 'Transitions et effets de l\'interface'),
    h('div', { class: 'section-title' }, 'Performances'),
    toggle('proxies', 'Proxys de lecture', 'Fichiers légers pour les formats lourds (4K, ProRes, MKV…)'),
    select('autosave_seconds', 'Sauvegarde auto', [[30, 'Toutes les 30 s'], [60, 'Toutes les minutes'], [180, 'Toutes les 3 min'], [600, 'Toutes les 10 min']]),
    h('div', { class: 'section-title' }, 'Intelligence artificielle'),
    select('whisper_model', 'Modèle Whisper', [['tiny', 'Tiny (très rapide)'], ['base', 'Base'], ['small', 'Small (recommandé)'], ['medium', 'Medium (précis)'], ['large-v3', 'Large v3 (le plus précis)']]),
    select('whisper_device', 'Calcul', [['auto', 'Automatique (GPU si disponible)'], ['cpu', 'Processeur']]),
    h('div', { class: 'section-title' }, 'Voix off'),
    h('div', { class: 'field' }, h('label', {}, 'Dossier des voix'), h('div', { class: 'ctl' }, (() => { const i = h('input', { type: 'text', value: s.voices_dir || '', onchange: (e) => save({ voices_dir: e.target.value }) }); i.addEventListener('keydown', e => e.stopPropagation()); return i; })())),
    h('div', { class: 'field' }, h('label', {}, 'Serveur de voix'), h('div', { class: 'ctl' }, (() => { const i = h('input', { type: 'text', value: s.voicebox_url || '', onchange: (e) => save({ voicebox_url: e.target.value }) }); i.addEventListener('keydown', e => e.stopPropagation()); return i; })())),
    select('voice_model_size', 'Modèle vocal', [['0.6B', 'Qwen3-TTS 0.6B (rapide)'], ['1.7B', 'Qwen3-TTS 1.7B (qualité, téléchargement)']]),
    h('div', { class: 'section-title' }, 'Système'),
    h('div', { class: 'ctx-hint' }, `FFmpeg : ${s.ffmpeg || 'introuvable'}`),
    h('div', { class: 'ctx-hint' }, `Version : MontageAI Studio ${s.version}`));
  modal({ title: `${icon('settings')} Paramètres`, body, buttons: [{ label: 'Fermer', primary: true }] });
}

// ------------------------------------------------------------------ moniteur source
export function sourceMonitor(m) {
  if (m.kind === 'image') return store.run('add_clip', { media_id: m.id, start: store.time });
  const media = m.kind === 'audio' ? h('audio', { src: mediaUrl(m.id), controls: true, style: { width: '100%' } }) : h('video', { class: 'source-video', src: mediaUrl(m.id), controls: true });
  let a = 0, b = m.duration;
  const bar = h('div', { class: 'range-bar' });
  const selEl = h('div', { class: 'sel' }), ph = h('div', { class: 'ph' });
  bar.append(selEl, ph);
  const info = h('div', { class: 'row gap', style: { marginTop: '8px', justifyContent: 'space-between' } });
  const draw = () => {
    selEl.style.left = (a / m.duration * 100) + '%'; selEl.style.width = ((b - a) / m.duration * 100) + '%';
    info.innerHTML = `<span>Entrée <b>${fmtTC(a, m.fps || 30)}</b></span><span>Durée <b>${fmtDur(b - a)}</b></span><span>Sortie <b>${fmtTC(b, m.fps || 30)}</b></span>`;
  };
  media.addEventListener('timeupdate', () => { ph.style.left = (media.currentTime / m.duration * 100) + '%'; });
  bar.addEventListener('pointerdown', (e) => { const r = bar.getBoundingClientRect(); media.currentTime = clamp((e.clientX - r.left) / r.width, 0, 1) * m.duration; });
  const keys = (e) => { if (e.key === 'i') { a = Math.min(media.currentTime, b - 0.04); draw(); } if (e.key === 'o') { b = Math.max(media.currentTime, a + 0.04); draw(); } };
  document.addEventListener('keydown', keys, true);
  draw();
  modal({ title: `${icon('play')} ${m.name}`, wide: true, onClose: () => { document.removeEventListener('keydown', keys, true); media.pause(); },
    body: h('div', {}, media, bar, info,
      h('div', { class: 'row gap', style: { marginTop: '10px' } },
        h('button', { class: 'btn small', onclick: () => { a = Math.min(media.currentTime, b - 0.04); draw(); } }, 'Marquer l\'entrée (I)'),
        h('button', { class: 'btn small', onclick: () => { b = Math.max(media.currentTime, a + 0.04); draw(); } }, 'Marquer la sortie (O)'),
        h('span', { class: 'ctx-hint', style: { margin: 0 } }, 'Le passage sélectionné sera inséré à la tête de lecture.'))),
    buttons: [{ label: 'Annuler' }, { label: 'Ajouter à la fin', action: () => store.run('add_clip', { media_id: m.id, in_point: a, out_point: b }) },
      { label: 'Insérer à la tête de lecture', primary: true, action: () => store.run('add_clip', { media_id: m.id, start: store.time, in_point: a, out_point: b }) }] });
}

// ------------------------------------------------------------------ meilleurs moments
export async function bestMoments(m) {
  const list = h('div', { class: 'moments' }, h('div', { class: 'row gap' }, h('div', { class: 'spinner' }), 'Analyse de la vidéo…'));
  const len = { v: 3 };
  const dlg = modal({ title: `${icon('sparkle')} Meilleurs moments — ${m.name}`, wide: true, body: list, buttons: [{ label: 'Fermer' }] });
  try {
    const res = await store.run('find_best_moments', { media_id: m.id, count: 8, length: len.v });
    list.innerHTML = '';
    if (!res.length) list.append(h('div', { class: 'ctx-hint' }, 'Aucun passage trouvé.'));
    const sheet = await store.run('contact_sheet', { media_id: m.id, count: 12 }).catch(() => null);
    res.forEach((mo, i) => {
      list.append(h('div', { class: 'moment' },
        h('b', { style: { width: '26px', textAlign: 'center' } }, `#${i + 1}`),
        h('div', { class: 'grow' }, h('div', {}, `${fmtTC(mo.start, m.fps || 30)} → ${fmtTC(mo.end, m.fps || 30)}`), h('div', { class: 'ctx-hint', style: { margin: 0 } }, `Score ${mo.score.toFixed(2)}`)),
        h('button', { class: 'btn small', onclick: () => sourcePreview(m, mo.start) }, 'Voir'),
        h('button', { class: 'btn small primary', onclick: () => store.run('add_clip', { media_id: m.id, in_point: mo.start, out_point: mo.end }).then(() => toast('Ajouté', 'success', 1200)) }, 'Ajouter')));
    });
    list.append(h('button', { class: 'btn grad', style: { marginTop: '8px' }, onclick: async () => {
      for (const mo of [...res].sort((x, y) => x.start - y.start)) await store.run('add_clip', { media_id: m.id, in_point: mo.start, out_point: mo.end });
      toast(`${res.length} passages ajoutés dans l'ordre chronologique`, 'success'); dlg.close();
    } }, 'Tout ajouter (ordre chronologique)'));
    if (sheet) list.append(h('div', { class: 'section-title' }, 'Planche contact'), h('img', { src: fileUrl(sheet.path), style: { width: '100%', borderRadius: '8px' } }));
  } catch (e) { list.innerHTML = ''; list.append(h('div', { class: 'ctx-hint' }, e.message)); }
}
function sourcePreview(m, t) {
  const v = h('video', { class: 'source-video', src: mediaUrl(m.id), controls: true, autoplay: true });
  v.addEventListener('loadedmetadata', () => { v.currentTime = t; });
  modal({ title: m.name, wide: true, body: v, onClose: () => v.pause() });
}

// ------------------------------------------------------------------ sous-titres auto
export function autoSubsDialog() {
  const o = { style: 'classic', language: '' };
  const f = (label, ctl) => h('div', { class: 'field' }, h('label', {}, label), h('div', { class: 'ctl' }, ctl));
  const body = h('div', {},
    h('p', { class: 'muted', style: { marginTop: 0 } }, 'La parole des clips (sélectionnés, ou tous) est transcrite avec Whisper puis découpée en sous-titres synchronisés au mot près.'),
    f('Style', h('select', { onchange: (e) => o.style = e.target.value }, ...[['classic', 'Classique'], ['social', 'Réseaux sociaux (gros, percutant)'], ['boxed', 'Encadré'], ['yellow', 'Jaune cinéma']].map(([v, l]) => h('option', { value: v }, l)))),
    f('Langue', h('select', { onchange: (e) => o.language = e.target.value }, ...[['', 'Détection automatique'], ['fr', 'Français'], ['en', 'Anglais'], ['es', 'Espagnol'], ['de', 'Allemand'], ['it', 'Italien'], ['pt', 'Portugais'], ['ar', 'Arabe'], ['ja', 'Japonais']].map(([v, l]) => h('option', { value: v }, l)))),
    h('div', { class: 'ctx-hint' }, 'Premier usage : le modèle Whisper est téléchargé automatiquement.'));
  modal({ title: `${icon('sub')} Sous-titres automatiques`, body, buttons: [{ label: 'Annuler' }, { label: 'Générer', primary: true, action: () => {
    const ids = [...store.selection].filter(id => ['video', 'audio'].includes(store.clip(id)?.type));
    toast('Transcription en cours… (voir la barre d\'état)');
    store.run('auto_subtitles', { clip_ids: ids.length ? ids : undefined, style: o.style, language: o.language || undefined })
      .then(r => toast(`${r.captions} sous-titres ajoutés`, 'success'));
  } }] });
}

// ------------------------------------------------------------------ aperçu exact
export async function exactFrame() {
  const t = store.time;
  const box = h('div', { style: { minHeight: '200px', display: 'grid', placeItems: 'center' } }, h('div', { class: 'spinner' }));
  modal({ title: `${icon('fit')} Rendu exact FFmpeg — ${fmtTC(t, store.fps)}`, wide: true, body: box, buttons: [{ label: 'Fermer' }] });
  try {
    const r = await store.run('snapshot', { time: t, width: 1280 });
    box.innerHTML = '';
    box.append(h('img', { src: fileUrl(r.path), style: { width: '100%', borderRadius: '8px' } }));
  } catch (e) { box.innerHTML = ''; box.append(h('div', { class: 'ctx-hint' }, e.message)); }
}

// ------------------------------------------------------------------ raccourcis & à propos
export const SHORTCUTS = [
  ['Lecture / pause', 'Espace'], ['Image précédente / suivante', '← / →'], ['Avancer / reculer d\'1 s', 'Maj + ← / →'],
  ['Plan précédent / suivant', '↑ / ↓'], ['Début / fin', 'Origine / Fin'], ['Couper à la tête de lecture', 'S  ou  Ctrl+K'],
  ['Supprimer / suppression ripple', 'Suppr / Maj+Suppr'], ['Dupliquer', 'Ctrl+D'], ['Tout sélectionner', 'Ctrl+A'],
  ['Annuler / rétablir', 'Ctrl+Z / Ctrl+Y'], ['Outil sélection / rasoir', 'V / C'], ['Magnétisme', 'N'],
  ['Marqueur', 'M'], ['Point d\'entrée / de sortie', 'I / O'], ['Lecture en boucle', 'L'], ['Zoom timeline', '+ / −  ou  Ctrl+molette'],
  ['Ajuster la timeline', 'Maj+Z'], ['Plein écran aperçu', 'F'], ['Importer', 'Ctrl+I'], ['Exporter', 'Ctrl+E'],
  ['Nouveau / ouvrir / enregistrer', 'Ctrl+N / Ctrl+O / Ctrl+S'], ['Enregistrer sous', 'Ctrl+Maj+S'],
];
export function shortcutsDialog() {
  const list = h('div', { class: 'kbd-list' });
  for (const [a, k] of SHORTCUTS) list.append(h('span', {}, a), h('span', {}, ...k.split('  ').map((x, i) => [i ? ' ' : '', h('kbd', {}, x)])));
  modal({ title: `${icon('keyboard')} Raccourcis clavier`, body: list, buttons: [{ label: 'Fermer', primary: true }] });
}
export function aboutDialog() {
  modal({ title: 'À propos', body: h('div', { style: { textAlign: 'center' } },
    h('div', { class: 'splash-logo', style: { margin: '6px auto 14px' } }),
    h('h2', { style: { margin: '0 0 4px' } }, 'MontageAI Studio'),
    h('div', { class: 'muted' }, `Version ${store.settings.version || ''}`),
    h('p', { class: 'muted' }, 'Montage vidéo professionnel piloté par l\'IA. Python · Tkinter/TkWebView · HTML/CSS/JS · FFmpeg · MCP.'),
    h('p', { class: 'ctx-hint' }, 'Transcription : faster-whisper · Analyse : OpenCV/NumPy · Rendu 3D : moteur logiciel intégré.')),
    buttons: [{ label: 'Fermer', primary: true }] });
}
