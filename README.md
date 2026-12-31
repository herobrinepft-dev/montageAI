# MontageAI Studio

Logiciel de montage vidéo professionnel en **Python + Tkinter/TkWebView + HTML/CSS/JS**, avec rendu **FFmpeg**
et pilotage complet par l'IA (Claude) via le **Model Context Protocol (MCP)**.

## Installation en une commande (Windows 10/11)

Dans PowerShell :

```powershell
irm https://raw.githubusercontent.com/herobrinepft-dev/montageAI/main/install.ps1 | iex
```

Le script installe Git, Python, FFmpeg et les dépendances, configure les voix off, crée un raccourci bureau,
connecte Claude Code (MCP) s'il est installé, puis lance le logiciel. Rejouable sans risque.
Pour Claude Code, le fichier `prompt.txt` décrit toute la procédure.

**Voix off** : les 10 profils de voix (échantillons) sont dans `voix/`. Le moteur Voicebox (`voicebox-server.exe`,
513 Mo) n'est pas dans Git : il est utilisé automatiquement si Motion Studio est installé, sinon placez-le dans
`voix/moteur/`. Sans moteur, les voix Windows hors ligne prennent le relais.

## Installation manuelle

```powershell
winget install Gyan.FFmpeg          # FFmpeg + ffprobe
pip install -r requirements.txt
```

## Lancement

| Commande | Effet |
|---|---|
| `python main.py` | Interface complète (fenêtre sans bordure Windows, barre de titre personnalisée) |
| `python main.py projet.mvproj` | Ouvre un projet |
| `python main.py --browser` | Interface dans le navigateur (développement) |
| `python main.py --headless` | Moteur seul, piloté par Claude via MCP |

## Connecter Claude (MCP)

**Claude Code :**
```powershell
claude mcp add montageai -- python "C:/Users/<vous>/Documents/montage video ai/mcp_server.py"
```

**Claude Desktop** (`%APPDATA%\Claude\claude_desktop_config.json`) :
```json
{ "mcpServers": { "montageai": { "command": "python",
  "args": ["C:/Users/<vous>/Documents/montage video ai/mcp_server.py"] } } }
```

Le serveur MCP se connecte à l'application ouverte (ou la démarre). Chaque action de Claude apparaît
en direct dans l'interface et reste annulable (Ctrl+Z). Variable `MONTAGEAI_HEADLESS=1` : démarrage sans interface.

Exemples : *« Importe D:/Vacances et fais un montage dynamique de 45 s en 9:16 avec la musique »*,
*« Ajoute des sous-titres style TikTok »*, *« Génère un cube 3D violet qui tourne et place-le à 10 s »*,
*« Montre-moi l'image à 12 s »*, *« Exporte en 4K H.265 »*.

### Outils MCP (63)
- **Projet** : `get_project`, `new_project`, `open_project`, `save_project`, `set_project_settings`, `undo`, `redo`, `get_user_selection`
- **Médias & analyse** : `import_media`, `list_media`, `view_media` (planche contact en image), `analyze_media`, `get_analysis`, `find_best_moments`, `transcribe`, `detect_beats`
- **Timeline** : `add_clip`, `add_text`, `add_color`, `update_clip`, `move_clip`, `trim_clip`, `split_clip`, `delete_clips`, `duplicate_clip`, `close_gaps`, `clear_timeline`, `add_track`, `update_track`, `detach_audio`, `add_marker`
- **Effets & animation** : `add_effect`, `remove_effect`, `apply_look`, `set_transition`, `set_keyframe`, `remove_keyframes`, `ken_burns`
- **Montage IA** : `auto_edit`, `auto_subtitles`, `add_music` (atténuation sous la parole), `remove_silences`, `split_at_scenes`, `cut_to_beats`
- **3D & VFX** : `generate_3d_scene`, `generate_particles`, `generate_background`, `generate_title3d`
- **Rendu** : `preview_frame` (image exacte de la composition), `export_video`, `job_status`
- **Voix off** : `list_voices`, `generate_voiceover`, `voiceover_script`, `use_voice_file`
- **Blender** : `blender_status`, `blender_render_scene`, `blender_run_script`, `blender_open`
- **IA locale** : `local_ai` (délègue une tâche à Ollama / llama.cpp)
- **Extensibilité** : `list_operations`, `run_operation` (opérations des plugins)

