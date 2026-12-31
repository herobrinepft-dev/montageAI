// Assistant IA : fenêtre de discussion flottante + suivi en direct des tâches de l'IA
import { store } from './store.js';
import { fileUrl, win } from './api.js';
import { h, icon, toast, fmtDur } from './util.js';

const KIND_ICON = { autopilot: 'wand', motion: 'motion', 'ia-locale': 'cpu', generator: 'sparkle', voix: 'mic', blender: 'blender', export: 'download', montage: 'wand',
  analyse: 'ai', transcription: 'sub', import: 'media', ia: 'ai', thumb: 'image' };
const KIND_LABEL = { autopilot: 'Montage automatique', motion: 'Motion design', 'ia-locale': 'IA locale', generator: 'Génération', voix: 'Voix off', blender: 'Blender', export: 'Export', montage: 'Montage IA',
  analyse: 'Analyse', transcription: 'Transcription', import: 'Import', ia: 'IA', thumb: 'Miniature' };
const OP_LABEL = {
  add_clip: 'Ajout d\'un clip', add_text: 'Ajout d\'un texte', add_color: 'Plan de couleur', set_transition: 'Transition', apply_look: 'Étalonnage',
  add_effect: 'Effet', update_clip: 'Modification du clip', move_clip: 'Déplacement', trim_clip: 'Rognage', split_clip: 'Coupe', delete_clips: 'Suppression',
  ken_burns: 'Ken Burns', close_gaps: 'Fermeture des espaces', clear_timeline: 'Timeline vidée', set_project_settings: 'Format du projet',
  add_music: 'Musique de fond', auto_subtitles: 'Sous-titres', remove_silences: 'Suppression des silences', split_at_scenes: 'Découpe aux plans',
  auto_edit: 'Montage automatique', generate_voiceover: 'Voix off', generate_particles: 'Particules', generate_background: 'Fond animé',
  generate_title3d: 'Titre 3D', blender_render_scene: 'Scène Blender', add_marker: 'Marqueur', get_summary: 'Lecture du projet',
  find_best_moments: 'Recherche des meilleurs passages', get_transcript: 'Lecture de la transcription', smart_reframe: 'Recadrage intelligent',
  enhance_voice: 'Voix claire', add_beat_markers: 'Marqueurs de tempo', motion_video: 'Vidéo motion design', motion_render: 'Animation motion design',
};
const SUGGESTIONS = [
  ['wand', 'Fais un montage dynamique de 30 s avec mes meilleurs plans'],
  ['sub', 'Ajoute des sous-titres style réseaux sociaux'],
  ['mic', 'Ajoute une voix off d\'introduction avec la voix de Nora'],
  ['blender', 'Crée un titre 3D doré « MON FILM » avec Blender au début'],
  ['fit', 'Recadre le projet en vertical pour TikTok'],
  ['info', 'Résume ce que contient mon projet'],
];

const state = { turns: [], open: false, min: false, tab: 'chat', mode: 'apply', running: null, unseen: 0 };
let root, bodyEl, tabsEl, inputEl, raf = 0;

