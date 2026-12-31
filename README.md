# MontageAI Studio

**Logiciel de montage vidéo pour Windows, piloté par l'IA.** Déposez une vidéo brute : l'IA coupe les temps morts,
sous-titre, recadre pour TikTok ou YouTube, ajoute zooms, musique et motion design, puis exporte une vidéo prête à publier.
Vous pouvez aussi tout monter vous-même dans une timeline multipiste classique, ou laisser Claude piloter le logiciel en direct.

Python · Tkinter + WebView2 · HTML/CSS/JS · FFmpeg · Model Context Protocol (MCP)

---

## Sommaire

- [Installation](#installation)
- [Premiers pas](#premiers-pas)
- [Fonctionnalités](#fonctionnalités)
- [Voix off](#voix-off)
- [IA locale (Ollama, llama.cpp)](#ia-locale-ollama-llamacpp)
- [Piloter le logiciel avec Claude (MCP)](#piloter-le-logiciel-avec-claude-mcp)
- [Dépannage](#dépannage)
- [Architecture](#architecture)
- [Étendre le logiciel](#étendre-le-logiciel)
- [Limites connues](#limites-connues)

---

## Installation

### En une commande (recommandé)

Ouvrez **PowerShell** et collez :

```powershell
irm https://raw.githubusercontent.com/herobrinepft-dev/montageAI/main/install.ps1 | iex
```

Le script, sans aucune intervention :

1. télécharge le logiciel dans `%USERPROFILE%\montageAI` (installe Git si besoin) ;
2. installe Python 3.12 et FFmpeg via `winget` s'ils manquent ;
3. installe les dépendances Python ;
4. configure les voix off ;
5. crée un raccourci **MontageAI Studio** sur le bureau ;
6. enregistre le serveur MCP dans Claude Code, s'il est installé ;
7. vérifie que le logiciel se charge, puis le lance.

Il peut être relancé sans risque (il met aussi le logiciel à jour). Options : `-NoLaunch` (installer sans lancer),
`-Dir <dossier>` (autre emplacement).

> Pour confier l'installation à **Claude Code**, donnez-lui le fichier [`prompt.txt`](prompt.txt).

### Manuellement

```powershell
git clone https://github.com/herobrinepft-dev/montageAI.git
cd montageAI
winget install Gyan.FFmpeg
python -m pip install -r requirements.txt
python main.py
```

### Configuration requise

| | Obligatoire | Facultatif |
|---|---|---|
| Système | Windows 10/11 64 bits | — |
| Logiciels | Python 3.11+, FFmpeg, Microsoft Edge / WebView2 (inclus dans Windows) | Ollama ou serveur llama.cpp (IA locale), Blender (3D), Claude Desktop / Claude Code |
| Matériel | 8 Go de RAM | GPU NVIDIA (transcription plus rapide, avec les bibliothèques CUDA) |
| Réseau | Au premier usage : téléchargement du modèle de transcription Whisper | — |

---

## Premiers pas

| Je veux… | Comment |
|---|---|
| Monter une vidéo automatiquement | Bouton **Montage auto** (ou déposez une vidéo sur un projet vide) → choisissez la plateforme → **Lancer** |
| Monter à la main | Importez vos médias (Ctrl+I), glissez-les sur la timeline, puis **Exporter** (Ctrl+E) |
| Demander quelque chose à l'IA | **Assistant** (Ctrl+J) : « Ajoute des sous-titres et une musique calme » |
| Trouver une commande | Palette de commandes (**Ctrl+Maj+P**) |
| Créer une animation pro | Panneau **Motion design** → décrivez votre message → **Générer la vidéo** |

Lancement en ligne de commande :

| Commande | Effet |
|---|---|
| `python main.py` | Interface complète |
| `python main.py projet.mvproj` | Ouvre un projet |
| `python main.py --headless` | Moteur seul, sans interface (pilotage par Claude) |
| `python main.py --browser` | Interface dans le navigateur (développement) |

---

## Fonctionnalités

### Montage automatique (Autopilot)

Une vidéo, une plateforme, un clic. L'IA enchaîne **15 étapes réelles**, affichées en direct avec leur progression :

| Étape | Ce qui est fait |
|---|---|
| Comprendre | Analyse des plans, du mouvement, du volume et des silences ; transcription mot par mot ; l'IA locale choisit les phrases à garder, les moments forts, un titre et une accroche |
| Couper | Silences, hésitations (« euh », « hum ») et passages faibles supprimés, durée limitée selon la plateforme |
| Adapter | Recadrage 9:16 / 4:5 / 1:1 qui suit le sujet, ou fond flouté pour une vidéo verticale publiée en 16:9 |
| Dynamiser | Zooms sur les coupes et les moments forts, étalonnage, transitions, accroche animée et outro avec appel à l'action |
| Habiller | Sous-titres synchronisés au mot, réduction de bruit et voix claire, **musique composée sur place** et baissée pendant la parole |
| Livrer | Projet enregistré, aperçu rendu, export haute qualité normalisé à -14 LUFS |

Plateformes : YouTube, YouTube Shorts, TikTok, Instagram Reels, Instagram 4:5, carré. Sans IA locale disponible,
la sélection des phrases se fait par un algorithme de secours.

### Montage manuel

- **Timeline multipiste** (vidéo, audio, texte) : déplacement, rognage, rasoir, magnétisme, ripple, marqueurs, zone d'entrée/sortie, glisser-déposer.
- **Aperçu temps réel**, plus un aperçu exact rendu par FFmpeg.
- **Médias** : vignettes, formes d'onde, proxys automatiques pour la 4K et les formats lourds, moniteur source.
- **Effets** : 11 transitions, 18 effets, 8 looks d'étalonnage, incrustation fond vert, keyframes avec courbes, Ken Burns.
- **Textes** : 6 préréglages, 6 animations, sous-titres automatiques (Whisper), export `.srt`.
- **Audio** : voix claire par clip, musique de fond avec atténuation automatique sous la parole, marqueurs sur les temps de la musique.
- **Export** : YouTube 1080p/4K, HEVC, vertical, carré, ProRes, WebM, GIF, MP3, WAV ; codec, résolution, images/s, qualité et volume réglables.
- **Confort** : page d'accueil avec projets récents, 6 thèmes, annuler/rétablir sur 150 niveaux, sauvegarde automatique par projet.

### Outils IA

- **Assistant IA** (Ctrl+J) : fenêtre de discussion qui réalise ou propose les actions et montre en direct chaque étape et chaque génération en cours.
- **Recadrage intelligent** vers 9:16, 1:1 ou 4:5 en suivant le sujet.
- **Analyse** des médias, recherche des meilleurs moments, découpe aux changements de plan, coupes calées sur le rythme.

### Motion design

Style « High-End SaaS » défini dans [`motiondesign.md`](motiondesign.md) : fond bleu nuit → violet, accents bleu électrique / cyan,
cartes UI en verre flottantes, mots-clés en pastilles lumineuses, apparition mot par mot.

- **13 modèles animés** : accroche, phrase clé, citation, cartes avec chiffres animés, progression, timeline, chiffre clé, liste de bénéfices, réglages, graphique, téléphone 3D, outro, bandeau.
- **Studio Motion** : édition plan par plan, aperçu identique au rendu final.
- **Vidéo en un clic** : storyboard écrit par l'IA (avec prompt anglais pour Runway, Kling, Luma ou Pika), voix off synchronisée, rendu, ajout au montage.
- Sortie MP4 ou WebM transparent, en 16:9, 9:16, carré ou 4K.

### Génération 3D et effets

- **Blender** (détecté automatiquement) : scènes décrites en JSON, scripts `bpy`, ou scène imaginée par l'IA locale ; rendu transparent ajouté au montage.
- **Moteur 3D intégré** (sans Blender) : formes, modèles .obj/.glb/.stl, titres 3D extrudés.
- **Particules** (9 types) et **fonds animés** (6 types).

---

## Voix off

Panneau **Voix off** : pré-écoute, voix par défaut, consigne de ton, narration en plusieurs répliques, placement sur la piste « Voix off ».

Le dépôt contient **10 profils de voix** (Camille, Gabriel, Hugo, Inès, Lucas, Léo, Mason, Noah, Nora, Victor) dans [`voix/`](voix/).
Ils sont lus par le moteur de clonage de voix **Voicebox**, qui n'est pas inclus (513 Mo, au-delà de la limite de GitHub) :

| Situation | Résultat |
|---|---|
| Motion Studio installé (`%APPDATA%\Motion Studio\voix`) | Son moteur et ses voix sont utilisés automatiquement |
| `voicebox-server.exe` copié dans `voix\moteur\` | Voix clonées du dépôt utilisables |
| Aucun moteur | Voix Windows hors ligne (Hortense, Zira…) |

Le moteur démarre tout seul quand une voix est demandée et s'arrête avec le logiciel.

---

## IA locale (Ollama, llama.cpp)

Panneau **IA locale** :

- **Ollama** : choix du modèle installé ; `ollama serve` est démarré automatiquement si besoin.
- **llama.cpp** : URL du serveur (`llama-server -m modele.gguf --port 8080 --jinja`), modèle, clé API facultative. Tout serveur compatible OpenAI convient.
- **Tester la connexion** : vérifie le serveur et obtient une vraie réponse du modèle.
- **Réglages** : température, taille du contexte, longueur de réponse, délai, sortie JSON contrainte.

La **réflexion** des modèles « thinking » (Qwen3…) est désactivée par défaut : sinon ils peuvent épuiser leur limite de jetons
sans produire de réponse. Plus le modèle est grand, plus les décisions de montage sont fiables.

---

## Piloter le logiciel avec Claude (MCP)

Claude peut piloter MontageAI en direct : chaque action apparaît dans l'interface et reste annulable (Ctrl+Z).
L'installateur configure Claude Code automatiquement. Sinon :

**Claude Code**

```powershell
claude mcp add montageai --scope user -- python "%USERPROFILE%\montageAI\mcp_server.py"
```

**Claude Desktop** (Paramètres › Développeur › Modifier la configuration) — ajoutez dans `mcpServers` :

```json
"montageai": { "command": "python", "args": ["C:\\Users\\<vous>\\montageAI\\mcp_server.py"] }
```

Puis redémarrez Claude Desktop. Le serveur rejoint l'application ouverte, ou la démarre.

Exemples de demandes :

- « Importe le dossier D:/Vacances et fais un montage de 45 s en 9:16 avec de la musique »
- « Monte automatiquement cette vidéo pour TikTok »
- « Crée une vidéo motion design qui présente mon application, avec la voix de Nora »
- « Montre-moi l'image à 12 s »
- « Exporte en 4K H.265 »

<details>
<summary>Les 71 outils MCP</summary>

| Domaine | Outils |
|---|---|
| Projet | `get_project`, `get_catalog`, `new_project`, `open_project`, `save_project`, `set_project_settings`, `undo`, `redo`, `get_user_selection` |
| Médias & analyse | `import_media`, `list_media`, `view_media`, `analyze_media`, `get_analysis`, `find_best_moments`, `transcribe`, `detect_beats` |
| Timeline | `add_clip`, `add_text`, `add_color`, `update_clip`, `move_clip`, `trim_clip`, `split_clip`, `delete_clips`, `duplicate_clip`, `close_gaps`, `clear_timeline`, `add_track`, `update_track`, `detach_audio`, `add_marker` |
| Effets & animation | `add_effect`, `remove_effect`, `apply_look`, `set_transition`, `set_keyframe`, `remove_keyframes`, `ken_burns` |
| Montage IA | `autopilot`, `auto_edit`, `auto_subtitles`, `add_music`, `remove_silences`, `split_at_scenes`, `cut_to_beats`, `smart_reframe`, `enhance_voice`, `add_beat_markers`, `local_ai` |
| Motion design | `motion_templates`, `motion_storyboard`, `motion_video`, `motion_render` |
| 3D & effets | `generate_3d_scene`, `generate_particles`, `generate_background`, `generate_title3d`, `blender_status`, `blender_render_scene`, `blender_run_script`, `blender_open` |
| Voix off | `list_voices`, `generate_voiceover`, `voiceover_script`, `use_voice_file` |
| Rendu | `preview_frame`, `export_video`, `job_status` |
| Extensibilité | `list_operations`, `run_operation` |

</details>

---

## Dépannage

| Problème | Solution |
|---|---|
| `irm … \| iex` affiche encore une ancienne erreur | GitHub met le script en cache environ 5 minutes après une mise à jour : patientez, puis relancez |
| `winget` introuvable | Installez « App Installer » depuis le Microsoft Store, puis relancez la commande |
| FFmpeg ou Python « introuvable » juste après l'installation | Ouvrez un nouveau terminal (le PATH n'est rechargé qu'au prochain démarrage), puis relancez `install.ps1` |
| Transcription lente | Sans les bibliothèques CUDA, Whisper bascule automatiquement sur le processeur ; un modèle plus petit (Paramètres › IA) accélère |
| L'assistant ne répond pas | Panneau **IA locale** › **Tester la connexion** ; vérifiez que le modèle est chargé |
| Pas de voix clonées | Voir [Voix off](#voix-off) : le moteur Voicebox est requis |

Journaux et données : `%USERPROFILE%\.montageai\` (réglages, cache, éléments générés, sauvegardes automatiques).
Projets : `Documents\MontageAI Projets`.

---

## Architecture

```
main.py                 point d'entrée
mcp_server.py           serveur MCP (stdio) → API locale de l'application
install.ps1             installation et lancement automatiques
app/
  window.py             fenêtre sans bordure (Tkinter + WebView2)
  server.py             serveur HTTP local : interface, médias, événements temps réel, API JSON (jeton de session)
  core/                 editor.py (toutes les opérations, annuler/rétablir), project.py, renderer.py (timeline → FFmpeg),
                        effects.py, media.py, jobs.py, events.py
  ai/                   autopilot.py, director.py (agent IA locale), analysis.py, transcribe.py, features.py, ops.py
  motion/               rendu des séquences motion design (Edge sans interface → FFmpeg)
  generators/           music.py (compositeur), scene3d.py, fx.py
  integrations/         voices.py (Voicebox), llm.py (Ollama, llama.cpp), blender.py
ui/                     interface : js/, css/, motion/ (moteur d'animation partagé aperçu / rendu)
voix/                   profils de voix off
plugins/                extensions
```

L'interface, l'assistant IA et Claude appellent **les mêmes opérations** de `app/core/editor.py` : un seul modèle de projet,
aucune divergence possible.

---

## Étendre le logiciel

Déposez un fichier `.py` dans `plugins/` (ou `%USERPROFILE%\.montageai\plugins\`) qui définit `register(api)` :

- `api.op` : nouvelle opération, aussitôt utilisable depuis Claude via `run_operation` ;
- `api.register_effect` : nouvel effet vidéo FFmpeg.

Exemple complet : [`plugins/exemple_chapitres.py`](plugins/exemple_chapitres.py).

---

## Limites connues

- L'aperçu temps réel est une approximation ; l'export FFmpeg fait foi (bouton « aperçu exact »).
- Le moteur 3D intégré n'a ni textures ni ombres portées ; utilisez Blender pour un rendu réaliste.
- Le suivi du sujet au recadrage repose sur le mouvement et les détails de l'image (le détecteur de visages n'existe plus dans OpenCV 5).
- La synthèse vocale sur processeur est lente (environ 25 s pour une courte réplique).
- Windows uniquement.