## Fonctionnalités

- Timeline multipiste (vidéo, audio, texte) : déplacement, rognage, rasoir, magnétisme, sélection rectangle, ripple, marqueurs, zone entrée/sortie, glisser-déposer (médias, effets, transitions, textes, fichiers).
- Aperçu temps réel sur canvas (effets, keyframes, transitions, textes animés) + **aperçu exact FFmpeg**.
- Import vidéo/image/audio, vignettes, pellicule, formes d'onde, **proxys** automatiques (4K, ProRes, MKV…), moniteur source avec points d'entrée/sortie.
- 11 transitions, 18 effets, 8 looks d'étalonnage, incrustation fond vert, keyframes (position, échelle, rotation, opacité, volume) avec courbes, Ken Burns.
- Textes : 6 préréglages, 6 animations, contour, ombre, lueur, fond ; sous-titres automatiques (Whisper) et export `.srt`.
- IA : analyse (plans, mouvement, netteté, visages, silences, volume, BPM), meilleurs moments, montage automatique (5 styles), coupes sur le rythme, suppression des silences, ducking musical.
- Génération : scènes 3D (11 formes + modèles .obj/.glb/.stl), titres 3D extrudés, 9 types de particules, 6 fonds animés — en WebM transparent.
- Export : préréglages YouTube 1080p/4K, HEVC, vertical, carré, ProRes, WebM, GIF, MP3, WAV ; réglages résolution, FPS, codec (x264, x265, NVENC, ProRes, VP9), qualité, vitesse, débit audio.
- 6 thèmes + couleur d'accent, animations, panneaux redimensionnables, sauvegarde automatique, annuler/rétablir (150 niveaux).

## Expérience

- **Page d'accueil** au lancement : création d'une vidéo par simple description (l'IA s'en charge), modèles de projet
  (YouTube, Short 9:16, carré, cinéma 21:9, 4K, podcast), projets récents avec miniature, état des moteurs.
  Réaffichable via le logo ou Fichier › Page d'accueil ; désactivable.
- **Assistant IA** (Ctrl+J, bouton « Assistant ») : fenêtre de discussion flottante, déplaçable et redimensionnable.
  Suivi en direct : réflexion, chaque action (en cours / réussie / échouée, durée) et les générations qu'elle lance
  (progression). Mode Exécuter ou Proposer (plan à valider), bouton Stop. Onglet **Activité** : toutes les tâches
  (rendus, voix off, Blender, analyses…) avec progression, résultats, annulation, et journal (IA, MCP).
- **Palette de commandes** (Ctrl+Maj+P) : recherche floue dans toutes les actions, effets, looks, transitions, médias ;
  « ? question » envoie la demande à l'assistant.
- **Recadrage intelligent** 9:16 / 1:1 / 4:5 : suit le sujet (visages si disponibles, sinon mouvement et détails).
- **Voix claire** par clip (réduction de bruit, compression, présence, basses) et **normalisation -14 LUFS** à l'export.
- **Marqueurs de tempo** sur une musique (clic droit sur le média).

## Montage automatique (Autopilot)

Bouton **Montage auto** (barre de titre), page d'accueil, menu IA, ou simplement **déposer une vidéo** sur un projet vide.
Choisissez la plateforme (YouTube, Shorts, TikTok, Reels, Instagram 4:5, Carré) et lancez : l'IA réalise tout, en 15 étapes
visibles en direct, puis affiche un **aperçu réellement rendu** et propose l'**export haute qualité**.