export function initAssistant() {
  root = h('div', { id: 'assistant', class: 'assistant hidden' });
  const saved = JSON.parse(localStorage.assistantBox || 'null');
  if (saved) Object.assign(root.style, { left: saved.left, top: saved.top, width: saved.width, height: saved.height });
  const head = h('div', { class: 'as-head' },
    h('div', { class: 'as-avatar', html: icon('ai') }),
    h('div', { class: 'as-title' }, h('b', {}, 'Assistant IA'), h('span', { class: 'as-engine', id: 'as-engine' }, '')),
    h('button', { class: 'icon-btn', title: 'Nouvelle conversation', html: icon('plus'), onclick: newChat }),
    h('button', { class: 'icon-btn', title: 'Réduire', html: '<svg viewBox="0 0 24 24"><path d="M5 12h14"/></svg>', onclick: () => setMin(true) }),
    h('button', { class: 'icon-btn', title: 'Fermer (Ctrl+J)', html: icon('close'), onclick: () => toggleAssistant(false) }));
  tabsEl = h('div', { class: 'as-tabs' });
  bodyEl = h('div', { class: 'as-body' });
  const foot = h('div', { class: 'as-foot' });
  inputEl = h('textarea', { rows: 1, placeholder: 'Demandez un montage, une génération, une question…  (Entrée pour envoyer)' });
  inputEl.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
  inputEl.addEventListener('input', autosize);
  const modeEl = h('div', { class: 'as-mode' });
  const drawMode = () => {
    modeEl.innerHTML = '';
    for (const [k, l, tip] of [['apply', 'Exécuter', 'L\'IA réalise directement les actions'], ['propose', 'Proposer', 'L\'IA propose un plan à valider']])
      modeEl.append(h('button', { class: state.mode === k ? 'on' : '', title: tip, onclick: () => { state.mode = k; drawMode(); } }, l));
  };
  drawMode();
  const sendBtn = h('button', { class: 'as-send', id: 'as-send', title: 'Envoyer', html: icon('play'), onclick: () => state.running ? cancel() : send() });
  foot.append(h('div', { class: 'as-input' }, inputEl, sendBtn), h('div', { class: 'row', style: { justifyContent: 'space-between', marginTop: '6px' } }, modeEl, h('span', { class: 'dim', style: { fontSize: '10.5px' } }, 'Toutes les actions sont annulables (Ctrl+Z)')));
  const grip = h('div', { class: 'as-grip' });
  root.append(head, tabsEl, bodyEl, foot, grip);
  const pill = h('button', { id: 'assistant-pill', class: 'assistant-pill hidden', onclick: () => setMin(false) }, h('span', { class: 'as-avatar sm', html: icon('ai') }), h('span', { id: 'pill-text' }, 'Assistant IA'));
  document.body.append(root, pill);
  dragify(head);
  resizify(grip);
  drawTabs();
  render();
  setInterval(() => { if (state.open && (state.running || runningJobs().length)) schedule(); }, 500);
  store.on('assistant', onEvent);
  store.on('job', onJob);
}

export function toggleAssistant(force) {
  state.open = force ?? !state.open;
  root.classList.toggle('hidden', !state.open);
  if (state.open) { setMin(false); state.unseen = 0; updateBadge(); setTimeout(() => inputEl.focus(), 50); render(); }
  else document.getElementById('assistant-pill').classList.add('hidden');
  updateEngine();
}
export function askAssistant(text, mode) {
  toggleAssistant(true);
  if (mode) state.mode = mode;
  inputEl.value = text;
  send();
}
function setMin(min) {
  state.min = min;
  root.classList.toggle('hidden', min || !state.open);
  document.getElementById('assistant-pill').classList.toggle('hidden', !min);
}
function autosize() { inputEl.style.height = 'auto'; inputEl.style.height = Math.min(140, inputEl.scrollHeight) + 'px'; }
function updateEngine() {
  const s = store.settings || {};
  const el = document.getElementById('as-engine');
  if (el) el.textContent = s.ai_engine === 'llamacpp' ? `llama.cpp${s.llamacpp_model ? ' · ' + s.llamacpp_model : ''}` : `Ollama${s.ollama_model ? ' · ' + s.ollama_model : ''}`;
}

// ------------------------------------------------------------------ envoi
async function send() {
  const text = inputEl.value.trim();
  if (!text || state.running) return;
  inputEl.value = ''; autosize();
  state.tab = 'chat'; drawTabs();
  try { await store.run('ai_chat', { message: text, apply: state.mode === 'apply' }); }
  catch { /* toast déjà affiché */ }
}
async function cancel() {
  if (!state.running) return;
  await store.run('cancel_job', { job_id: state.running }).catch(() => {});
  toast('Arrêt demandé : l\'IA s\'arrête après l\'action en cours.', 'warning');
}
async function newChat() {
  if (state.running) return toast('Attendez la fin de la tâche en cours ou arrêtez-la.', 'warning');
  await store.run('ai_reset_chat').catch(() => {});
  state.turns = []; render();
}

