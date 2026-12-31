// Panneaux : Voix off, IA locale (Ollama / llama.cpp), Blender
import { store } from './store.js';
import { fileUrl, win } from './api.js';
import { h, icon, toast, rangeFill, fmtDur, showMenu } from './util.js';

const FLAGS = { fr: '🇫🇷', en: '🇬🇧', es: '🇪🇸', de: '🇩🇪', it: '🇮🇹', pt: '🇵🇹', ja: '🇯🇵', zh: '🇨🇳', ar: '🇸🇦' };
let audioEl = null;
function play(path, btn) {
  if (audioEl) { audioEl.pause(); document.querySelectorAll('.vplay.on').forEach(b => b.classList.remove('on')); if (audioEl.dataset.p === path) { audioEl = null; return; } }
  audioEl = new Audio(fileUrl(path)); audioEl.dataset.p = path;
  btn?.classList.add('on');
  audioEl.onended = () => { btn?.classList.remove('on'); audioEl = null; };
  audioEl.play().catch(e => toast(e.message, 'error'));
}
const field = (label, ...ctl) => h('div', { class: 'field' }, h('label', {}, label), h('div', { class: 'ctl' }, ...ctl));
const stop = (el) => { el.addEventListener('keydown', e => e.stopPropagation()); return el; };