1. Analyse (plans, mouvement, netteté, volume, silences) · 2. Transcription Whisper au mot (hésitations détectées)
3. Compréhension par l'IA locale (phrases à garder, moments forts, titre, accroche, ambiance) — repli algorithmique si aucune IA
4. Découpe des silences, hésitations et passages faibles, respect de la durée de la plateforme
5. Assemblage · 6. Format : recadrage 9:16 / 4:5 / 1:1 qui suit le sujet, ou fond flouté pour une source verticale en 16:9
7. Zooms dynamiques (punch-in sur les coupes, zooms sur les moments forts, Ken Burns sans parole)
8. Étalonnage selon la plateforme, correction d'exposition, transitions aux changements de partie
9. Motion design : accroche animée et outro avec appel à l'action · 10. Sous-titres synchronisés (style plateforme)
11. Nettoyage audio (réduction de bruit, voix claire) · 12. **Musique composée** (générateur intégré : énergique, corporate,
chill, cinématique, ambiant), atténuée sous la parole · 13. Finitions · 14. Projet enregistré · 15. Aperçu.
Export final normalisé à -14 LUFS. Outil MCP : `autopilot` ; action `autopilot` de l'assistant IA.

## Motion design (style « High-End SaaS / TROISCOUPS »)

Catégorie **Motion design** (et IA › Studio Motion), d'après le skill `motiondesign.md` :
- **13 modèles animés** : accroche mot par mot, phrase clé, citation, cartes UI glass avec chiffres animés,
  progression, timeline avec curseur, chiffre clé, bénéfices cochés, réglages UI (toggles/slider), graphique,
  téléphone 3D, outro logo + claim, bandeau. Mots clés en pills lumineuses avec `**mot**`.
- **Charte** : dégradé #0A0F2D → #1A0B3C, accents #4D7CFF → #00D4FF, glow doux, stries de lumière, particules,
  profondeur de champ, typographie ultra-clean, transitions scale + fade en fondu enchaîné.
- **Studio Motion** : séquence de plans (ordre, durée, transition), propriétés, accents, fond nuit ou transparent,
  aperçu temps réel **identique** au rendu (même moteur `ui/motion/engine.js`).
- **Vidéo IA en un clic** : brief → storyboard au format du skill (concept, plans de 2-4 s, texte, voix off,
  prompt anglais pour Runway/Kling/Luma/Pika, variations) → voix off (Voicebox) → durées calées sur les répliques →
  rendu → montage. Storyboard modifiable dans le Studio avant le rendu.
- **Rendu** : déterministe, image par image (Edge sans interface + FFmpeg), MP4 H.264 ou WebM transparent, toutes
  résolutions (16:9, 9:16, 1:1, 4K).
- Outils MCP : `motion_templates`, `motion_storyboard`, `motion_video`, `motion_render` ; action `motion_video` de l'assistant.

## Voix off

Catégorie **Voix off** (icône micro). Les voix du dossier `%APPDATA%\Motion Studio\voix` sont détectées
automatiquement : profils de voix clonées du moteur **Voicebox** (`voicebox.db` + échantillons), voix off déjà
générées, et voix Windows (SAPI) en secours hors ligne. Pré-écoute, voix par défaut, consigne de ton,
narrations multi-répliques (paragraphes séparés par une ligne vide), placement sur la piste « Voix off ».
Le moteur `voix/moteur/voicebox-server.exe` est démarré automatiquement (port 17493) et s'arrête avec le logiciel.
Réglages : dossier des voix, URL du serveur, taille du modèle (Paramètres).

## IA locale (Ollama & llama.cpp)

Catégorie **IA locale** :
- **Assistant** : décrivez le montage en langage naturel ; l'IA lit le projet (médias, analyses, transcriptions,
  timeline), puis **exécute** ou **propose** les actions (plan applicable en un clic). Chaque action est annulable.
