// Page d'accueil affichée au lancement
import { store } from './store.js';
import { fileUrl, win } from './api.js';
import { h, icon, toast } from './util.js';

const TEMPLATES = [
  ['youtube', 'YouTube', '16:9 · 1080p', 16 / 9],
  ['short', 'Short / Reels', '9:16 · vertical', 9 / 16],
  ['square', 'Post carré', '1:1 · Instagram', 1],
  ['cinema', 'Cinéma', '21:9 · 24 i/s', 21 / 9],
  ['4k', 'Ultra HD', '4K · 2160p', 16 / 9],
  ['podcast', 'Podcast', '16:9 · 2 voix', 16 / 9],
];
const IDEAS = [
  'Un teaser dynamique de mes vacances avec musique',
  'Une vidéo TikTok verticale avec sous-titres et voix off',
  'Une intro 3D avec mon logo qui tourne',
  'Un récap cinématique avec fondus et look film',
];

let el = null;

export async function showHome(actions, { force = false } = {}) {
  let data;
  try { data = await store.run('get_home', {}, { silent: true }); } catch { return; }
  if (!force && (!data.showHome || data.hasContent)) return;
  el?.remove();
  el = h('div', { id: 'home' });
  const close = () => { el.classList.add('out'); setTimeout(() => { el?.remove(); el = null; }, 280); document.removeEventListener('keydown', esc, true); };
  const esc = (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
  document.addEventListener('keydown', esc, true);

  const hour = new Date().getHours();
  const hello = hour < 6 ? 'Bonne nuit' : hour < 12 ? 'Bonjour' : hour < 18 ? 'Bon après-midi' : 'Bonsoir';
  let template = 'youtube';
  const prompt = h('textarea', { rows: 2, placeholder: 'Décrivez la vidéo à créer… l\'IA s\'occupe du reste.' });
  prompt.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); go(); } });
  const go = async () => {
    const text = prompt.value.trim();
    if (!text) return prompt.focus();
    await store.run('new_project_from_template', { template });
    close();
    actions.askAssistant(text);
  };
  const tplRow = h('div', { class: 'home-tpls' });
  const drawTpl = () => {
    tplRow.innerHTML = '';
    for (const [k, name, sub, ratio] of TEMPLATES) {
      const w = ratio >= 1 ? 46 : 46 * ratio, hh = ratio >= 1 ? 46 / ratio : 46;
      tplRow.append(h('button', { class: `home-tpl ${template === k ? 'sel' : ''}`, title: 'Clic : sélectionner · Double-clic : créer un projet vide',
        onclick: () => { template = k; drawTpl(); },
        ondblclick: async () => { await store.run('new_project_from_template', { template: k }); close(); toast(`Projet « ${name} » créé`, 'success'); } },
        h('div', { class: 'tpl-shape' }, h('i', { style: { width: w + 'px', height: hh + 'px' } })), h('b', {}, name), h('small', {}, sub)));
    }
  };
  drawTpl();

  const recents = h('div', { class: 'home-recents' });
  if (!data.recents.length) recents.append(h('div', { class: 'home-empty' }, icon('folder'), h('span', {}, 'Vos projets récents apparaîtront ici.')));
  data.recents.forEach((r, i) => {
    const th = h('div', { class: 'rc-thumb' });
    if (r.thumb) th.style.backgroundImage = `url("${fileUrl(r.thumb)}")`; else th.innerHTML = icon('film');
    recents.append(h('button', { class: 'home-rc', style: { animationDelay: `${0.25 + i * 0.05}s` }, title: r.path,
      onclick: async () => { close(); await actions.openProject(r.path); } },
      th, h('div', { class: 'rc-info' }, h('b', {}, r.name), h('small', {}, [r.format, r.duration ? `${r.duration} s` : null, ago(r.modified)].filter(Boolean).join(' · ')))));
  });

  const e = data.engines;
  const eng = (ok, name, desc) => h('div', { class: 'eng' }, h('span', { class: `dot ${ok ? 'ok' : ''}` }), h('div', {}, h('b', {}, name), h('small', {}, desc)));
  const aiOk = e.aiEngine === 'llamacpp' ? e.llamacpp : e.ollama;

  const showTg = h('div', { class: `toggle ${data.showHome ? 'on' : ''}` });
  el.append(
    h('div', { class: 'home-bg' }, h('i'), h('i'), h('i')),
    h('div', { class: 'home-wrap' },
      h('div', { class: 'home-top' },
        h('div', { class: 'home-brand' }, h('div', { class: 'splash-logo sm' }), h('b', {}, 'MontageAI Studio'), h('span', { class: 'chip' }, 'v' + data.version)),
        h('button', { class: 'btn', onclick: close, html: `Aller à l'éditeur ${icon('chev', 'rot')}` })),
      h('div', { class: 'home-grid' },
        h('div', { class: 'home-main' },
          h('h1', { class: 'home-h1' }, `${hello} 👋`, h('br'), h('span', { class: 'grad-text' }, 'Que créons-nous aujourd\'hui ?')),
          h('div', { class: 'home-prompt' }, h('span', { class: 'hp-ico', html: icon('ai') }), prompt,
            h('button', { class: 'btn grad', onclick: go, html: `${icon('wand')} Créer avec l'IA` })),
          h('div', { class: 'home-ideas' }, ...IDEAS.map(t => h('button', { onclick: () => { prompt.value = t; prompt.focus(); } }, t))),
          h('button', { class: 'home-autopilot', onclick: () => { close(); actions.autopilot(); } },
            h('span', { class: 'ha-ico', html: icon('wand') }),
            h('div', {}, h('b', {}, 'Montage automatique'), h('small', {}, "Déposez une vidéo brute : l'IA coupe, sous-titre, zoome, ajoute musique et motion design, prête à publier.")),
            h('span', { class: 'ha-go', html: icon('chev', 'rot') })),
          h('div', { class: 'home-sec' }, h('span', {}, 'Nouveau projet'), h('small', { class: 'dim' }, 'Double-clic pour créer un projet vide')),
          tplRow,
          h('div', { class: 'home-sec' }, h('span', {}, 'Projets récents'),
            h('div', { class: 'row gap' },
              data.autosave ? h('button', { class: 'btn small', onclick: async () => { await store.run('recover_autosave'); close(); }, html: `${icon('refresh')} Récupérer la sauvegarde auto` }) : null,
              h('button', { class: 'btn small', onclick: async () => { close(); await actions.openProject(); }, html: `${icon('folder')} Ouvrir…` }))),
          recents),
        h('aside', { class: 'home-side' },
          h('div', { class: 'home-card' }, h('div', { class: 'home-sec' }, h('span', {}, 'Moteurs')),
            eng(e.ffmpeg, 'FFmpeg', e.ffmpeg ? 'Rendu & export prêts' : 'Introuvable — winget install Gyan.FFmpeg'),
            eng(aiOk, e.aiEngine === 'llamacpp' ? 'IA locale · llama.cpp' : 'IA locale · Ollama', aiOk ? 'Connectée' : 'Démarrée à la demande'),
            eng(e.voicebox, 'Voix off · Voicebox', e.voicebox ? 'Voix clonées disponibles' : 'Dossier de voix introuvable'),
            eng(e.blender, 'Blender', e.blender ? 'Création 3D disponible' : 'Non installé'),
            eng(true, 'Claude · MCP', 'Pilotage par Claude Desktop / Code')),
          h('div', { class: 'home-card' }, h('div', { class: 'home-sec' }, h('span', {}, 'Raccourcis')),
            shortcut('Ctrl+Shift+P', 'Palette de commandes'), shortcut('Ctrl+J', 'Assistant IA'), shortcut('Espace', 'Lecture / pause'),
            shortcut('S', 'Couper'), shortcut('Ctrl+E', 'Exporter')),
          h('div', { class: 'home-card tips' }, h('div', { class: 'home-sec' }, h('span', {}, 'Astuces')),
            h('p', {}, '✨ Recadrage intelligent : passez une vidéo paysage en 9:16 en suivant automatiquement les visages (IA › Outils).'),
            h('p', {}, '🎙️ Voix claire : réduction de bruit et compression en un clic dans l\'inspecteur Audio.'),
            h('p', {}, '🎵 Marqueurs de tempo : clic droit sur une musique pour caler vos coupes sur le rythme.')))),
      h('div', { class: 'home-foot' },
        h('label', { class: 'check', onclick: async () => { showTg.classList.toggle('on'); await store.run('update_settings', { values: { show_home: showTg.classList.contains('on') } }); } }, showTg, h('span', { class: 'dim' }, 'Afficher cette page au démarrage')),
        h('span', { class: 'dim' }, 'Échap pour fermer'))));
  document.body.append(el);
  setTimeout(() => prompt.focus(), 300);
}
export function hideHome() { el?.remove(); el = null; }

function shortcut(k, l) { return h('div', { class: 'sc' }, h('span', {}, l), h('kbd', {}, k)); }
function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return 'à l\'instant';
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  return `il y a ${Math.floor(s / 86400)} j`;
}
