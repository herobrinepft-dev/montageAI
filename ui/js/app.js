// Point d'entrée de l'interface
import { call, events, win, upload } from './api.js';
import { store } from './store.js';
import { $, $$, h, icon, fmtTC, toast, showMenu, closeMenus, confirmBox, modal, throttle } from './util.js';
import { Preview } from './preview.js';
import { Timeline } from './timeline.js';
import { Inspector } from './inspector.js';
import { Panels } from './panels.js';
import * as D from './dialogs.js';
import { initAssistant, toggleAssistant, askAssistant, updateBadge } from './assistant.js';
import { showHome } from './home.js';
import { openStudio, onMotionEvent } from './motion_ui.js';
import { openAutopilot, onAutopilotEvent, onAutopilotJob } from './autopilot.js';
import { openPalette, buildCommands } from './palette.js';

let preview, timeline;

// ====================================================================== actions partagées
const actions = {
  async importMedia() {
    const paths = await win.dialog('open_media');
    if (paths && paths.length) { const r = await store.run('import_media', { paths }); if (r.mediaIds.length) toast(`${r.mediaIds.length} média(s) importé(s)`, 'success'); }
  },
  async newProject() {
    if (store.dirty && !(await confirmBox('Nouveau projet', 'Les modifications non enregistrées seront perdues.', 'Continuer', true))) return;
    await store.run('new_project', {});
    store.select([]); store.setTime(0);
  },
  async openProject(path) {
    if (store.dirty && !(await confirmBox('Ouvrir un projet', 'Les modifications non enregistrées seront perdues.', 'Continuer', true))) return;
    path = path || await win.dialog('open_project');
    if (path) { await store.run('open_project', { path }); store.select([]); store.setTime(0); timeline.zoomFit(); }
  },
  async save(as = false) {
    let path = store.project.path;
    if (as || !path) { path = await win.dialog('save_project', { name: store.project.name }); if (!path) return; }
    await store.run('save_project', { path });
  },
  exportDialog: () => D.exportDialog(),
  settings: () => D.settingsDialog(),
  sourceMonitor: (m) => D.sourceMonitor(m),
  bestMoments: (m) => D.bestMoments(m),
  autoSubs: () => D.autoSubsDialog(),
  autopilot: (p) => openAutopilot(p),
  askAssistant: (t) => askAssistant(t),
  assistant: () => toggleAssistant(),
  home: () => showHome(actions, { force: true }),
  palette: () => { const p = () => buildCommands(menus(), { toast, panels, assistant: () => toggleAssistant(true), autoSubs: () => D.autoSubsDialog(), home: () => showHome(actions, { force: true }) }); p.ask = (q) => askAssistant(q); openPalette(p); },
  splitAtPlayhead() {
    const t = store.time;
    const ids = [...store.selection].filter(id => { const c = store.clip(id); return c && t > c.start && t < c.start + c.duration; });
    if (ids.length) ids.forEach(id => store.run('split_clip', { clip_id: id, time: t }));
    else store.run('split_at', { time: t });
  },
  deleteSelection(ripple = store.ripple) {
    const ids = [...store.selection];
    if (ids.length) { store.run('delete_clips', { clip_ids: ids, ripple }); store.select([]); }
  },
  addMarker() { store.run('add_marker', { time: store.time, label: '' }); },
  clipMenu(x, y, c, m, t, av) {
    const inside = t > c.start && t < c.start + c.duration;
    const ids = [...store.selection];
    showMenu(x, y, [
      { label: 'Couper ici', icon: 'scissors', kbd: 'S', disabled: !inside && !(store.time > c.start && store.time < c.start + c.duration), action: () => store.run('split_clip', { clip_id: c.id, time: inside ? Math.round(t * store.fps) / store.fps : store.time }) },
      { label: 'Dupliquer', icon: 'copy', kbd: 'Ctrl+D', action: () => store.run('duplicate_clip', { clip_id: c.id }) },
      { label: 'Supprimer', icon: 'trash', kbd: 'Suppr', action: () => actions.deleteSelection(false) },
      { label: 'Supprimer et refermer', kbd: 'Maj+Suppr', action: () => actions.deleteSelection(true) },
      '-',
      c.type !== 'audio' ? { label: 'Transition fondu', icon: 'transition', action: () => store.run('set_transition', { clip_id: c.id, type: 'fade', duration: 0.6 }) } : null,
      c.transitionIn ? { label: 'Retirer la transition', action: () => store.run('set_transition', { clip_id: c.id, type: null }) } : null,
      ['video', 'image'].includes(c.type) ? { label: 'Effet Ken Burns', icon: 'fit', action: () => store.run('ken_burns', { clip_id: c.id }) } : null,
      c.type === 'video' && m?.hasAudio ? { label: 'Détacher l\'audio', icon: 'music', action: () => store.run('detach_audio', { clip_id: c.id }) } : null,
      '-',
      av && m?.hasAudio ? { label: 'Supprimer les silences (IA)', icon: 'ai', action: () => store.run('remove_silences', { clip_id: c.id }).then(r => toast(`${r.removedSeconds} s supprimées`, 'success')) } : null,
      c.type === 'video' ? { label: 'Couper aux changements de plan (IA)', icon: 'ai', action: () => store.run('split_at_scenes', { clip_id: c.id }).then(r => toast(`${r.clips.length} plans`, 'success')) } : null,
      av && m?.hasAudio ? { label: 'Sous-titres automatiques (IA)', icon: 'sub', action: () => D.autoSubsDialog() } : null,
      m ? { label: 'Afficher le média', icon: 'media', action: () => { store.selectedMedia = m.id; panels.show('media'); } } : null,
      '-',
      { label: c.muted ? 'Réactiver le son' : 'Couper le son', icon: c.muted ? 'vol' : 'mute', action: () => store.run('update_clips', { clip_ids: ids, props: { muted: !c.muted } }) },
    ]);
  },
};
let panels;

