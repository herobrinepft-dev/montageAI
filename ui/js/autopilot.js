// Montage automatique par l'IA : dépôt de la vidéo → plateforme → progression en direct → aperçu → export HQ
import { store } from './store.js';
import { assetUrl, fileUrl, upload, win } from './api.js';
import { h, icon, toast, modal, fmtDur } from './util.js';

const PLATFORMS = [
  ['youtube', 'YouTube', '16:9 · 1080p', 'durée libre', 16 / 9, '#ff3b3b'],
  ['shorts', 'YouTube Shorts', '9:16 · vertical', '≤ 59 s', 9 / 16, '#ff3b3b'],
  ['tiktok', 'TikTok', '9:16 · vertical', '≤ 90 s', 9 / 16, '#25f4ee'],
  ['reels', 'Instagram Reels', '9:16 · vertical', '≤ 90 s', 9 / 16, '#e1306c'],
  ['instagram', 'Instagram', '4:5 · fil', '≤ 60 s', 4 / 5, '#e1306c'],
  ['square', 'Carré', '1:1 · universel', '≤ 60 s', 1, '#7c5cff'],
];
const MOODS = [['auto', 'Choisie par l’IA'], ['energetic', 'Énergique'], ['corporate', 'Corporate / positif'], ['chill', 'Chill / lo-fi'], ['cinematic', 'Cinématique'], ['ambient', 'Ambiant']];
const STEP_ICON = { pending: '<span class="ap-dot"></span>', running: '<span class="spin-sm"></span>', done: '✓', skipped: '–', error: '!' };

const A = {
  phase: 'setup', source: null, platform: 'shorts', duration: 'auto', music: 'auto', mood: 'auto', language: '',
  subtitles: true, motion: true, zooms: true, audio_clean: true, cut_fillers: true,
  jobId: null, steps: [], summary: null, error: null, started: 0, exportJob: null, exportPath: null,
};
let dlg = null, body = null, timer = 0;

export function openAutopilot(preset = {}) {
  Object.assign(A, preset);
  if (dlg && dlg.el.isConnected) { render(); return; }
  body = h('div', { class: 'ap' });
  dlg = modal({ title: `${icon('wand')} Montage automatique par l'IA`, body, wide: true, onClose: () => { dlg = null; clearInterval(timer); } });
  dlg.el.classList.add('ap-modal');
  timer = setInterval(() => { if (A.phase === 'running') renderProgressOnly(); }, 1000);
  render();
}

export function onAutopilotEvent(ev) {
  if (A.jobId && ev.jobId !== A.jobId) return;
  A.jobId = ev.jobId; A.steps = ev.steps || A.steps;
  if (ev.summary && Object.keys(ev.summary).length) A.summary = ev.summary;
  if (A.phase !== 'running' && A.phase !== 'done') A.phase = 'running';
  if (dlg) render();
}
export function onAutopilotJob(job) {
  if (job.kind === 'autopilot' && job.id === A.jobId) {
    A.jobProgress = job.progress; A.jobMessage = job.message;
    if (job.status === 'done') { A.phase = 'done'; if (job.result && typeof job.result === 'object') A.summary = job.result; if (!dlg) toast('Montage automatique terminé : cliquez sur « Montage auto » pour voir le résultat.', 'success', 7000); }
    if (job.status === 'error' || job.status === 'cancelled') { A.phase = 'error'; A.error = job.status === 'cancelled' ? 'Montage annulé.' : job.error; }
    if (dlg) render();
  }
  if (A.exportJob && job.id === A.exportJob) { A.exportStatus = job; if (dlg) render(); }
}

