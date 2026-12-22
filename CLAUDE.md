# Phémios — notes de travail

Télécharger l'audio et la vidéo des sites (yt-dlp) en GTK4 / libadwaita, en Python, dans la famille d'Odysseus,
Ithaca, Nausicaa, Calypso, Télémaque, Sirène, Argos et Éos (même ossature : i18n, réglages, fonctionnalités, vrais
dialogues, tests, paquet ; reprise d'Éos). Idée de Tof (demandée d'abord dans Télémaque, dont le périmètre l'exclut :
« du torrent de base ») ; appli à part. Nom : Phémios, l'aède d'Ithaque qui chante et raconte au palais d'Ulysse.

## Règles

- Répondre à Tof en français, tutoiement, avis francs. Messages de commit en français.
- Dossiers des dépôts chez Tof (la casse compte, dans les commandes à lui donner) : ~/argos, ~/Calypso, ~/Ithaca,
  ~/Nausicaa, ~/Odysseus, ~/Sirene, ~/Telemaque, ~/Eos, ~/Phemios (cloné par `git clone
  https://github.com/ToFpon/Phemios ~/Phemios`). Toujours donner les commandes complètes, `git pull` compris.
- Cible : Zorin OS 18.1 (Ubuntu 24.04, GNOME 46, X11, GTK 4.14, libadwaita 1.5, Python 3.12). Pas d'API plus
  récente (pas d'Adw.Dialog, Adw.AlertDialog, Adw.ButtonRow, Adw.Spinner…).
- Paquets apt, avec UNE entorse acceptée par Tof : la copie de yt-dlp (et de deno) tenue à jour par Phémios dans
  `~/.local/share/phemios/bin` (binaires officiels de GitHub, empreinte SHA-256 vérifiée). Raison : le yt-dlp d'apt
  est figé et YouTube le casse.
- Travail directement sur main. Publier seulement sur « on publie ».
- Le `python3` du bac à sable n'a pas `gi` : utiliser `python3.12`.
- Tout texte visible passe par `tr()` / `ntr()`. Après modification : `python3 tools/update-pot.py`, compléter
  `data/locale/en.po` et `de.po`, puis `msgfmt -c --statistics` et `msgcmp`. Un même msgid ne doit pas servir à
  `tr` ET de singulier à `ntr` (entrée en double dans le .pot).
- Dialogues : de vraies fenêtres (`common.AlertDialog`, `common.DialogWindow`, `Adw.PreferencesWindow`,
  `Adw.AboutWindow`). Thème du système : `data/base.css` ne fait que de la mise en page.
- Fonctionnalités facultatives dans `phemios/features.py` (auto_update, notify, inhibit, clipboard).
- Toute fonction passée à `idle_add` / `timeout_add` renvoie False (sauf répétition voulue).

## Architecture

- `backend/ytdlp.py` (sans GTK) : programme = `PHEMIOS_YTDLP` (tests) > NOTRE copie (zipapp, lancé par
  `sys.executable`) > celui du système. YouTube demande un moteur JavaScript (yt-dlp ≥ 2025.11) : notre deno > deno /
  node ≥ 20 / bun du système (`js_runtime`, passé par `--js-runtimes nom:chemin`) — le node d'Ubuntu 24.04 (18) est
  trop vieux. Toujours `--ignore-config` (la config de l'utilisateur ne change rien). `probe` = `-J --flat-playlist`
  (liste de lecture : éléments à plat). `download_args` : `-P` dossier de travail, `-o "%(title).180B.%(ext)s"`,
  `--progress-template "download:PHEMIOS …"`, `--print post_process:PHEMIOS-STAGE` (assemblage / conversion),
  `--print after_move:PHEMIOS-FILE chemin`. PIÈGE vu avec le vrai yt-dlp 2026.11.23 : `--print` rend yt-dlp
  SILENCIEUX, progression comprise → `--progress` obligatoire. Vidéo : `-f bv*+ba/b --merge-output-format mp4/mkv`,
  `-S res:N`, sous-titres `--write-subs --sub-langs "fr.*,en.*" --embed-subs` ; audio : `-x --audio-format`,
  `--embed-thumbnail` seulement en MP3 / M4A (Opus : demanderait mutagen).
- `backend/jobs.py` : `Job` = un élément, yt-dlp dans un groupe de processus (pause SIGSTOP / reprise SIGCONT,
  annulation SIGTERM puis SIGKILL après 5 s), écrit dans `.phemios-*` (dossier caché DANS la destination, même
  disque) ; fichiers finis rangés par `place_new` (lien dur, « Titre (2).mp4 », jamais d'écrasement) ; annulé / en
  échec : rien ne reste. `sweep_workdirs` au démarrage (> 1 jour). `Queue` : `parallel` à la fois (réglage 1-4),
  réservés sous verrou. Rappels depuis les fils → l'application les repasse par idle_add.
- `backend/updater.py` : `install_ytdlp` (SHA2-256SUMS de la version « latest », zipapp vérifié, nom caché + fsync +
  os.replace, version relue), `install_deno` (zip officiel + .sha256sum, x86_64 / aarch64), `latest_tag` (redirection
  de « releases/latest »). urllib avec User-Agent. Dans le bac à sable, le proxy refuse urllib vers github.com (curl
  passe) : testé avec un faux serveur local (`UpdaterTest`).
- Depuis le navigateur (choix de Tof : SANS extension ni boutique) : favori « Télécharger avec Phémios »
  (bookmarklet, `ytdlp.bookmarklet`) qui ouvre `phemios://download?url=<page>` ; le .desktop déclare
  `MimeType=x-scheme-handler/phemios` (paquet installé seulement : lancé des sources, le navigateur ne trouve rien —
  dit dans la page), `app.do_open` → `ytdlp.from_scheme` (http(s) seulement) → analyse. Préférences → Navigateur :
  bouton à glisser dans la barre des favoris (`bookmark_content` : text/x-moz-url en UTF-16 pour Firefox,
  _NETSCAPE_URL et text/uri-list pour Chromium) + code à copier. Vérifié ici : le paquet installé est bien le
  gestionnaire de `phemios` (Gio.AppInfo.get_default_for_uri_scheme).
- Directs (demande de Tof) : `Info.live` / `upcoming` (is_live / live_status de -J ; programmé = message, pas de
  fiche). `live_args` : `--downloader ffmpeg --hls-use-mpegts --no-part -f "b/bv*+ba/bv*/ba/best"` (`-f b` seul : « Requested format is not available » sur Chaturbate, vu chez Tof) (MPEG-TS : lisible même coupé net),
  rien après coup chez yt-dlp. Progression = taille du fichier lue chaque seconde (`Job._watch_size` : le
  téléchargeur ffmpeg n'en donne pas) + durée (`recorded`). « Arrêter l'enregistrement » (`stop_recording`) = SIGINT
  au groupe (comme Ctrl+C : ffmpeg ferme le fichier), SIGKILL après 15 s ; puis `_build_live` → `build_recording`
  (ffmpeg : MP4 sans réencodage, repli MKV ; audio : M4A en copie du son puis AAC, MP3, Opus) et `place_new`. Direct
  fini tout seul : construit pareil. Arrêté avant toute donnée : « Rien n'a été enregistré ». Pas de pause (perdrait
  le direct). Fermer Phémios : les directs sont arrêtés ET gardés, l'application attend leur construction
  (`hold` / `_finish_lives_then_quit`), `cancel_all` épargne ceux en cours d'arrêt. Testé : faux direct = VRAI ffmpeg
  (`fake_ytdlp.record_live`, `-flush_packets 1` sinon le tampon retient tout) ; vrai yt-dlp essayé avec ces options
  sur un fichier de download.blender.org (pas de vrai direct joignable d'ici).
- `app.py` : file, notifications (fenêtre pas au premier plan), inhibition de la veille, `update_tools` (yt-dlp puis
  deno s'il n'y a aucun moteur), mise à jour hebdomadaire de NOTRE copie seulement (`auto_update`), question à la
  fermeture pendant un téléchargement.
- `ui/window.py` : champ du lien (Adw.EntryRow, Coller, Analyser ; Ctrl+V hors d'un champ ; glisser-déposer ;
  lien du presse-papiers proposé à l'ouverture), fiche (miniature, titre, Vidéo / Audio seul, qualité, format,
  sous-titres, dossier — Adw.PreferencesGroup range ses LIGNES avant les autres widgets : la fiche est un Gtk.Box),
  file (`JobRow`), bandeau si yt-dlp ou le moteur JavaScript manque. `ui/thumbs.py` : miniatures dans un fil, cache.
  `ui/preferences.py` : Général (thème, langue, dossiers, simultanés, cookies du navigateur), yt-dlp (version, moteur
  JavaScript, Installer / Mettre à jour), Fonctionnalités.
  Onglet yt-dlp (retours d'un utilisateur allemand) : liens vers les sites de yt-dlp et de deno dans le texte
  d'en-tête (Gtk.Label à balisage, `link`) ; journal façon terminal sous le bouton (comme l'installateur .deb
  d'Odysseus), caché jusqu'au premier clic : `updater.install_*(log=)` écrit chaque GET (et la redirection de
  « latest » : la vraie version), l'avancement des gros fichiers, la taille reçue, les SHA-256 attendue / obtenue,
  le chemin posé, `yt-dlp --version` ; `app.update_tools(log=)` ajoute l'erreur ou « Terminé. » (appelé depuis le
  fil → idle_add dans `PreferencesWindow._log`). Capture : `--prefs=ytdlp --update-log`.

- Liste de lecture (retours de l'utilisateur allemand) : éléments listés SOUS le bouton, à cocher (`entries_group`,
  `entry_rows`, « Tout cocher / Tout décocher », clic sur la ligne = case) ; seuls les cochés partent (`chosen`),
  bouton « Télécharger les N éléments » à jour, grisé à 0. « Demander où enregistrer » (ligne de la fiche, réglage
  `ask_location`, coupé par défaut) : un fichier → « Enregistrer sous » (`_ask_file` / `saved_as`) ; plusieurs →
  UN dossier demandé (`_ask_folder`, pas 40 fenêtres). Nom choisi = `Job.name` (sans extension : yt-dlp décide
  mp4 / mkv, l'extension tapée est remplacée par la vraie), rangé par `jobs.place_named` ; remplacement seulement
  du fichier confirmé dans la fenêtre (`Job.replace`, même chemin), sinon « nom (2) ». Testé : `test_chosen_name`,
  `liste_de_lecture` / `demander_ou_enregistrer` d'ui_smoke.

## Chasse de décembre 2026 (tests `test_hunt`, ils échouent sur la 0.4.0)

- Direct : ce qui est enregistré n'est JAMAIS jeté — coupé par une erreur (réseau) → construit quand même ; MP4 impossible
  à construire (disque plein : il faut deux fois la place) → le brut est rangé en « .ts » ; fin de session, Ctrl+C,
  fermeture → `PhemiosApp._stop_all` (directs arrêtés et construits, le reste annulé, `hold` jusqu'au bout : les
  dossiers `.phemios-*` restaient sinon dans Vidéos).
- Fermer avec un téléchargement seulement EN PAUSE : la question est posée aussi (`Queue.unfinished`).
- `--remux-video` pour les formats sans miniature possible (WebM d'un seul fichier) : yt-dlp finissait en erreur
  après avoir tout téléchargé, et la vidéo était jetée (vérifié avec le vrai yt-dlp 2026.12.12).
- Chaîne YouTube : listes de listes dépliées (`ytdlp._flat`). Nom de dossier coupé à 180 OCTETS (titres japonais).
- yt-dlp jamais remplacé (mise à jour hebdomadaire) pendant qu'il tourne : il relit son zip en route.

## Tests

```sh
python3.12 -m unittest discover -s tests            # moteur : faux yt-dlp, faux serveur de mises à jour
xvfb-run -a python3.12 tests/ui_smoke.py             # doit finir par « Aucune erreur. »
LANGUAGE=en … ; LANGUAGE=de …
python3 -m pyflakes phemios tests tools
```

`tests/fake_ytdlp.py` : faux yt-dlp (vidéo, liste de lecture, erreur, « slow », « fail »). Le vrai yt-dlp est essayé
à la main sur un fichier de download.blender.org (YouTube refuse le bac à sable : « Sign in to confirm you're not a
bot »). `tests/demo.py` : session jetable ; captures avec `home="/home/tof"` et `own=True` (copies « de Phémios »).

Captures : `LANGUAGE=fr xvfb-run -a -s "-screen 0 1400x1000x24" python3.12 tools/screenshot.py SORTIE.png [--dark]
[--size=LxH] [--card=video|audio|playlist|live] [--record] [--queue] [--prefs=general|ytdlp|features]` (vider /home/tof/Vidéos…
entre deux). README : `docs/captures/` en français (fiche, sombre = file, audio, navigateur, direct = `--card=live --record`, yt-dlp, fonctionnalites ;
préférences en 760 de large : quatre onglets) ; site : `site/img/` en anglais, sombre sauf light.png (dark, queue,
light, playlist, browser, live, ytdlp, features).

## Publication (comme Éos)

Paquet, commande et module : `phemios` (nom libre chez Debian sid et Ubuntu noble, vérifié le 28/11/2026). PPA
`ppa:nourpon/phemios` (créé par Tof) : `tools/ppa.sh` chez Tof (noble puis resolute, puis le site
par `tools/site.sh`, dossier Phemios des pages perso Free). Nouvelle version : version dans `phemios/__init__.py`,
`debian/phemios.1`, `<release>` de la fiche AppStream, entrée de `debian/changelog` (« X~noble1 », date RÉELLE —
`date -R`), commit « Version X » sur main. Depends : ffmpeg ; Recommends : yt-dlp, python3-mutagen. Site : tons
bronze / lyre (Odysseus bleu, Ithaca violet, Nausicaa orange, Calypso turquoise, Télémaque vert, Sirène corail,
Argos doré, Éos aurore) ; version dans la pastille et l'accroche ; aucune ligne de plus de 512 caractères.

## Feuille de route

1. FAIT et publié en 0.1.0 (validé par Tof) : lien, vidéo / audio, listes de lecture,
   sous-titres, file, mise à jour de yt-dlp + deno, traductions, paquet, site.
2. FAIT et publié en 0.2.0 (validé par Tof) : favori « Télécharger avec Phémios » (phemios://).
3. FAIT et publié en 0.3.0 (validé par Tof) : enregistrer un direct, l'arrêter, fichier construit.
4. FAIT et publié en 0.3.1 (validé par Tof) : liens vers yt-dlp / deno, journal de la mise à jour.
5. FAIT et publié en 0.4.0 (validé par Tof) : éléments d'une liste de lecture à cocher, « Demander où enregistrer ».