// ====================================================================== menus de la barre de titre
function menus() {
  const recent = (store.settings.recent_projects || []).slice(0, 8).map(p => ({ label: p.split(/[\\/]/).pop(), action: () => actions.openProject(p) }));
  return {
    'Fichier': [
      { label: "Page d'accueil", icon: 'media', action: () => actions.home() },
      { label: 'Nouveau projet', icon: 'plus', kbd: 'Ctrl+N', action: actions.newProject },
      { label: 'Ouvrir…', icon: 'folder', kbd: 'Ctrl+O', action: () => actions.openProject() },
      ...(recent.length ? ['-', ...recent] : []),
      '-',
      { label: 'Enregistrer', icon: 'save', kbd: 'Ctrl+S', action: () => actions.save() },
      { label: 'Enregistrer sous…', kbd: 'Ctrl+Maj+S', action: () => actions.save(true) },
      { label: 'Récupérer la sauvegarde automatique', icon: 'refresh', action: () => store.run('recover_autosave') },
      '-',
      { label: 'Importer des médias…', icon: 'media', kbd: 'Ctrl+I', action: actions.importMedia },
      { label: 'Exporter la vidéo…', icon: 'download', kbd: 'Ctrl+E', action: actions.exportDialog },
      '-',
      { label: 'Quitter', icon: 'close', action: quit },
    ],
    'Édition': [
      { label: 'Annuler', icon: 'undo', kbd: 'Ctrl+Z', disabled: !store.canUndo, action: () => store.run('undo') },
      { label: 'Rétablir', icon: 'redo', kbd: 'Ctrl+Y', disabled: !store.canRedo, action: () => store.run('redo') },
      '-',
      { label: 'Couper à la tête de lecture', icon: 'scissors', kbd: 'S', action: actions.splitAtPlayhead },
      { label: 'Dupliquer', icon: 'copy', kbd: 'Ctrl+D', action: () => [...store.selection].forEach(id => store.run('duplicate_clip', { clip_id: id })) },
      { label: 'Supprimer', icon: 'trash', kbd: 'Suppr', action: () => actions.deleteSelection() },
      { label: 'Tout sélectionner', kbd: 'Ctrl+A', action: () => store.select(Object.keys(store.project.clips)) },
      '-',
      { label: 'Fermer les espaces', icon: 'gap', action: () => store.run('close_gaps') },
      { label: 'Vider la timeline', danger: true, action: async () => { if (await confirmBox('Vider la timeline', 'Tous les clips seront retirés (annulable).', 'Vider', true)) store.run('clear_timeline'); } },
    ],
    'Affichage': [
      { label: 'Ajuster la timeline', icon: 'fit', kbd: 'Maj+Z', action: () => timeline.zoomFit() },
      { label: 'Zoom avant', kbd: '+', action: () => timeline.setZoom(store.pps * 1.3) },
      { label: 'Zoom arrière', kbd: '−', action: () => timeline.setZoom(store.pps / 1.3) },
      '-',
      { label: 'Palette de commandes', icon: 'search', kbd: 'Ctrl+Maj+P', action: () => actions.palette() },
      { label: 'Aperçu plein écran', kbd: 'F', action: toggleFullscreen },
      { label: 'Rendu exact de l\'image (FFmpeg)', icon: 'fit', action: D.exactFrame },
      '-',
      ...Object.entries(D.THEMES).map(([k, [n]]) => ({ label: `Thème ${n}`, icon: store.settings.theme === k ? 'check' : null, action: () => store.run('update_settings', { values: { theme: k } }).then(s => { Object.assign(store.settings, s); D.applyTheme(s); }) })),
      '-',
      { label: 'Paramètres…', icon: 'settings', action: actions.settings },
    ],
    'IA': [
      { label: 'Montage automatique (déposer une vidéo)…', icon: 'wand', action: () => openAutopilot() },
      { label: 'Assistant IA', icon: 'ai', kbd: 'Ctrl+J', action: () => toggleAssistant(true) },
      { label: 'Montage automatique…', icon: 'wand', action: () => panels.show('ai') },
      { label: 'Studio Motion (motion design)', icon: 'motion', action: () => openStudio({}) },
      { label: 'Recadrage intelligent 9:16', icon: 'fit', action: () => store.run('smart_reframe', { aspect: '9:16' }).then(() => toast('Recadrage lancé : suivi des visages…')) },
      { label: 'Voix claire sur la sélection', icon: 'mic', action: () => { const ids = [...store.selection]; if (!ids.length) return toast('Sélectionnez un clip.', 'warning'); store.run('enhance_voice', { clip_ids: ids }).then(() => toast('Voix claire appliquée', 'success')); } },
      { label: 'Sous-titres automatiques…', icon: 'sub', action: actions.autoSubs },
      { label: 'Analyser tous les médias', icon: 'ai', action: () => store.run('analyze_media', {}).then(r => toast(`${r.jobIds.length} analyses lancées`)) },
      { label: 'Générateurs 3D & VFX', icon: 'cube', action: () => panels.show('gen') },
      '-',
      { label: 'Connecter Claude (MCP)…', icon: 'link', action: () => panels.show('ai') },
    ],
    'Aide': [
      { label: 'Raccourcis clavier', icon: 'keyboard', action: D.shortcutsDialog },
      { label: 'À propos', icon: 'info', action: D.aboutDialog },
    ],
  };
}
function buildMenubar() {
  const bar = $('#menubar');
  for (const name of ['Fichier', 'Édition', 'Affichage', 'IA', 'Aide']) {
    const el = h('div', { class: 'menu-item' }, name);
    const open = () => {
      $$('.menu-item.open').forEach(x => x.classList.remove('open'));
      el.classList.add('open');
      const r = el.getBoundingClientRect();
      showMenu(r.left, r.bottom + 4, menus()[name]);
    };
    el.addEventListener('pointerdown', (e) => { e.stopPropagation(); if (el.classList.contains('open')) { closeMenus(); } else open(); });
    el.addEventListener('pointerenter', () => { if ($('.menu-item.open') && !el.classList.contains('open')) open(); });
    bar.append(el);
  }
  document.addEventListener('menuclosed', () => $$('.menu-item.open').forEach(x => x.classList.remove('open')));
}