// ------------------------------------------------------------------ événements
function newTurn(id, message = '', apply = true) {
  const t = { id, message, apply, status: 'running', steps: [], started: Date.now(), thinking: null, proposed: null };
  state.turns.push(t);
  state.running = id;
  return t;
}
function turnOf(id) {
  if (!id) return state.turns[state.turns.length - 1];
  return state.turns.find(t => t.id === id) || newTurn(id);   // tolère un ordre d'arrivée inattendu
}
function onEvent(ev) {
  if (ev.type === 'user') {
    const id = ev.turn || ev.jobId;
    const t = state.turns.find(x => x.id === id) || newTurn(id);
    t.message = ev.message; t.apply = ev.apply !== false;
    if (!state.open) { state.unseen++; updateBadge(); }
  } else {
    const t = turnOf(ev.turn); if (!t) return;
    if (ev.type === 'thinking') t.thinking = { step: ev.step, since: Date.now() };
    else if (ev.type === 'step') {
      t.thinking = null;
      let st = t.steps.find(s => s.step === ev.step);
      if (!st) { st = { step: ev.step, message: '', actions: [] }; t.steps.push(st); }
      st.message = ev.message;
      if (ev.actions?.length) st.actions = ev.actions.map(a => ({ op: a.op, args: a.args, status: t.apply || ['get_summary', 'find_best_moments', 'get_transcript'].includes(a.op) ? 'pending' : 'proposed', jobs: [] }));
    } else if (ev.type === 'action') {
      const st = t.steps.find(s => s.step === ev.step); const a = st?.actions[ev.index];
      if (a) {
        a.status = ev.status === 'running' ? 'running' : ev.status;
        if (ev.status === 'running') { a.t = ev.t; state.runningAction = a; }
        else { a.seconds = ev.seconds; a.result = ev.result; a.error = ev.error; if (state.runningAction === a) state.runningAction = null; }
      }
    } else if (ev.type === 'results') {
      const st = t.steps.find(s => s.step === ev.step);
      (ev.results || []).forEach((r, i) => { const a = st?.actions[i]; if (a && a.status !== 'ok' && a.status !== 'error') { a.status = r.ok ? 'ok' : 'error'; a.error = r.error; } });
    }
  }
  schedule();
}
function onJob(job) {
  // rattache les tâches lancées pendant une action de l'IA (génération, voix, rendu…)
  const ra = state.runningAction;
  if (ra && job.kind !== 'ia-locale' && job.kind !== 'thumb' && job.created >= (ra.t || 0) - 1 && !ra.jobs.includes(job.id)) ra.jobs.push(job.id);
  if (job.kind === 'ia-locale' && ['done', 'error', 'cancelled'].includes(job.status)) {
    const t = state.turns.find(x => x.id === job.id);
    if (t && t.status === 'running') {
      t.status = job.status; t.thinking = null; t.ended = Date.now();
      if (job.status === 'error') t.error = job.error;
      if (job.result && typeof job.result === 'object') { t.final = job.result.message; if (job.result.proposed?.length) t.proposed = job.result.proposed; }
      for (const st of t.steps) for (const a of st.actions) if (a.status === 'running' || (a.status === 'pending' && job.status !== 'done')) a.status = job.status === 'done' ? 'ok' : 'cancelled';
      if (state.running === job.id) state.running = null;
      if (!state.open) { state.unseen++; updateBadge(); toast(job.status === 'done' ? 'L\'assistant IA a terminé.' : 'L\'assistant IA s\'est arrêté.', job.status === 'done' ? 'success' : 'warning'); }
    }
  }
  updateBadge();
  schedule();
}
function runningJobs() { return Object.values(store.jobs).filter(j => j.status === 'running' || j.status === 'queued'); }
export function updateBadge() {
  const n = runningJobs().filter(j => j.kind !== 'thumb').length;
  const b = document.getElementById('as-badge');
  if (b) { b.textContent = n || (state.unseen ? '•' : ''); b.classList.toggle('on', !!(n || state.unseen)); b.classList.toggle('busy', !!n); }
  const pt = document.getElementById('pill-text');
  if (pt) pt.textContent = state.running ? 'L\'IA travaille…' : n ? `${n} tâche(s) en cours` : 'Assistant IA';
  document.getElementById('assistant-pill')?.classList.toggle('busy', !!(state.running || n));
}