- **Ollama** : URL, modèle (liste des modèles installés), démarrage automatique de `ollama serve`, test de connexion.
- **llama.cpp** : URL du serveur (`llama-server … --port 8080 --jinja`), modèle, clé API, test de connexion
  (santé, modèles, réponse réelle). Tout serveur compatible OpenAI fonctionne.
- **Paramètres** : température, contexte, longueur de réponse, délai, sortie JSON contrainte.
- « Décrire mes médias » : l'IA locale résume le contenu de chaque vidéo (vision si le modèle la gère).

Le moteur actif (Ollama ou llama.cpp) est choisi par « Utiliser comme moteur ».
Plus le modèle est grand, plus le montage est fiable (testé avec qwen2.5-coder:7b).

## Blender

Catégorie **Blender** : détection automatique de Blender installé (ou chemin manuel), moteur EEVEE / Cycles / Workbench.
- **IA** : l'IA locale conçoit la scène à partir d'une description, Blender la rend en arrière-plan.
- **Scène** : description JSON (texte 3D, primitives, Suzanne, modèles .obj/.glb/.fbx/.stl/.ply, matériaux PBR,
  lumières, caméra en orbite, animations) avec modèles prêts ; cadrage automatique de la caméra.
- **Script** : code Python `bpy` exécuté dans Blender (modélisation procédurale…).
- **Rendus** : vidéos WebM transparentes ajoutées au montage ; « Ouvrir » ouvre la scène `.blend` dans Blender.

## Architecture

```
main.py               point d'entrée
mcp_server.py         serveur MCP (stdio) -> RPC local de l'application
app/
  window.py           fenêtre Tkinter sans bordure + TkWebView (WebView2), dialogues natifs
  server.py           HTTP local : interface, médias (Range), SSE, JSON-RPC (jeton de session)
  plugins.py          chargeur de plugins
  core/
    editor.py         SOURCE DE VÉRITÉ : toutes les opérations (@op), undo/redo, sauvegarde
    project.py        modèle de données (pistes, clips, médias, keyframes)
    renderer.py       traduction timeline -> graphe de filtres FFmpeg (export + snapshot)
    effects.py        registre effets / transitions / looks / textes
    media.py          import, proxys, vignettes, formes d'onde
    jobs.py, events.py tâches de fond, bus d'événements temps réel
  ai/                 analysis.py, transcribe.py, ops.py (montage auto, sous-titres, musique…)
  generators/         scene3d.py (moteur 3D), fx.py (particules, fonds, titres 3D), encode.py
  integrations/       voices.py (Voicebox), llm.py (Ollama, llama.cpp), blender.py + blender_scene.py, ops.py
  ai/director.py      agent de montage IA locale (boucle actions JSON → éditeur)
ui/                   index.html, css/app.css, js/ (app, timeline, preview, inspector, panels, dialogs)
plugins/              plugins (exemple : chapitres automatiques + effet « flash »)
```

L'interface et Claude appellent **les mêmes opérations** (`editor.call`) : un seul modèle, aucune divergence.

## Plugins

Déposez un `.py` dans `plugins/` ou `~/.montageai/plugins/` avec une fonction `register(api)` :
`api.op` (nouvelle opération, automatiquement accessible à Claude via `run_operation`),
`api.register_effect` (nouvel effet FFmpeg). Voir `plugins/exemple_chapitres.py`.

## Données

`~/.montageai/` : réglages, cache (vignettes, proxys, analyses, transcriptions), éléments générés,
sauvegarde automatique, `session.json` (port + jeton pour MCP). Projets : `Documents/MontageAI Projets`.

## Limites connues

- L'aperçu temps réel est une approximation en navigateur ; l'export FFmpeg fait foi (bouton « aperçu exact »).
  La netteté n'a pas d'aperçu ; la lueur et la température sont approchées.
- Le moteur 3D est logiciel (pas de textures ni d'ombres portées) ; les modèles très lourds sont simplifiés.
- La transcription télécharge le modèle Whisper au premier usage (connexion Internet requise une fois).