// ------------------------------------------------------------------ rendu
function render() {
  if (!body) return;
  body.innerHTML = '';
  if (A.phase === 'setup') setup();
  else if (A.phase === 'running') running();
  else if (A.phase === 'done') done();
  else failed();
}
function renderProgressOnly() {
  const el = body?.querySelector('.ap-elapsed');
  if (el) el.textContent = elapsed();
}
const elapsed = () => { const s = Math.max(0, (Date.now() - A.started) / 1000); return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`; };

function setup() {
  // ---- source
  const drop = h('div', { class: `ap-drop ${A.source ? 'has' : ''}` });
  const fileIn = h('input', { type: 'file', accept: 'video/*', hidden: true });
  const choose = async () => {
    try {
      const paths = await win.dialog('open_media');
      const p = Array.isArray(paths) ? paths[0] : paths;
      if (p) { A.source = { path: p, name: p.split(/[\\/]/).pop() }; render(); }
    } catch { fileIn.click(); }
  };
  const take = async (file) => {
    if (!file) return;
    drop.classList.add('busy');
    drop.innerHTML = `<div class="spinner"></div><b>Import de ${file.name}…</b>`;
    try {
      const r = await upload(file);
      const mid = r.mediaIds?.[0];
      const m = mid && store.media(mid);
      A.source = { mediaId: mid, name: m?.name || file.name };
    } catch (e) { toast(e.message, 'error'); }
    render();
  };
  fileIn.onchange = () => take(fileIn.files[0]);
  drop.addEventListener('dragover', (e) => { e.preventDefault(); e.stopPropagation(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', (e) => { e.preventDefault(); e.stopPropagation(); drop.classList.remove('over'); take(e.dataTransfer.files[0]); });
  drop.addEventListener('click', (e) => { if (!e.target.closest('button')) choose(); });
  if (A.source) {
    const m = A.source.mediaId && store.media(A.source.mediaId);
    drop.append(
      h('div', { class: 'ap-src-thumb', style: m?.thumb ? { backgroundImage: `url("${assetUrl(m.id, 'thumb', m.key)}")` } : {} }, m?.thumb ? null : h('span', { html: icon('film') })),
      h('div', { class: 'ap-src-info' }, h('b', {}, A.source.name), h('small', {}, m ? `${m.width}×${m.height} · ${fmtDur(m.duration)}${m.hasAudio ? ' · avec son' : ' · sans son'}` : 'Fichier sélectionné'),
        h('button', { class: 'btn small', onclick: (e) => { e.stopPropagation(); A.source = null; render(); } }, 'Changer de vidéo')));
  } else {
    drop.append(h('div', { class: 'ap-drop-ico', html: icon('download') }), h('b', {}, 'Déposez votre vidéo ici'), h('small', {}, 'ou cliquez pour la choisir — MP4, MOV, MKV, WebM…'));
  }
  const vids = Object.values(store.project?.media || {}).filter(m => m.kind === 'video' && !m.generated);
  const chips = vids.length ? h('div', { class: 'ap-chips' }, h('span', { class: 'dim' }, 'Ou une vidéo du projet :'),
    ...vids.slice(0, 6).map(m => h('button', { class: `chip clickable ${A.source?.mediaId === m.id ? 'sel' : ''}`, onclick: () => { A.source = { mediaId: m.id, name: m.name }; render(); } }, m.name))) : null;

  // ---- plateformes
  const plats = h('div', { class: 'ap-plats' });
  for (const [k, name, fmt, len, ratio, color] of PLATFORMS) {
    const w = ratio >= 1 ? 40 : 40 * ratio, hh = ratio >= 1 ? 40 / ratio : 40;
    plats.append(h('button', { class: `ap-plat ${A.platform === k ? 'sel' : ''}`, style: { '--pc': color }, onclick: () => { A.platform = k; render(); } },
      h('div', { class: 'ap-plat-shape' }, h('i', { style: { width: w + 'px', height: hh + 'px' } })),
      h('b', {}, name), h('small', {}, fmt), h('small', { class: 'dim' }, len)));
  }
  // ---- options
  const sel = (key, opts) => { const s = h('select', { onchange: (e) => { A[key] = e.target.value; render(); } }, ...opts.map(([v, l]) => h('option', { value: v, selected: String(A[key]) === String(v) }, l))); return s; };
  const audioMedia = Object.values(store.project?.media || {}).filter(m => m.kind === 'audio');
  const tg = (key, label, hint) => h('button', { class: `ap-toggle ${A[key] ? 'on' : ''}`, title: hint, onclick: () => { A[key] = !A[key]; render(); } }, h('span', { class: 'toggle' + (A[key] ? ' on' : '') }), label);
  const opts = h('div', { class: 'ap-opts' },
    h('div', { class: 'ap-opt' }, h('label', {}, 'Durée finale'), sel('duration', [['auto', 'Automatique'], [15, '15 s'], [30, '30 s'], [45, '45 s'], [60, '60 s'], [90, '90 s'], [180, '3 min']])),
    h('div', { class: 'ap-opt' }, h('label', {}, 'Musique'), sel('music', [['auto', 'Composée par l’IA'], ['none', 'Aucune'], ...audioMedia.map(m => [m.id, `Projet : ${m.name}`])])),
    A.music === 'auto' ? h('div', { class: 'ap-opt' }, h('label', {}, 'Ambiance'), sel('mood', MOODS)) : null,
    h('div', { class: 'ap-opt' }, h('label', {}, 'Langue'), sel('language', [['', 'Détection auto'], ['fr', 'Français'], ['en', 'Anglais'], ['es', 'Espagnol'], ['de', 'Allemand'], ['it', 'Italien']])));
  const toggles = h('div', { class: 'ap-toggles' },
    tg('cut_fillers', 'Couper silences & hésitations', 'Supprime les blancs, « euh », « hum »'),
    tg('subtitles', 'Sous-titres', 'Transcription Whisper synchronisée au mot'),
    tg('zooms', 'Zooms dynamiques', 'Punch-in sur les coupes, zooms sur les moments forts'),
    tg('motion', 'Motion design', 'Accroche animée + outro avec appel à l’action'),
    tg('audio_clean', 'Nettoyage audio', 'Réduction de bruit, voix claire, normalisation'));
  const go = h('button', { class: 'btn grad ap-go', disabled: !A.source, html: `${icon('wand')} Lancer le montage IA`, onclick: start });
  body.append(
    h('div', { class: 'ap-hero' }, h('h2', {}, 'Déposez. Cliquez. ', h('span', { class: 'grad-text' }, 'Publiez.')),
      h('p', {}, 'L’IA analyse toute la vidéo, coupe les temps morts, garde les meilleurs moments, recadre, zoome, sous-titre, nettoie le son, compose la musique et ajoute le motion design. Vous n’avez rien à monter.')),
    h('div', { class: 'ap-grid' },
      h('div', {}, h('div', { class: 'ap-label' }, '1 · Votre vidéo'), drop, fileIn, chips),
      h('div', {}, h('div', { class: 'ap-label' }, '2 · Plateforme'), plats)),
    h('div', { class: 'ap-label' }, '3 · Réglages (facultatifs)'), opts, toggles,
    h('div', { class: 'ap-foot' }, h('span', { class: 'dim' }, 'Un nouveau projet est créé et enregistré automatiquement (votre projet actuel est sauvegardé).'), go));
}

async function start() {
  const params = { platform: A.platform, duration: A.duration, music: A.music, mood: A.mood, subtitles: A.subtitles, motion: A.motion,
    zooms: A.zooms, audio_clean: A.audio_clean, cut_fillers: A.cut_fillers, language: A.language || undefined };
  if (A.source.mediaId) params.media_id = A.source.mediaId; else params.path = A.source.path;
  try {
    const r = await store.run('autopilot', params);
    Object.assign(A, { jobId: r.jobId, phase: 'running', steps: [], summary: null, error: null, started: Date.now(), exportJob: null, exportStatus: null, exportPath: null });
    render();
  } catch { /* toast */ }
}

function stepList() {
  const list = h('div', { class: 'ap-steps' });
  const steps = A.steps.length ? A.steps : [{ label: 'Démarrage…', status: 'running', detail: '' }];
  for (const s of steps) list.append(h('div', { class: `ap-step ${s.status}` },
    h('span', { class: 'ap-step-ico', html: STEP_ICON[s.status] || '' }),
    h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', {}, s.label), s.detail ? h('small', {}, s.detail) : null),
    s.seconds != null ? h('span', { class: 'ap-step-time' }, `${s.seconds} s`) : null));
  return list;
}

function running() {
  const pct = Math.round((A.jobProgress || 0) * 100);
  const plat = PLATFORMS.find(p => p[0] === A.platform);
  body.append(
    h('div', { class: 'ap-run-head' },
      h('div', { class: 'ap-orb', html: icon('ai') }),
      h('div', { class: 'grow' }, h('h3', {}, 'L’IA monte votre vidéo…'), h('div', { class: 'dim' }, `${A.source?.name || ''} → ${plat?.[1] || ''} · ${A.jobMessage || ''}`)),
      h('div', { class: 'ap-pct' }, `${pct} %`, h('small', { class: 'ap-elapsed' }, elapsed())),
      h('button', { class: 'btn small danger', onclick: () => store.run('cancel_job', { job_id: A.jobId }) }, 'Annuler')),
    h('div', { class: 'ap-bar' }, h('i', { style: { width: pct + '%' } })),
    stepList());
}

function done() {
  const s = A.summary || {};
  const plat = PLATFORMS.find(p => p[0] === A.platform);
  const vertical = plat && plat[4] < 1;
  const vid = s.preview ? h('video', { class: `ap-video ${vertical ? 'vertical' : ''}`, src: fileUrl(s.preview), controls: true, autoplay: true, playsinline: true }) : h('div', { class: 'ap-video empty' }, 'Aperçu non généré');
  const stat = (v, l) => h('div', { class: 'ap-stat' }, h('b', {}, String(v)), h('small', {}, l));
  const ex = A.exportStatus;
  const exportBox = h('div', { class: 'ap-export' });
  if (ex && (ex.status === 'running' || ex.status === 'queued')) {
    exportBox.append(h('div', { class: 'row gap' }, h('div', { class: 'spinner', style: { width: '16px', height: '16px', borderWidth: '2px' } }), h('b', {}, `Export HQ ${Math.round(ex.progress * 100)} %`)),
      h('div', { class: 'ap-bar' }, h('i', { style: { width: Math.round(ex.progress * 100) + '%' } })), h('small', { class: 'dim' }, ex.message || ''));
  } else if (ex && ex.status === 'done') {
    exportBox.append(h('b', { style: { color: '#2fd17d' } }, '✓ Vidéo finale exportée'), h('small', { class: 'dim ellip' }, A.exportPath || ''),
      h('button', { class: 'btn small', onclick: () => win.dialog('reveal', { path: A.exportPath }) }, 'Afficher le fichier'));
  } else if (ex && ex.status === 'error') {
    exportBox.append(h('b', { style: { color: '#ff6b70' } }, 'Échec de l’export'), h('small', {}, (ex.error || '').split('\n').slice(-2).join(' ')));
  }
  body.append(
    h('div', { class: 'ap-done' },
      h('div', { class: 'ap-done-video' }, vid),
      h('div', { class: 'ap-done-side' },
        h('div', { class: 'ap-done-title' }, h('span', { class: 'ap-check' }, '✓'), h('div', {}, h('h3', {}, s.title || 'Montage terminé'), h('small', { class: 'dim' }, `${s.platform || ''} · prêt à publier`))),
        h('div', { class: 'ap-stats' },
          stat(`${fmtDur(s.sourceDuration)} → ${fmtDur(s.finalDuration)}`, 'durée'), stat(s.cuts ?? '–', 'plans gardés'),
          stat(`${s.removedSeconds ?? 0} s`, 'temps morts coupés'), stat(s.captions ?? '–', 'sous-titres'),
          stat(s.zooms ?? '–', 'zooms'), stat(s.music || '–', 'musique')),
        exportBox,
        h('button', { class: 'btn grad block ap-go', disabled: ex && ex.status === 'running', html: `${icon('download')} Exporter en haute qualité`, onclick: exportHQ }),
        h('div', { class: 'row gap' },
          h('button', { class: 'btn grow', onclick: () => dlg?.close() }, 'Ouvrir dans l’éditeur'),
          h('button', { class: 'btn grow', onclick: () => { A.phase = 'setup'; A.source = null; render(); } }, 'Nouveau montage')),
        h('details', { class: 'ap-details' }, h('summary', {}, 'Détail des étapes'), stepList()))));
}

async function exportHQ() {
  const s = A.summary || {};
  const name = (store.project?.name || 'montage').replace(/[\\/:*?"<>|]/g, '');
  const path = await win.dialog('save_export', { name, ext: '.mp4' });
  if (!path) return;
  const r = await store.run('export', { path, preset: s.export || 'youtube1080', options: { normalize: true, quality: 'high', preset: 'medium' } });
  A.exportJob = r.jobId; A.exportPath = r.path; A.exportStatus = { status: 'running', progress: 0 };
  render();
}

function failed() {
  body.append(h('div', { class: 'ap-fail' },
    h('div', { class: 'ap-orb err', html: icon('info') }),
    h('h3', {}, 'Le montage n’a pas pu aller au bout'),
    h('p', { class: 'dim' }, A.error || 'Erreur inconnue'),
    stepList(),
    h('div', { class: 'row gap', style: { justifyContent: 'center' } },
      h('button', { class: 'btn', onclick: () => { A.phase = 'setup'; render(); } }, 'Modifier les réglages'),
      h('button', { class: 'btn primary', onclick: start }, 'Réessayer'))));
}