// ------------------------------------------------------------------ rendu
function schedule() { if (!raf) raf = requestAnimationFrame(() => { raf = 0; render(); }); }
function drawTabs() {
  tabsEl.innerHTML = '';
  const n = runningJobs().filter(j => j.kind !== 'thumb').length;
  for (const [k, l] of [['chat', 'Discussion'], ['activity', `Activité${n ? ` <i class="as-count">${n}</i>` : ''}`]])
    tabsEl.append(h('button', { class: state.tab === k ? 'on' : '', html: l, onclick: () => { state.tab = k; drawTabs(); render(); } }));
}
function render() {
  if (!root) return;
  drawTabs();
  const send = document.getElementById('as-send');
  if (send) { send.innerHTML = state.running ? '<svg viewBox="0 0 24 24"><rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/></svg>' : icon('play'); send.classList.toggle('stop', !!state.running); send.title = state.running ? 'Arrêter' : 'Envoyer'; }
  if (!state.open || state.min) return;
  const atBottom = bodyEl.scrollHeight - bodyEl.scrollTop - bodyEl.clientHeight < 60;
  bodyEl.innerHTML = '';
  if (state.tab === 'chat') renderChat(); else renderActivity();
  if (atBottom || state.tab === 'chat') bodyEl.scrollTop = bodyEl.scrollHeight;
}

function renderChat() {
  if (!state.turns.length) {
    bodyEl.append(h('div', { class: 'as-empty' },
      h('div', { class: 'as-hero', html: icon('ai') }),
      h('h3', {}, 'Que voulez-vous créer ?'),
      h('p', {}, 'Je peux monter vos vidéos, générer des voix off, des scènes 3D Blender, des sous-titres, et répondre à vos questions sur le projet.'),
      h('div', { class: 'as-sugg' }, ...SUGGESTIONS.map(([ic, t]) => h('button', { onclick: () => { inputEl.value = t; send(); }, html: `${icon(ic)}<span>${t}</span>` })))));
    return;
  }
  for (const t of state.turns) {
    if (t.message) bodyEl.append(h('div', { class: 'msg user' }, h('div', { class: 'bubble-u' }, t.message)));
    const card = h('div', { class: `msg ai ${t.status}` });
    const head = h('div', { class: 'ai-head' }, h('span', { class: 'as-avatar sm', html: icon('ai') }),
      h('b', {}, 'Assistant'),
      h('span', { class: 'dim' }, t.status === 'running' ? `· ${elapsed(t.started)}` : t.ended ? `· ${((t.ended - t.started) / 1000).toFixed(1)} s` : ''),
      !t.apply ? h('span', { class: 'chip' }, 'Proposition') : null);
    card.append(head);
    t.steps.forEach((st) => {
      if (st.message) card.append(h('div', { class: 'ai-text' }, st.message));
      if (st.actions.length) {
        const list = h('div', { class: 'ai-actions' });
        for (const a of st.actions) list.append(actionRow(a));
        card.append(list);
      }
    });
    if (t.thinking) card.append(h('div', { class: 'ai-thinking' }, h('span', { class: 'dots' }, h('i'), h('i'), h('i')),
      `${t.thinking.step > 1 ? 'Analyse des résultats' : 'Réflexion'}… ${elapsed(t.thinking.since)}`));
    if (t.status === 'running' && !t.thinking && !t.steps.length) card.append(h('div', { class: 'ai-thinking' }, h('span', { class: 'dots' }, h('i'), h('i'), h('i')), 'Connexion à l\'IA…'));
    if (t.error) card.append(h('div', { class: 'ai-error' }, t.error.split('\n').slice(-2).join(' ')));
    if (t.status === 'cancelled') card.append(h('div', { class: 'ai-error' }, 'Arrêté.'));
    if (t.proposed?.length) {
      card.append(h('div', { class: 'row gap', style: { marginTop: '8px' } },
        h('button', { class: 'btn small primary', onclick: async (e) => {
          e.target.disabled = true;
          const r = await store.run('ai_apply_plan', { actions: t.proposed });
          const ok = r.results.filter(x => x.ok).length;
          toast(`${ok}/${r.results.length} actions appliquées`, ok === r.results.length ? 'success' : 'warning');
          t.proposed = null; t.applied = `${ok}/${r.results.length} actions appliquées`; render();
        } }, `Appliquer le plan (${t.proposed.length} actions)`),
        h('button', { class: 'btn small', onclick: () => { t.proposed = null; render(); } }, 'Ignorer')));
    }
    if (t.applied) card.append(h('div', { class: 'dim', style: { marginTop: '6px', fontSize: '11px' } }, '✓ ' + t.applied));
    bodyEl.append(card);
  }
}

