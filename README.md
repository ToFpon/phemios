# Phémios

Download audio and video from websites, on GNOME, in GTK4 / libadwaita — paste a link, keep the video or just the
music. Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp).

![Phémios](docs/captures/sombre.png)

- **Paste or drag a link** (YouTube, PeerTube, Vimeo, SoundCloud, Bandcamp and hundreds of other websites): title,
  thumbnail and duration first.
- **Video** up to 4K, with subtitles in your language, or **audio only** in MP3, M4A or Opus, with tags and cover.
- **Playlists** downloaded item by item into their own folder; tick the items you want.
- **Ask where to save** (optional): a Save As dialog for each file, a folder for a playlist.
- **Live streams recorded**: “Record”, then “Stop” when you like; Phémios builds the MP4 (or the audio) right away.
- **Download queue** with progress, pause, cancel and retry; finished files never overwrite yours (“Title (2).mp4”).
- **From the browser**, without any extension: drag the “Download with Phémios” button (Preferences → Browser)
  onto the bookmarks bar, then click it on any video page. Works in Firefox (deb or snap), Chrome, Chromium, Brave…
- **yt-dlp kept up to date**: websites change often and an old yt-dlp stops working. Phémios can keep its own copy
  (official release, checksum verified) in your home folder, without administrator rights, plus **deno**, the
  JavaScript engine YouTube now needs. The system's yt-dlp is never touched; Preferences → yt-dlp shows a log of
  each update (downloads, checksums, location).
- Downloads side by side (1 to 4), a notification at the end, no sleep while downloading, a copied link offered when
  the window opens, and your browser's cookies for videos that need you to be signed in.

Website: https://tofmicro.pages-perso.free.fr/Phemios/

## Install

Ubuntu 24.04 / 26.04, Zorin OS 18, Linux Mint 22:

```sh
sudo add-apt-repository ppa:nourpon/phemios
sudo apt update && sudo apt install phemios
```

Other Debian-based distributions (Debian 13…): the .deb of the GitHub Releases, `sudo apt install ./phemios_*_all.deb`.

From the sources: `bin/phemios` (needs python3-gi, GTK 4.14, libadwaita 1.5, ffmpeg).

Only download what you are allowed to keep.

## License

GPL-3.0-or-later. yt-dlp: Unlicense; deno: MIT.

---

# Phémios (français)

Télécharger l'audio et la vidéo des sites, sous GNOME, en GTK4 / libadwaita : on colle un lien, on garde la vidéo
ou seulement la musique. Avec [yt-dlp](https://github.com/yt-dlp/yt-dlp).

![Un lien analysé](docs/captures/fiche.png)

- **Coller ou glisser un lien** (YouTube, PeerTube, Vimeo, SoundCloud, Bandcamp et des centaines d'autres sites) :
  titre, miniature et durée d'abord.
- **Vidéo** jusqu'en 4K, avec les sous-titres dans votre langue, ou **audio seul** en MP3, M4A ou Opus, avec
  étiquettes et pochette.
- **Listes de lecture** téléchargées élément par élément, dans leur propre dossier ; on coche ceux qu'on veut.
- **Demander où enregistrer** (au choix) : « Enregistrer sous » pour chaque fichier, un dossier pour une liste.
- **Directs enregistrés** : « Enregistrer », puis « Arrêter » quand vous voulez ; Phémios construit aussitôt le MP4
  (ou l'audio).
- **File de téléchargements** avec progression, pause, annulation et nouvel essai ; un fichier fini n'écrase jamais
  les vôtres (« Titre (2).mp4 »).
- **Depuis le navigateur**, sans extension : glissez le bouton « Télécharger avec Phémios » (Préférences →
  Navigateur) dans la barre des favoris, puis cliquez-le sur la page d'une vidéo. Firefox (deb ou snap), Chrome,
  Chromium, Brave…
- **yt-dlp tenu à jour** : les sites changent souvent et un vieux yt-dlp ne marche plus. Phémios peut garder sa propre
  copie (version officielle, empreinte vérifiée) dans votre dossier personnel, sans droits d'administrateur, avec
  **deno**, le moteur JavaScript que YouTube demande désormais. Le yt-dlp du système n'est jamais touché ;
  Préférences → yt-dlp montre le journal de chaque mise à jour (téléchargements, empreintes, emplacement).
- Téléchargements côte à côte (1 à 4), une notification à la fin, pas de mise en veille pendant un téléchargement,
  un lien copié proposé à l'ouverture, et les cookies de votre navigateur pour les vidéos qui demandent d'être
  connecté.

| Audio seul | Depuis le navigateur |
|---|---|
| ![Audio seul](docs/captures/audio.png) | ![Navigateur](docs/captures/navigateur.png) |

![Un direct en cours d'enregistrement](docs/captures/direct.png)

```sh
sudo add-apt-repository ppa:nourpon/phemios
sudo apt update && sudo apt install phemios
```

Ne téléchargez que ce que vous avez le droit de garder.