// ====================================================================== fenêtre sans bordure
function windowChrome() {
  $('#win-min').onclick = () => win.minimize();
  $('#win-max').onclick = () => win.maximize();
  $('#win-close').onclick = quit;
  const tb = $('#titlebar');
  tb.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || e.target.closest('button, .menu-item, input, select, .logo')) return;
    win.drag();
  });
  tb.addEventListener('dblclick', (e) => { if (!e.target.closest('button, .menu-item')) win.maximize(); });
  window.__winState = (s) => document.getElementById('app').classList.toggle('maximized', !!s.maximized);
  for (const rz of $$('.rz')) {
    rz.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      rz.setPointerCapture(e.pointerId);
      win.resizeStart(rz.dataset.edge);
      const move = throttle(() => win.resizeMove(), 16);
      const up = () => { rz.removeEventListener('pointermove', move); rz.removeEventListener('pointerup', up); win.resizeEnd(); };
      rz.addEventListener('pointermove', move); rz.addEventListener('pointerup', up);
    });
  }
}
async function quit() {
  if (store.dirty && Object.keys(store.project.clips).length) {
    const choice = await new Promise((res) => {
      modal({ title: 'Quitter MontageAI Studio', body: h('p', { class: 'muted', style: { margin: 0 } }, 'Le projet contient des modifications non enregistrées.'),
        buttons: [{ label: 'Annuler', action: () => res('cancel') }, { label: 'Quitter sans enregistrer', cls: 'danger', action: () => res('quit') }, { label: 'Enregistrer et quitter', primary: true, action: () => res('save') }],
        onClose: () => res('cancel') });
    });
    if (choice === 'cancel') return;
    if (choice === 'save') { await actions.save(); if (store.dirty) return; }
  }
  win.close();
}