function actionRow(a) {
  const st = a.status;
  const ico = st === 'running' ? '<span class="spin-sm"></span>' : st === 'ok' ? '✓' : st === 'error' ? '✗' : st === 'proposed' ? '◇' : st === 'cancelled' ? '–' : '○';
  const row = h('div', { class: `ai-act ${st}`, title: JSON.stringify(a.args || {}, null, 1) },
    h('span', { class: 'ai-act-ico', html: ico }),
    h('span', { class: 'ai-act-name' }, OP_LABEL[a.op] || a.op),
    h('span', { class: 'ai-act-args' }, brief(a)),
    a.seconds != null ? h('span', { class: 'dim ai-act-time' }, `${a.seconds}s`) : st === 'running' && a.t ? h('span', { class: 'dim ai-act-time' }, elapsed(a.t * 1000)) : null);
  const wrap = h('div', {}, row);
  if (a.error) wrap.append(h('div', { class: 'ai-act-err' }, a.error));
  for (const jid of a.jobs || []) { const j = store.jobs[jid]; if (j) wrap.append(jobMini(j)); }
  return wrap;
}
function brief(a) {
  const x = a.args || {};
  const v = x.content || x.text || x.type || x.look || x.effect || x.style || x.prompt || x.media_id || x.clip_id || (x.scene && (x.scene.name || 'scène')) || '';
  const s = typeof v === 'string' ? v : JSON.stringify(v);
  return s.length > 46 ? s.slice(0, 44) + '…' : s;
}
function jobMini(j) {
  const pct = Math.round((j.progress || 0) * 100);
  return h('div', { class: `job-mini ${j.status}` },
    h('div', { class: 'row gap' }, h('span', { html: icon(KIND_ICON[j.kind] || 'sparkle') }), h('span', { class: 'grow' }, j.label), h('b', {}, j.status === 'done' ? '✓' : j.status === 'error' ? '✗' : `${pct} %`)),
    j.status === 'running' || j.status === 'queued' ? h('div', { class: 'job-bar' }, h('i', { style: { width: pct + '%' } })) : null,
    j.message && j.status === 'running' ? h('div', { class: 'dim', style: { fontSize: '10.5px' } }, j.message) : null);
}