// ===================================================================== VOIX OFF
export async function voicePanel(P, wrap) {
  wrap.append(h('div', { class: 'panel-head' }, h('h3', { html: `${icon('mic')} Voix off` }),
    h('button', { class: 'icon-btn', title: 'Rafraîchir', html: icon('refresh'), onclick: () => { P.voices = null; P.render(false); } })));
  const body = h('div', { class: 'panel-body' });
  wrap.append(body);
  if (!P.voices) {
    body.append(h('div', { class: 'row gap' }, h('div', { class: 'spinner' }), 'Détection des voix…'));
    try { P.voices = await store.run('list_voices'); } catch { return; }
    if (P.tab === 'voice') P.render(false);
    return;
  }
  const inv = P.voices;
  const st = P.voiceState ||= { text: '', voice: inv.default || inv.profiles.find(p => p.language === 'fr')?.id || inv.profiles[0]?.id || '', instruct: '', language: '' };
  // moteur
  const eng = h('div', { class: 'card', style: { marginBottom: '10px' } },
    h('div', { class: 'row gap' },
      h('span', { class: 'chip', style: { background: inv.engineRunning ? 'color-mix(in srgb,#2fd17d 25%,transparent)' : 'var(--bg3)', color: inv.engineRunning ? '#2fd17d' : 'var(--muted)' } }, inv.engineRunning ? '● Moteur actif' : '○ Moteur arrêté'),
      h('b', { class: 'grow' }, inv.engine ? `${inv.engine.name} ${inv.engine.version || ''}` : 'Aucun moteur'),
      !inv.engineRunning && inv.engine ? h('button', { class: 'btn small', onclick: async (e) => { e.target.disabled = true; e.target.textContent = 'Démarrage…'; try { await store.run('start_voice_engine'); toast('Moteur de voix démarré', 'success'); } finally { P.voices = null; P.render(false); } } }, 'Démarrer') : null),
    h('div', { class: 'ctx-hint', title: inv.dir }, `Dossier : ${inv.dir}`),
    inv.engineInfo ? h('div', { class: 'ctx-hint' }, `Calcul : ${inv.engineInfo.gpu_available ? 'GPU ' + (inv.engineInfo.gpu_type || '') : 'processeur'} · modèle ${inv.engineInfo.model_loaded ? 'chargé' : 'chargé à la 1ʳᵉ génération'}`) : null,
    !inv.exists ? h('div', { class: 'ctx-hint', style: { color: '#ff6b70' } }, 'Dossier introuvable : réglez-le dans Paramètres.') : null);
  body.append(eng);

  body.append(h('div', { class: 'section-title' }, `Voix disponibles (${inv.profiles.length})`));
  const grid = h('div', { class: 'voice-grid' });
  for (const v of inv.profiles) {
    const sample = v.samples[0];
    const pb = h('button', { class: 'icon-btn vplay', title: 'Pré-écouter', html: icon('play'), onclick: (e) => { e.stopPropagation(); sample ? play(sample.path, pb) : toast('Pas d\'échantillon', 'warning'); } });
    grid.append(h('div', { class: `voice-card ${st.voice === v.id ? 'sel' : ''}`, title: sample?.text || '', onclick: () => { st.voice = v.id; P.render(false); } },
      h('div', { class: 'vavatar', style: { background: v.gender === 'female' ? 'linear-gradient(135deg,#ff6b9d,#ffb38a)' : 'linear-gradient(135deg,#4f7cff,#7c5cff)' } }, v.name[0]),
      h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', {}, v.name, inv.default === v.id ? ' ★' : ''), h('div', { class: 'dim', style: { fontSize: '11px' } }, `${FLAGS[v.language] || ''} ${v.language} · ${v.gender === 'female' ? 'féminine' : v.gender === 'male' ? 'masculine' : 'voix'} · ${v.type === 'cloned' ? 'clonée' : v.type || ''}`)),
      pb));
  }
  if (inv.sapi?.length) for (const s of inv.sapi) {
    const id = 'sapi:' + s.name;
    grid.append(h('div', { class: `voice-card ${st.voice === id ? 'sel' : ''}`, onclick: () => { st.voice = id; P.render(false); } },
      h('div', { class: 'vavatar', style: { background: 'var(--bg4)' } }, 'W'),
      h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', {}, s.name.replace('Microsoft ', '').replace(' Desktop', '')), h('div', { class: 'dim', style: { fontSize: '11px' } }, 'Windows · hors ligne'))));
  }
  body.append(grid);

  body.append(h('div', { class: 'section-title' }, 'Texte de la voix off'));
  const ta = stop(h('textarea', { rows: 5, style: { width: '100%' }, placeholder: 'Écrivez le texte à dire…\n\nSéparez les paragraphes par une ligne vide pour créer une narration en plusieurs répliques.' }, st.text));
  ta.oninput = () => { st.text = ta.value; };
  body.append(ta);
  const instr = stop(h('input', { type: 'text', value: st.instruct, placeholder: 'ex. ton enthousiaste, calme, chuchoté…', oninput: (e) => st.instruct = e.target.value }));
  body.append(field('Style', instr));
  body.append(field('Langue', h('select', { onchange: (e) => st.language = e.target.value },
    ...[['', 'Langue de la voix'], ['fr', 'Français'], ['en', 'Anglais'], ['es', 'Espagnol'], ['de', 'Allemand'], ['it', 'Italien'], ['pt', 'Portugais'], ['ja', 'Japonais'], ['zh', 'Chinois']].map(([v, l]) => h('option', { value: v, selected: st.language === v }, l)))));
  const prof = inv.profiles.find(p => p.id === st.voice);
  body.append(h('div', { class: 'row gap', style: { marginTop: '10px' } },
    h('button', { class: 'btn grad grow', html: `${icon('mic')} Générer avec ${prof ? prof.name : st.voice.startsWith('sapi:') ? 'la voix Windows' : '…'}`, onclick: async () => {
      if (!st.text.trim()) return toast('Écrivez un texte.', 'warning');
      const multi = st.text.split(/\n\s*\n/).filter(s => s.trim()).length > 1 && !st.voice.startsWith('sapi:');
      if (multi) await store.run('voiceover_script', { script: st.text, voice: st.voice, start: store.time, language: st.language || undefined });
      else await store.run('generate_voiceover', { text: st.text, voice: st.voice, start: store.time, language: st.language || undefined, instruct: st.instruct || undefined });
      toast('Génération de la voix off lancée (à la tête de lecture)…');
    } }),
    prof ? h('button', { class: 'btn', title: 'Voix par défaut (aussi pour l\'IA)', html: icon('check'), onclick: async () => { await store.run('set_default_voice', { voice: prof.id }); P.voices = null; P.render(false); } }) : null));
  body.append(h('div', { class: 'ctx-hint' }, 'La voix off est placée sur la piste « Voix off » ; la musique est automatiquement atténuée pendant la parole (ducking) quand elle est ajoutée par l\'IA.'));

  if (inv.generations.length) {
    body.append(h('div', { class: 'section-title' }, `Voix off déjà générées (${inv.generations.length})`));
    const list = h('div', { class: 'moments' });
    for (const g of inv.generations.slice(0, 60)) {
      const pb = h('button', { class: 'icon-btn vplay', html: icon('play'), onclick: () => play(g.path, pb) });
      list.append(h('div', { class: 'moment', style: { padding: '6px 8px' } }, pb,
        h('div', { class: 'grow', style: { minWidth: 0 } }, h('div', { style: { whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }, title: g.text }, g.text), h('div', { class: 'dim', style: { fontSize: '11px' } }, `${g.voice || '?'} · ${fmtDur(g.duration || 0)}`)),
        h('button', { class: 'btn small', onclick: () => store.run('use_voice_file', { path: g.path, start: store.time }).then(() => toast('Ajoutée', 'success', 1200)) }, 'Ajouter')));
    }
    body.append(list);
  }
}

// ===================================================================== IA LOCALE
export async function localAiPanel(P, wrap) {
  const s = store.settings;
  wrap.append(h('div', { class: 'panel-head' }, h('h3', { html: `${icon('cpu')} IA locale` }),
    h('span', { class: 'chip' }, s.ai_engine === 'llamacpp' ? 'llama.cpp' : 'Ollama')));
  const body = h('div', { class: 'panel-body' });
  wrap.append(body);
  const tabs = h('div', { class: 'gen-tabs' });
  P.aiTab ||= 'chat';
  for (const [k, l] of [['chat', 'Assistant'], ['ollama', 'Ollama'], ['llamacpp', 'llama.cpp'], ['params', 'Paramètres']])
    tabs.append(h('button', { class: P.aiTab === k ? 'active' : '', onclick: () => { P.aiTab = k; P.render(false); } }, l));
  body.append(tabs);
  if (P.aiTab === 'chat') return aiChat(P, body);
  if (P.aiTab === 'params') return aiParams(P, body);
  return aiServer(P, body, P.aiTab);
}

const saveSettings = async (vals) => { const d = await store.run('update_settings', { values: vals }); Object.assign(store.settings, d); };

function aiServer(P, body, engine) {
  const s = store.settings;
  const isO = engine === 'ollama';
  const st = P['srv_' + engine] ||= { url: isO ? s.ollama_url : s.llamacpp_url, model: isO ? s.ollama_model : s.llamacpp_model, key: s.llamacpp_api_key || '', models: null, test: null };
  const active = s.ai_engine === engine;
  body.append(h('div', { class: 'card', style: { marginBottom: '10px' } },
    h('div', { class: 'row gap' }, h('b', { class: 'grow' }, isO ? 'Ollama (local)' : 'Serveur llama.cpp'),
      active ? h('span', { class: 'chip sel' }, 'Moteur actif') : h('button', { class: 'btn small primary', onclick: async () => { await saveSettings({ ai_engine: engine }); toast(`${isO ? 'Ollama' : 'llama.cpp'} est maintenant le moteur d'IA de MontageAI`, 'success'); P.render(false); } }, 'Utiliser comme moteur')),
    h('div', { class: 'ctx-hint' }, isO ? 'Ollama est démarré automatiquement s\'il est installé. Modèles conseillés : qwen2.5:7b/14b, llama3.1:8b, mistral-nemo ; vision : qwen2.5vl, gemma3, llava.'
      : 'Lancez par exemple : llama-server -m modele.gguf --port 8080 --jinja (ajoutez --mmproj pour la vision). Tout serveur compatible OpenAI fonctionne.')));
  const url = stop(h('input', { type: 'text', value: st.url, oninput: (e) => st.url = e.target.value }));
  body.append(field('URL du serveur', url));
  const modelSel = st.models?.length
    ? h('select', { onchange: (e) => st.model = e.target.value }, h('option', { value: '' }, isO ? 'Premier modèle installé' : 'Modèle chargé par le serveur'), ...st.models.map(m => h('option', { value: m.name, selected: st.model === m.name }, m.name + (m.params ? ` (${m.params})` : ''))))
    : stop(h('input', { type: 'text', value: st.model || '', placeholder: isO ? 'ex. qwen2.5:7b' : 'facultatif', oninput: (e) => st.model = e.target.value }));
  body.append(field('Modèle', modelSel, h('button', { class: 'icon-btn', title: 'Lister les modèles du serveur', html: icon('refresh'), onclick: async () => {
    try { st.models = await store.run('ai_list_models', { engine, url: st.url, api_key: st.key || undefined }); toast(`${st.models.length} modèle(s)`, 'success', 1500); } catch {} P.render(false);
  } })));
  if (!isO) body.append(field('Clé API', stop(h('input', { type: 'password', value: st.key, placeholder: 'facultative (--api-key)', oninput: (e) => st.key = e.target.value }))));
  if (isO) {
    const tg = h('div', { class: `toggle ${s.ollama_autostart ? 'on' : ''}` });
    body.append(field('Démarrage auto', h('label', { class: 'check', onclick: () => { tg.classList.toggle('on'); saveSettings({ ollama_autostart: tg.classList.contains('on') }); } }, tg, h('span', { class: 'dim' }, 'lancer « ollama serve » si besoin'))));
  }
  const result = h('div');
  const renderTest = () => {
    result.innerHTML = '';
    if (!st.test) return;
    const t = st.test;
    result.append(h('div', { class: 'card', style: { marginTop: '10px', borderColor: t.ok ? '#2fd17d' : '#e5484d' } },
      h('b', { style: { color: t.ok ? '#2fd17d' : '#ff6b70' } }, t.ok ? '✓ Connexion réussie — modèle opérationnel' : '✗ Échec de la connexion'),
      t.ok ? h('div', { class: 'ctx-hint' }, `${t.engine}${t.version ? ' ' + t.version : ''} · modèle ${t.model} · réponse « ${t.reply} » en ${t.latency} s`) : h('div', { class: 'ctx-hint' }, t.error),
      t.ok && t.models?.length ? h('div', { class: 'ctx-hint' }, `Modèles : ${t.models.join(', ')}`) : null,
      t.ok && t.ctx ? h('div', { class: 'ctx-hint' }, `Contexte serveur : ${t.ctx} jetons`) : null));
  };
  renderTest();
  body.append(h('div', { class: 'row gap', style: { marginTop: '12px' } },
    h('button', { class: 'btn grow', onclick: async (e) => {
      const b = e.currentTarget; b.disabled = true; b.innerHTML = '<div class="spinner" style="width:14px;height:14px;border-width:2px"></div> Test en cours…';
      try { st.test = await store.run('ai_test_connection', { engine, url: st.url, model: st.model || undefined, api_key: isO ? undefined : st.key }); } catch (err) { st.test = { ok: false, error: err.message }; }
      b.disabled = false; b.textContent = 'Tester la connexion'; renderTest();
    } }, 'Tester la connexion'),
    h('button', { class: 'btn primary grow', onclick: async () => {
      await saveSettings(isO ? { ollama_url: st.url, ollama_model: st.model } : { llamacpp_url: st.url, llamacpp_model: st.model, llamacpp_api_key: st.key });
      toast('Configuration enregistrée', 'success');
    } }, 'Enregistrer')), result);
}

function aiParams(P, body) {
  const s = store.settings;
  const num = (key, label, min, max, step) => {
    const r = rangeFill(h('input', { type: 'range', min, max, step, value: s[key] }));
    const n = stop(h('input', { type: 'number', min, max, step, value: s[key] }));
    r.oninput = () => n.value = r.value;
    r.onchange = () => saveSettings({ [key]: +r.value });
    n.onchange = () => { r.value = n.value; r.dispatchEvent(new Event('input')); saveSettings({ [key]: +n.value }); };
    return field(label, r, n);
  };
  body.append(num('llm_temperature', 'Température', 0, 1.5, 0.05), num('llm_ctx', 'Contexte (jetons)', 2048, 131072, 1024),
    num('llm_max_tokens', 'Réponse max', 256, 16384, 256), num('llm_timeout', 'Délai max (s)', 30, 1800, 10));
  const tg = h('div', { class: `toggle ${s.llm_json_mode ? 'on' : ''}` });
  const tk = h('div', { class: `toggle ${s.llm_thinking ? 'on' : ''}` });
  body.append(field('Réflexion', h('label', { class: 'check', onclick: () => { tk.classList.toggle('on'); saveSettings({ llm_thinking: tk.classList.contains('on') }); } }, tk, h('span', { class: 'dim' }, 'modèles « thinking » (Qwen3…) : plus lent'))));
  body.append(field('Sortie JSON', h('label', { class: 'check', onclick: () => { tg.classList.toggle('on'); saveSettings({ llm_json_mode: tg.classList.contains('on') }); } }, tg, h('span', { class: 'dim' }, 'contraint la réponse (recommandé)'))));
  body.append(h('p', { class: 'ctx-hint' }, 'Une température basse rend le montage plus fiable. Augmentez le contexte pour les projets avec beaucoup de médias (le serveur doit le permettre).'));
}

function aiChat(P, body) {
  body.append(h('div', { class: 'ai-hero' },
    h('h4', { html: `${icon('ai')} Assistant IA` }),
    h('p', {}, "Discutez avec l'IA locale dans sa fenêtre dédiée : elle monte, génère et vous montre en direct chaque étape, action et génération en cours."),
    h('button', { class: 'btn block grad', style: { position: 'relative', zIndex: 1 }, html: `${icon('ai')} Ouvrir l'assistant (Ctrl+J)`, onclick: () => document.getElementById('btn-assistant').click() })),
    h('div', { class: 'row gap', style: { flexWrap: 'wrap' } },
      h('button', { class: 'btn small', onclick: () => store.run('ai_describe_media', {}).then(() => toast('Description des médias lancée')) }, 'Décrire mes médias'),
      h('button', { class: 'btn small', onclick: () => store.run('analyze_media', {}).then(r => toast(`${r.jobIds.length} analyses lancées`)) }, 'Analyser les médias')),
    h('div', { class: 'ctx-hint' }, `Moteur : ${store.settings.ai_engine === 'llamacpp' ? 'llama.cpp — ' + (store.settings.llamacpp_url || '') : 'Ollama — ' + (store.settings.ollama_model || 'premier modèle installé')}`));
}
function briefArgs(a) { const s = JSON.stringify(a || {}); return s.length > 70 ? s.slice(0, 68) + '…' : s; }

export function onAssistantEvent(P, ev) {
  P.chat ||= [];
  if (ev.type === 'user') { P.chat.push({ role: 'user', text: ev.message }); P.chat.push({ role: 'pending', jobId: ev.jobId }); }
  else if (ev.type === 'step') {
    const i = P.chat.findIndex(m => m.role === 'pending');
    const msg = { role: 'ai', text: ev.message, actions: ev.actions, results: null, step: ev.step };
    if (i >= 0) P.chat.splice(i, 0, msg); else P.chat.push(msg);
  } else if (ev.type === 'results') {
    const m = [...P.chat].reverse().find(x => x.role === 'ai' && x.step === ev.step && !x.results);
    if (m) m.results = ev.results;
  }
  P.paintChat?.();
}
export function onAssistantJob(P, job) {
  if (job.kind !== 'ia-locale' || !['done', 'error', 'cancelled'].includes(job.status)) return;
  P.chat ||= [];
  const i = P.chat.findIndex(m => m.role === 'pending');
  if (i >= 0) P.chat.splice(i, 1);
  if (job.status === 'error') P.chat.push({ role: 'ai', text: '⚠ ' + (job.error || 'Erreur') });
  else if (job.result && typeof job.result === 'object' && job.result.proposed?.length) {
    const last = [...P.chat].reverse().find(m => m.role === 'ai');
    if (last) last.proposed = job.result.proposed;
  }
  P.paintChat?.();
}

// ===================================================================== BLENDER
const BL_PRESETS = {
  logo: { name: 'Logo 3D métal', scene: { name: 'logo', duration: 5, transparent: true, objects: [
    { type: 'text', text: 'MONTAGE', size: 1, extrude: 0.18, bevel: 0.03, material: { color: '#d9dce6', metallic: 1, roughness: 0.18 }, animation: { appear: 0.8 } },
    { type: 'torus', size: 3.2, position: [0, 0.2, 0], rotation: [90, 0, 0], material: { color: '#7c5cff', emission: 3 }, animation: { spin: [0, 0, 40] } }], camera: { orbit: 6 } } },
  product: { name: 'Produit tournant', scene: { name: 'produit', duration: 6, transparent: false, world: { color: '#101018' }, objects: [
    { type: 'cylinder', size: 1, scale: [1, 1, 0.12], position: [0, 0, -0.85], material: { color: '#222230', roughness: 0.3 } },
    { type: 'monkey', size: 1.2, subdivision: 2, material: { color: '#ff5c7a', metallic: 0.2, roughness: 0.35 }, animation: { spin: [0, 0, 60] } }], camera: { orbit: 0 } } },
  planets: { name: 'Système planétaire', scene: { name: 'planetes', duration: 8, transparent: false, world: { color: '#03030a' }, camera: { orbit: 12 }, objects: [
    { type: 'sphere', size: 2, material: { color: '#ffb347', emission: 4 } },
    { type: 'sphere', size: 0.6, position: [3, 0, 0], material: { color: '#4fc3ff', roughness: 0.6 }, animation: { spin: [0, 0, 90] } },
    { type: 'ring', size: 3, rotation: [15, 0, 0], material: { color: '#ffd8a8', emission: 1.5 } },
    { type: 'sphere', size: 0.4, position: [-2.6, 1.4, 0.4], material: { color: '#ff6b9d' }, animation: { float: 0.3 } }] } },
  title: { name: 'Titre néon', scene: { name: 'neon', duration: 4, transparent: true, engine: 'eevee', objects: [
    { type: 'text', text: 'NEON', size: 1.4, extrude: 0.05, material: { color: '#ff3df0', emission: 6 }, animation: { appear: 0.6, float: 0.05 } }] } },
};
const BL_SCRIPT = `# Script Python Blender (bpy) — exemple : forêt de cubes animés
import random
random.seed(4)
for i in range(30):
    x, y = random.uniform(-4, 4), random.uniform(-3, 3)
    h = random.uniform(0.3, 2.5)
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(x, y, h / 2))
    ob = bpy.context.active_object
    ob.scale.z = h / 0.4
    ob.data.materials.append(make_material({"color": random.choice(["#7c5cff", "#00d4ff", "#ff5c7a"]), "metallic": 0.5}, f"m{i}"))
    ob.keyframe_insert("scale", frame=frame_end)
    ob.scale.z = 0.01
    ob.keyframe_insert("scale", frame=1)
`;

export async function blenderPanel(P, wrap) {
  wrap.append(h('div', { class: 'panel-head' }, h('h3', { html: `${icon('cube')} Blender` }),
    h('button', { class: 'icon-btn', title: 'Détecter / tester', html: icon('refresh'), onclick: () => { P.blender = null; P.render(false); } })));
  const body = h('div', { class: 'panel-body' });
  wrap.append(body);
  if (!P.blender) {
    body.append(h('div', { class: 'row gap' }, h('div', { class: 'spinner' }), 'Recherche de Blender…'));
    try { P.blender = await store.run('blender_status'); } catch { P.blender = { found: false, message: 'Erreur' }; }
    if (P.tab === 'blender') P.render(false);
    return;
  }
  const b = P.blender;
  const pathIn = stop(h('input', { type: 'text', value: b.path || store.settings.blender_path || '', placeholder: 'C:/Program Files/Blender Foundation/Blender 5.2/blender.exe' }));
  body.append(h('div', { class: 'card', style: { marginBottom: '10px', borderColor: b.ok ? '#2fd17d' : 'var(--line)' } },
    h('b', { style: { color: b.ok ? '#2fd17d' : '#ffb400' } }, b.ok ? `✓ ${b.version} connecté` : '⚠ Blender non connecté'),
    h('div', { class: 'ctx-hint' }, b.ok ? b.path : b.message),
    h('div', { class: 'row gap', style: { marginTop: '8px' } }, pathIn,
      h('button', { class: 'btn small', onclick: async () => { try { P.blender = await store.run('blender_set_path', { path: pathIn.value.trim() }); toast('Chemin enregistré', 'success'); } catch {} P.render(false); } }, 'Connecter'))));
  const s = store.settings;
  body.append(field('Moteur de rendu', h('select', { onchange: (e) => saveSettings({ blender_engine: e.target.value }) },
    ...[['eevee', 'EEVEE (rapide)'], ['cycles', 'Cycles (photoréaliste)'], ['workbench', 'Workbench (aperçu)']].map(([v, l]) => h('option', { value: v, selected: s.blender_engine === v }, l)))));
  const smp = stop(h('input', { type: 'number', min: 1, max: 4096, value: s.blender_samples, onchange: (e) => saveSettings({ blender_samples: +e.target.value }) }));
  body.append(field('Échantillons', smp));

  const tabs = h('div', { class: 'gen-tabs', style: { marginTop: '12px' } });
  P.blTab ||= 'ai';
  for (const [k, l] of [['ai', 'IA'], ['scene', 'Scène'], ['script', 'Script'], ['renders', 'Rendus']])
    tabs.append(h('button', { class: P.blTab === k ? 'active' : '', onclick: () => { P.blTab = k; P.render(false); } }, l));
  body.append(tabs);
  const st = P.blState ||= { prompt: '', duration: 5, transparent: true, json: JSON.stringify(BL_PRESETS.logo.scene, null, 2), script: BL_SCRIPT };
  const transTg = () => { const t = h('div', { class: `toggle ${st.transparent ? 'on' : ''}` }); return field('Fond transparent', h('label', { class: 'check', onclick: () => { t.classList.toggle('on'); st.transparent = t.classList.contains('on'); } }, t, h('span', { class: 'dim' }, 'incrustation sur la vidéo'))); };
  const dur = () => { const n = stop(h('input', { type: 'number', min: 0.5, max: 120, step: 0.5, value: st.duration, onchange: (e) => st.duration = +e.target.value })); return field('Durée (s)', n); };
  if (!b.ok) body.append(h('div', { class: 'ctx-hint', style: { color: '#ffb400' } }, 'Connectez Blender pour activer le rendu.'));

  if (P.blTab === 'ai') {
    const ta = stop(h('textarea', { rows: 4, style: { width: '100%' }, placeholder: 'ex. « Un logo doré avec le texte STUDIO qui tourne, entouré de sphères bleues lumineuses »' }, st.prompt));
    ta.oninput = () => st.prompt = ta.value;
    body.append(ta, dur(), transTg(),
      h('button', { class: 'btn grad block', disabled: !b.ok, html: `${icon('ai')} Concevoir et rendre avec l'IA locale`, onclick: async () => {
        if (!st.prompt.trim()) return toast('Décrivez la scène.', 'warning');
        await store.run('ai_blender_scene', { prompt: st.prompt, duration: st.duration, transparent: st.transparent, start: store.time });
        toast('L\'IA conçoit la scène, puis Blender la rend… (barre d\'état)');
      } }),
      h('div', { class: 'ctx-hint' }, 'L\'IA locale (Ollama / llama.cpp) écrit la description de scène ; Blender la rend en arrière-plan. Claude peut aussi créer des scènes via MCP (outils blender_*).'));
  } else if (P.blTab === 'scene') {
    const chips = h('div', { class: 'chips' });
    for (const [k, v] of Object.entries(BL_PRESETS)) chips.append(h('span', { class: 'chip clickable', onclick: () => { st.json = JSON.stringify(v.scene, null, 2); P.render(false); } }, v.name));
    const ta = stop(h('textarea', { rows: 14, spellcheck: 'false', style: { width: '100%', fontFamily: 'var(--mono)', fontSize: '11.5px' } }, st.json));
    ta.oninput = () => st.json = ta.value;
    body.append(chips, ta,
      h('div', { class: 'row gap', style: { marginTop: '6px' } },
        h('button', { class: 'btn small', html: `${icon('folder')} Ajouter un modèle 3D`, onclick: async () => {
          const p = await win.dialog('open_model'); if (!p) return;
          try { const sc = JSON.parse(st.json); (sc.objects ||= []).push({ type: 'model', path: p, size: 1.5, material: { color: '#d8d8e8' }, animation: { spin: [0, 0, 40] } }); st.json = JSON.stringify(sc, null, 2); P.render(false); } catch (e) { toast('JSON invalide : ' + e.message, 'error'); }
        } })),
      h('button', { class: 'btn grad block', style: { marginTop: '8px' }, disabled: !b.ok, html: `${icon('cube')} Rendre avec Blender`, onclick: async () => {
        let sc; try { sc = JSON.parse(st.json); } catch (e) { return toast('JSON invalide : ' + e.message, 'error'); }
        await store.run('blender_render_scene', { scene: sc, start: store.time }); toast('Rendu Blender lancé…');
      } }),
      h('details', { style: { marginTop: '8px' } }, h('summary', { class: 'ctx-hint', style: { cursor: 'pointer' } }, 'Aide : format de scène'),
        h('div', { class: 'code', style: { marginTop: '6px' } }, 'objects[].type : cube, sphere, icosphere, cylinder, cone, torus, ring, plane, monkey, text, model\nmaterial : color, metallic, roughness, emission, transmission\nanimation : spin [°/s], bounce, float, appear (s)\nkeyframes : [{time, position, rotation, scale}]\ncamera : position, target, lens, orbit (°/s) — omise = cadrage auto\nlights : type sun|point|area|spot, position, energy, color\nengine : eevee | cycles | workbench')));
  } else if (P.blTab === 'script') {
    const ta = stop(h('textarea', { rows: 16, spellcheck: 'false', style: { width: '100%', fontFamily: 'var(--mono)', fontSize: '11.5px' } }, st.script));
    ta.oninput = () => st.script = ta.value;
    body.append(h('div', { class: 'ctx-hint', style: { marginBottom: '6px' } }, 'Code Python exécuté dans Blender. Disponibles : bpy, scene, math, make_material, add_object, fps, duration, frame_end. Caméra (cadrage auto) et lumières ajoutées si absentes.'),
      ta, dur(), transTg(),
      h('button', { class: 'btn grad block', disabled: !b.ok, html: `${icon('play')} Exécuter et rendre`, onclick: async () => {
        await store.run('blender_run_script', { script: st.script, duration: st.duration, transparent: st.transparent, start: store.time }); toast('Script Blender lancé…');
      } }));
  } else {
    const renders = Object.values(store.project.media).filter(m => m.generated?.kind === 'blender');
    if (!renders.length) body.append(h('div', { class: 'empty-panel', html: `${icon('cube')}<div>Aucun rendu Blender</div>` }));
    for (const m of renders) body.append(h('div', { class: 'moment', style: { marginBottom: '6px' } },
      h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', {}, m.name), h('div', { class: 'dim', style: { fontSize: '11px' } }, `${fmtDur(m.duration)} · ${(m.generated.spec?.objects || []).length} objet(s)`)),
      h('button', { class: 'btn small', onclick: () => store.run('add_clip', { media_id: m.id, start: store.time }) }, 'Ajouter'),
      m.generated.spec?.blend ? h('button', { class: 'btn small', title: 'Ouvrir la scène .blend dans Blender pour la retoucher', onclick: () => store.run('blender_open', { media_id: m.id }).then(() => toast('Ouverture dans Blender…')) }, 'Ouvrir') : null));
  }
}