// ====================================================================== séparateurs redimensionnables
function splitters() {
  const root = document.documentElement;
  const saved = JSON.parse(localStorage.layout || '{}');
  for (const [k, v] of Object.entries(saved)) root.style.setProperty(k, v);
  for (const sp of $$('.splitter')) {
    sp.addEventListener('pointerdown', (e) => {
      e.preventDefault(); sp.classList.add('drag'); sp.setPointerCapture(e.pointerId);
      const kind = sp.dataset.split;
      const start = { x: e.clientX, y: e.clientY, left: $('#left').offsetWidth, right: $('#inspector').offsetWidth, tl: $('#timeline').offsetHeight };
      const move = (ev) => {
        if (kind === 'left') root.style.setProperty('--left-w', Math.max(240, Math.min(600, start.left + ev.clientX - start.x)) + 'px');
        if (kind === 'right') root.style.setProperty('--right-w', Math.max(260, Math.min(560, start.right - (ev.clientX - start.x))) + 'px');
        if (kind === 'timeline') root.style.setProperty('--tl-h', Math.max(160, Math.min(innerHeight - 260, start.tl - (ev.clientY - start.y))) + 'px');
        preview?.fitStage();
      };
      const up = () => {
        sp.classList.remove('drag'); sp.removeEventListener('pointermove', move); sp.removeEventListener('pointerup', up);
        localStorage.layout = JSON.stringify({ '--left-w': root.style.getPropertyValue('--left-w'), '--right-w': root.style.getPropertyValue('--right-w'), '--tl-h': root.style.getPropertyValue('--tl-h') });
      };
      sp.addEventListener('pointermove', move); sp.addEventListener('pointerup', up);
    });
  }
}