function renderActivity() {
  const all = Object.values(store.jobs).filter(j => j.kind !== 'thumb').sort((a, b) => {
    const ra = a.status === 'running' || a.status === 'queued', rb = b.status === 'running' || b.status === 'queued';
    return ra !== rb ? (ra ? -1 : 1) : b.created - a.created;
  }).slice(0, 40);
  if (!all.length) { bodyEl.append(h('div', { class: 'as-empty' }, h('div', { class: 'as-hero', html: icon('sparkle') }), h('h3', {}, 'Aucune tâche'), h('p', {}, 'Les générations, rendus, analyses et actions de l\'IA apparaîtront ici en direct.'))); return; }
  const running = all.filter(j => j.status === 'running' || j.status === 'queued');
  if (running.length) bodyEl.append(h('div', { class: 'act-sec' }, `En cours (${running.length})`));
  let shownDone = false;
  for (const j of all) {
    const isRun = j.status === 'running' || j.status === 'queued';
    if (!isRun && !shownDone) { bodyEl.append(h('div', { class: 'act-sec' }, 'Terminées')); shownDone = true; }
    const pct = Math.round((j.progress || 0) * 100);
    const dur = j.finished ? j.finished - j.created : Date.now() / 1000 - j.created;
    const card = h('div', { class: `act-card ${j.status}` },
      h('div', { class: 'act-ico', html: icon(KIND_ICON[j.kind] || 'sparkle') }),
      h('div', { class: 'grow', style: { minWidth: 0 } },
        h('div', { class: 'row gap' }, h('b', { class: 'grow ellip' }, j.label), h('span', { class: `act-status ${j.status}` }, statusLabel(j))),
        h('div', { class: 'dim ellip', style: { fontSize: '11px' } }, `${KIND_LABEL[j.kind] || j.kind} · ${fmtDur(dur)}${j.message && isRun ? ' · ' + j.message : ''}`),
        isRun ? h('div', { class: 'job-bar', style: { width: '100%', marginTop: '6px' } }, h('i', { style: { width: Math.max(3, pct) + '%' } })) : null,
        j.status === 'error' ? h('div', { class: 'ai-act-err' }, (j.error || '').split('\n').slice(-2).join(' ')) : null,
        jobResult(j)),
      isRun ? h('button', { class: 'icon-btn', title: 'Annuler', html: icon('close'), onclick: () => store.run('cancel_job', { job_id: j.id }) }) : null);
    bodyEl.append(card);
  }
  const log = (window.__activityLog || []).slice(-25).reverse();
  if (log.length) {
    bodyEl.append(h('div', { class: 'act-sec' }, 'Journal'));
    for (const a of log) bodyEl.append(h('div', { class: `log-line ${a.level}` }, h('time', {}, new Date(a.t * 1000).toLocaleTimeString()), h('span', { class: `src ${a.source}` }, a.source), a.message));
  }
}
function statusLabel(j) { return { running: `${Math.round(j.progress * 100)} %`, queued: 'en attente', done: 'terminé', error: 'erreur', cancelled: 'annulé' }[j.status] || j.status; }
function jobResult(j) {
  const r = j.result;
  if (j.status !== 'done' || !r) return null;
  if (typeof r === 'string' && /\.(mp4|mov|webm|mkv|gif|mp3|wav)$/i.test(r))
    return h('div', { class: 'row gap', style: { marginTop: '6px' } }, h('button', { class: 'btn small', onclick: () => win.dialog('reveal', { path: r }) }, 'Afficher le fichier'));
  if (typeof r === 'object') {
    const btns = [];
    if (r.clipId) btns.push(h('button', { class: 'btn small', onclick: () => { store.select(r.clipId); const c = store.clip(r.clipId); if (c) store.setTime(c.start); } }, 'Voir dans la timeline'));
    if (r.path && /\.(wav|mp3|m4a)$/i.test(r.path)) btns.push(h('button', { class: 'btn small', onclick: () => new Audio(fileUrl(r.path)).play() }, 'Écouter'));
    const txt = r.message || (r.clips != null ? `${r.clips} plan(s)` : r.captions != null ? `${r.captions} sous-titres` : r.duration != null ? `${r.duration} s` : '');
    return h('div', {}, txt ? h('div', { class: 'dim', style: { fontSize: '11px', marginTop: '4px' } }, String(txt).slice(0, 160)) : null, btns.length ? h('div', { class: 'row gap', style: { marginTop: '6px' } }, ...btns) : null);
  }
  return null;
}
function elapsed(since) { return `${Math.max(0, (Date.now() - since) / 1000).toFixed(0)} s`; }

// ------------------------------------------------------------------ déplacement / taille
function persist() { localStorage.assistantBox = JSON.stringify({ left: root.style.left, top: root.style.top, width: root.style.width, height: root.style.height }); }
function dragify(handle) {
  handle.addEventListener('pointerdown', (e) => {
    if (e.target.closest('button')) return;
    e.preventDefault();
    const r = root.getBoundingClientRect(), sx = e.clientX, sy = e.clientY;
    root.classList.add('moving');
    const move = (ev) => {
      root.style.left = Math.max(0, Math.min(innerWidth - 120, r.left + ev.clientX - sx)) + 'px';
      root.style.top = Math.max(42, Math.min(innerHeight - 60, r.top + ev.clientY - sy)) + 'px';
      root.style.right = 'auto'; root.style.bottom = 'auto';
    };
    const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); root.classList.remove('moving'); persist(); };
    addEventListener('pointermove', move); addEventListener('pointerup', up);
  });
}
function resizify(grip) {
  grip.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    const r = root.getBoundingClientRect(), sx = e.clientX, sy = e.clientY;
    const move = (ev) => {
      root.style.left = r.left + 'px'; root.style.top = r.top + 'px'; root.style.right = 'auto'; root.style.bottom = 'auto';
      root.style.width = Math.max(340, r.width + ev.clientX - sx) + 'px';
      root.style.height = Math.max(380, r.height + ev.clientY - sy) + 'px';
    };
    const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); persist(); };
    addEventListener('pointermove', move); addEventListener('pointerup', up);
  });
}