// ====================================================================== transport & visionneuse
function transport() {
  const tp = (a) => {
    const f = 1 / store.fps;
    if (a === 'play') preview.toggle();
    if (a === 'start') store.setTime(0);
    if (a === 'end') store.setTime(store.duration);
    if (a === 'prev') { preview.pause(); store.setTime(store.time - f); }
    if (a === 'next') { preview.pause(); store.setTime(store.time + f); }
    if (a === 'loop') { store.loop = !store.loop; $('[data-tp=loop]').classList.toggle('on', store.loop); toast(store.loop ? 'Lecture en boucle activée' : 'Lecture en boucle désactivée', 'info', 1400); }
  };
  $$('[data-tp]').forEach(b => b.onclick = () => tp(b.dataset.tp));
  store.on('time', ({ t }) => { $('#tc-cur').textContent = fmtTC(t, store.fps); });
  const vol = $('#preview-volume');
  vol.oninput = () => { preview.volume = +vol.value; preview.sync(false); vol.style.setProperty('--p', vol.value * 100 + '%'); };
  vol.style.setProperty('--p', '100%');
  $('#btn-mute').onclick = () => { preview.muted = !preview.muted; $('#btn-mute').classList.toggle('muted', preview.muted); preview.sync(false); };
  $('#btn-safe').onclick = (e) => { const g = $('#safe-guides'); g.hidden = !g.hidden; e.currentTarget.classList.toggle('on', !g.hidden); };
  $('#btn-exact').onclick = D.exactFrame;
  $('#btn-fullscreen').onclick = toggleFullscreen;
  $('#viewer-quality').onchange = (e) => { preview.quality = e.target.value; preview.resize(); };
  $('#preview').addEventListener('click', () => preview.toggle());
  new ResizeObserver(() => preview.fitStage()).observe($('#stage'));
  $$('[data-action=import]').forEach(b => b.onclick = actions.importMedia);
  $$('[data-action=open-ai]').forEach(b => b.onclick = () => panels.show('ai'));
  $('#btn-export-top').onclick = actions.exportDialog;
  $('#btn-ai-quick').onclick = () => panels.show('ai');
  $('#btn-assistant').onclick = () => toggleAssistant();
  $('#btn-autopilot').onclick = () => openAutopilot();
  $('#btn-palette').onclick = () => actions.palette();
  $('.logo').onclick = () => actions.home();
}
function toggleFullscreen() { $('#viewer').classList.toggle('fullscreen'); setTimeout(() => preview.fitStage(), 30); }

// ====================================================================== clavier
function keyboard() {
  document.addEventListener('keydown', (e) => {
    if (e.target.matches('input[type=text], input[type=number], textarea, select') || $('#overlay-root .backdrop')) {
      if (e.key === 'Escape') e.target.blur?.();
      return;
    }
    const k = e.key, ctrl = e.ctrlKey || e.metaKey, f = 1 / store.fps;
    const edits = () => [...new Set(Object.values(store.project.clips).flatMap(c => [c.start, c.start + c.duration]))].sort((a, b) => a - b);
    const map = {
      ' ': () => preview.toggle(),
      'ArrowLeft': () => { preview.pause(); store.setTime(store.time - (e.shiftKey ? 1 : f)); },
      'ArrowRight': () => { preview.pause(); store.setTime(store.time + (e.shiftKey ? 1 : f)); },
      'ArrowUp': () => { const p = edits().filter(x => x < store.time - 1e-3).pop(); store.setTime(p ?? 0); },
      'ArrowDown': () => { const n = edits().find(x => x > store.time + 1e-3); if (n != null) store.setTime(n); },
      'Home': () => store.setTime(0), 'End': () => store.setTime(store.duration),
      'Delete': () => actions.deleteSelection(e.shiftKey || store.ripple), 'Backspace': () => actions.deleteSelection(e.shiftKey || store.ripple),
      'Escape': () => { store.select([]); preview.pause(); },
    };
    const lower = k.toLowerCase();
    if (ctrl && (lower === 'p' || (e.shiftKey && lower === 'p'))) { e.preventDefault(); actions.palette(); return; }
    if (ctrl && lower === 'j') { e.preventDefault(); toggleAssistant(); return; }
    if (ctrl) {
      const cm = {
        z: () => store.run(e.shiftKey ? 'redo' : 'undo'), y: () => store.run('redo'),
        s: () => actions.save(e.shiftKey), o: () => actions.openProject(), n: () => actions.newProject(),
        i: () => actions.importMedia(), e: () => actions.exportDialog(), k: () => actions.splitAtPlayhead(),
        d: () => [...store.selection].forEach(id => store.run('duplicate_clip', { clip_id: id })),
        a: () => store.select(Object.keys(store.project.clips)),
      };
      if (cm[lower]) { e.preventDefault(); cm[lower](); }
      return;
    }
    const single = {
      s: actions.splitAtPlayhead, v: () => timeline.setTool('select'), c: () => timeline.setTool('razor'),
      n: () => timeline.toggleSnap(), m: actions.addMarker, f: toggleFullscreen, l: () => $('[data-tp=loop]').click(),
      i: () => store.run('set_in_out', { in_point: store.time, out_point: store.project.outPoint }),
      o: () => store.run('set_in_out', { in_point: store.project.inPoint ?? 0, out_point: store.time }),
      '+': () => timeline.setZoom(store.pps * 1.3), '=': () => timeline.setZoom(store.pps * 1.3), '-': () => timeline.setZoom(store.pps / 1.3),
      z: () => { if (e.shiftKey) timeline.zoomFit(); },
      j: () => { preview.pause(); store.setTime(store.time - 2); }, k: () => preview.pause(),
    };
    if (map[k]) { e.preventDefault(); map[k](); }
    else if (single[lower]) { e.preventDefault(); single[lower](); }
  });
}

// ====================================================================== glisser des fichiers dans la fenêtre
function fileDrop() {
  let depth = 0;
  const hint = $('#drop-hint');
  const isFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
  addEventListener('dragenter', (e) => { if (isFiles(e)) { depth++; hint.classList.add('on'); } });
  addEventListener('dragleave', (e) => { if (isFiles(e)) { depth = Math.max(0, depth - 1); if (!depth) hint.classList.remove('on'); } });
  addEventListener('dragover', (e) => { e.preventDefault(); });
  addEventListener('drop', async (e) => {
    e.preventDefault(); depth = 0; hint.classList.remove('on');
    if (!isFiles(e) || e.defaultPrevented && e.target.closest?.('.tl-lanes')) return;
    if (e.target.closest && e.target.closest('.tl-lanes')) return;   // géré par la timeline
    const files = [...e.dataTransfer.files];
    if (!files.length) return;
    toast(`Import de ${files.length} fichier(s)…`);
    const empty = !Object.keys(store.project.clips).length;
    let firstVideo = null;
    for (const f of files) {
      try { const r = await upload(f); const mid = r.mediaIds?.[0]; if (!firstVideo && mid && /^video\//.test(f.type || 'video/')) firstVideo = { mediaId: mid, name: f.name }; }
      catch (err) { toast(`${f.name} : ${err.message}`, 'error'); }
    }
    if (empty && firstVideo && store.media(firstVideo.mediaId)?.kind === 'video') openAutopilot({ source: firstVideo, phase: 'setup' });
  });
}

// ====================================================================== barre d'état / tâches
function renderJobs() {
  const el = $('#sb-jobs');
  const running = Object.values(store.jobs).filter(j => j.status === 'running' || j.status === 'queued');
  el.innerHTML = '';
  if (!running.length) return;
  const j = running.sort((a, b) => b.created - a.created)[0];
  el.append(h('div', { class: 'job-pill' }, h('div', { class: 'spinner', style: { width: '13px', height: '13px', borderWidth: '2px' } }),
    h('span', {}, `${j.label}${running.length > 1 ? ` (+${running.length - 1})` : ''}`),
    h('div', { class: 'job-bar' }, h('i', { style: { width: (j.progress * 100).toFixed(1) + '%' } })),
    h('span', { class: 'dim' }, `${Math.round(j.progress * 100)} %`)));
  el.title = j.message || '';
  el.onclick = (e) => {
    const r = el.getBoundingClientRect();
    showMenu(r.left, r.top - 8 - running.length * 34, running.map(x => ({ label: `${x.label} — ${Math.round(x.progress * 100)} % · Annuler`, icon: 'close', action: () => store.run('cancel_job', { job_id: x.id }) })));
  };
}
function updateTitle() {
  const p = store.project;
  $('#project-title').textContent = p.name;
  $('#dirty-dot').classList.toggle('on', store.dirty);
  $('#sb-project').textContent = `${p.name} · ${p.settings.width}×${p.settings.height} · ${p.settings.fps} i/s · ${Object.keys(p.clips).length} clips`;
  $('#viewer-res').textContent = `${p.settings.width}×${p.settings.height} · ${p.settings.fps} i/s`;
  $('#tc-dur').textContent = fmtTC(store.duration, store.fps);
  $('#stage-empty').hidden = Object.keys(p.clips).length > 0;
  document.title = `${p.name}${store.dirty ? ' •' : ''} — MontageAI Studio`;
}

let mcpTimer;
function onEvent({ event, data }) {
  if (event === 'project') { store.setState(data); return; }
  if (event === 'job') {
    const prev = store.jobs[data.id];
    store.jobs[data.id] = data;
    renderJobs();
    if (data.status === 'error' && prev?.status !== 'error') toast(`${data.label} : ${(data.error || '').split('\n').slice(-2).join(' ')}`, 'error', 9000);
    if (data.status === 'done' && data.kind === 'import' && prev?.status !== 'done') preview.dirty = true;
    if (prev?.status !== data.status && data.status === 'done' && data.kind === 'voix' && panels.tab === 'voice') { panels.voices = null; panels.render(false); }
    store.emit('job', data);
    return;
  }
  if (event === 'toast') return toast(data.message, data.level);
  if (event === 'activity') {
    (window.__activityLog ||= []).push(data); if (window.__activityLog.length > 300) window.__activityLog.shift();
    store.emit('activity', data);
    if (data.source === 'mcp') {
      const ind = $('#sb-mcp');
      ind.classList.add('active'); ind.lastChild.textContent = 'Claude travaille…';
      clearTimeout(mcpTimer);
      mcpTimer = setTimeout(() => { ind.classList.remove('active'); ind.lastChild.textContent = 'MCP prêt'; }, 2500);
    }
    return;
  }
  if (event === 'playhead') { store.setTime(data.time, 'remote'); return; }
  if (event === 'assistant') { store.emit('assistant', data); return; }
  if (event === 'motion') { onMotionEvent(data); return; }
  if (event === 'autopilot') { onAutopilotEvent(data); return; }
  if (event === 'settings') { Object.assign(store.settings, data); D.applyTheme(store.settings); }
}

// ====================================================================== démarrage
async function boot() {
  buildMenubar();
  windowChrome();
  splitters();
  try {
    const [state, catalog, settings, jobs] = await Promise.all([call('get_state'), call('get_catalog'), call('get_settings'), call('list_jobs')]);
    store.catalog = catalog;
    store.settings = settings;
    D.applyTheme(settings);
    for (const j of jobs) store.jobs[j.id] = j;
    preview = new Preview($('#preview'));
    timeline = new Timeline($('#timeline'), actions);
    new Inspector($('#inspector'));
    panels = new Panels($('#rail'), $('#left-panel'), actions);
    transport();
    keyboard();
    fileDrop();
    store.on('project', updateTitle);
    store.on('notify', (m) => toast(m, 'success'));
    store.on('job', onAutopilotJob);
    store.setState(state);
    store.setTime(0);
    renderJobs();
    events(onEvent, (ok) => { if (!ok) $('#sb-mcp').lastChild.textContent = 'Reconnexion…'; else $('#sb-mcp').lastChild.textContent = 'MCP prêt'; });
    const activity = await call('get_activity');
    activity.forEach(a => store.emit('activity', a));
    setTimeout(() => timeline.zoomFit(), 50);
    initAssistant();
    updateBadge();
    showHome(actions);
  } catch (e) {
    console.error(e);
    toast('Erreur de démarrage : ' + e.message, 'error', 15000);
  }
  $('#app').classList.remove('booting');
  setTimeout(() => $('#splash').classList.add('hide'), 350);
}
document.addEventListener('contextmenu', (e) => { if (!e.target.closest('input, textarea')) e.preventDefault(); });
boot();
