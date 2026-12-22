"""yt-dlp vu par Phémios (sans GTK) : où le trouver, avec quel moteur JavaScript, analyser un lien, et les arguments
d'un téléchargement.

- Programme : `PHEMIOS_YTDLP` (tests), sinon NOTRE copie (`~/.local/share/phemios/bin/yt-dlp`, mise à jour par le
  bouton des Préférences : celle d'apt vieillit vite, YouTube change souvent), sinon celle du système.
  Notre copie est le zipapp officiel : lancée par CE Python (`sys.executable`), jamais par le premier « python3 » du
  PATH.
- YouTube demande un moteur JavaScript (yt-dlp ≥ 2025.11) : deno (le défaut de yt-dlp ; notre copie, installée par
  le même bouton, sinon celui du système), sinon node ≥ 20, sinon bun. Le node d'Ubuntu 24.04 (18) est trop vieux.
- Toujours `--ignore-config` : un fichier de configuration de l'utilisateur (« -o … ») ne doit rien changer ici.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional

TIMEOUT = 120
PROGRESS = "PHEMIOS"
FILE_MARK = "PHEMIOS-FILE "
STAGE_MARK = "PHEMIOS-STAGE"         # téléchargé, assemblage / conversion en cours


class YtdlpError(Exception):
    pass


def data_dir() -> str:
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "phemios")


def bin_dir() -> str:
    return os.path.join(data_dir(), "bin")


def own_ytdlp() -> Optional[str]:
    p = os.path.join(bin_dir(), "yt-dlp")
    return p if os.path.isfile(p) else None


def own_deno() -> Optional[str]:
    p = os.path.join(bin_dir(), "deno")
    return p if os.path.isfile(p) and os.access(p, os.X_OK) else None


def program() -> Optional[list[str]]:
    """La commande qui lance yt-dlp, ou None s'il n'y en a pas."""
    forced = os.environ.get("PHEMIOS_YTDLP")
    if forced:
        return [forced]
    own = own_ytdlp()
    if own:
        return [sys.executable, own]
    system = shutil.which("yt-dlp")
    return [system] if system else None


def source() -> str:
    """« own » (notre copie), « system », « none »."""
    if os.environ.get("PHEMIOS_YTDLP"):
        return "system"
    if own_ytdlp():
        return "own"
    return "system" if shutil.which("yt-dlp") else "none"


def _run(args: list[str], timeout: float = TIMEOUT) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, env=env,
                          stdin=subprocess.DEVNULL)


def version() -> Optional[str]:
    cmd = program()
    if cmd is None:
        return None
    try:
        r = _run(cmd + ["--version"], timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.strip().splitlines()
    return out[-1] if r.returncode == 0 and out else None


def _node_major(path: str) -> int:
    try:
        r = _run([path, "--version"], timeout=10)
        m = re.match(r"v(\d+)", r.stdout.strip())
        return int(m.group(1)) if m else 0
    except (OSError, subprocess.SubprocessError):
        return 0


def js_runtime() -> tuple[str, str]:
    """(nom, chemin) du moteur JavaScript que yt-dlp utilisera, ou ("", "")."""
    own = own_deno()
    if own:
        return "deno", own
    for name in ("deno", "node", "nodejs", "bun"):
        p = shutil.which(name)
        if not p:
            continue
        if name in ("node", "nodejs") and _node_major(p) < 20:
            continue
        return ("node" if name == "nodejs" else name), p
    return "", ""


def js_args() -> list[str]:
    name, path = js_runtime()
    if not name:
        return []
    return ["--js-runtimes", f"{name}:{path}"]


def common_args(cookies: str = "") -> list[str]:
    args = ["--ignore-config", "--no-colors"] + js_args()
    if cookies:
        args += ["--cookies-from-browser", cookies]
    return args


# ------------------------------------------------------------------ analyser un lien

@dataclass
class Info:
    url: str
    title: str = ""
    uploader: str = ""
    duration: float = 0.0
    thumbnail: str = ""
    extractor: str = ""
    playlist: bool = False
    live: bool = False              # direct en cours : enregistré jusqu'à « Arrêter »
    upcoming: bool = False          # direct programmé, pas encore commencé
    entries: list = field(default_factory=list)     # [Info] des éléments d'une liste de lecture


def _best_thumb(d: dict) -> str:
    if d.get("thumbnail"):
        return d["thumbnail"]
    thumbs = [t for t in d.get("thumbnails") or [] if t.get("url")]
    return thumbs[-1]["url"] if thumbs else ""


def _info_of(d: dict, fallback_url: str) -> Info:
    url = d.get("webpage_url") or d.get("original_url") or d.get("url") or fallback_url
    return Info(url=url, title=d.get("title") or d.get("id") or url, uploader=d.get("uploader") or d.get("channel")
                or "", duration=float(d.get("duration") or 0), thumbnail=_best_thumb(d),
                extractor=d.get("extractor_key") or d.get("ie_key") or "",
                live=bool(d.get("is_live")) or d.get("live_status") == "is_live",
                upcoming=d.get("live_status") == "is_upcoming")


def _flat(d: dict) -> list:
    """Éléments d'une liste ; une chaîne YouTube est une liste de listes (Vidéos, Directs, Shorts) : dépliée, sinon
    chaque onglet passait pour UN élément et partait en entier dans un seul téléchargement."""
    out = []
    for e in d.get("entries") or []:
        if isinstance(e, dict):
            out += _flat(e) if e.get("entries") else [e]
    return out


def parse_probe(text: str, url: str) -> Info:
    try:
        d = json.loads(text)
    except ValueError:
        raise YtdlpError("bad json") from None
    if not isinstance(d, dict):
        raise YtdlpError("bad json")
    if d.get("_type") == "playlist" or "entries" in d:
        info = _info_of(d, url)
        info.url = url
        info.playlist = True
        info.entries = [e for e in map(lambda e: _info_of(e, ""), _flat(d)) if e.url]
        if not info.thumbnail and info.entries:
            info.thumbnail = info.entries[0].thumbnail
        return info
    return _info_of(d, url)


def last_error(text: str) -> str:
    errs = [ln[len("ERROR:"):].strip() for ln in text.splitlines() if ln.startswith("ERROR:")]
    if errs:
        return errs[-1]
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def probe(url: str, cookies: str = "") -> Info:
    cmd = program()
    if cmd is None:
        raise YtdlpError("missing")
    try:
        r = _run(cmd + common_args(cookies) + ["-J", "--flat-playlist", "--no-warnings", "--", url])
    except subprocess.TimeoutExpired:
        raise YtdlpError("timeout") from None
    except OSError as e:
        raise YtdlpError(str(e)) from None
    if r.returncode != 0:
        raise YtdlpError(last_error(r.stderr) or f"yt-dlp: {r.returncode}")
    return parse_probe(r.stdout, url)


SCHEME = "phemios"


def bookmarklet() -> str:
    """Favori « Télécharger avec Phémios » : ouvre phemios://download?url=<page affichée> (le navigateur demande la
    première fois d'ouvrir Phémios). Sans extension ni boutique : marche dans tous les navigateurs, snap et Flatpak
    compris."""
    return ("javascript:(function(){location.href='" + SCHEME + "://download?url='"
            "+encodeURIComponent(location.href);})();")


def from_scheme(uri: str) -> str:
    """Adresse à télécharger d'un lien phemios://download?url=… (ou phemios:https://…) ; "" si ce n'en est pas un
    ou si l'adresse n'est pas en http(s)."""
    from urllib.parse import parse_qs, unquote, urlsplit
    uri = (uri or "").strip()
    if not uri.lower().startswith(SCHEME + ":"):
        return ""
    rest = uri[len(SCHEME) + 1:]
    if rest.startswith("//"):
        parts = urlsplit(uri)
        url = (parse_qs(parts.query).get("url") or [""])[0]
    else:
        url = unquote(rest)
    return url if looks_like_url(url) else ""


def looks_like_url(text: str) -> bool:
    text = text.strip()
    return bool(re.match(r"^https?://\S+$", text)) and len(text) < 4096


# ------------------------------------------------------------------ télécharger

@dataclass
class Options:
    kind: str = "video"             # video, audio
    quality: str = "best"           # best, 2160, 1440, 1080, 720, 480
    audio_format: str = "mp3"       # mp3, m4a, opus
    subtitles: bool = False
    sub_langs: str = "en"           # « fr.*,en.* »
    cookies: str = ""
    live: bool = False              # direct : flux MPEG-TS par ffmpeg, construit par Phémios à l'arrêt


QUALITIES = ("best", "2160", "1440", "1080", "720", "480")
AUDIO_FORMATS = ("mp3", "m4a", "opus")
NO_THUMB = ("webm", "avi", "flv", "ogv", "wmv", "3gp", "ts")


def download_args(opts: Options, url: str, workdir: str) -> list[str]:
    """Arguments de yt-dlp pour UN élément, écrit dans `workdir` (dossier caché, rangé ensuite par nous)."""
    if opts.live:
        return live_args(opts, url, workdir)
    args = common_args(opts.cookies) + [
        # --print rend yt-dlp silencieux : --progress garde la progression (vérifié avec yt-dlp 2026.11.23)
        "--newline", "--progress", "--no-playlist", "--no-mtime", "--continue",
        "--progress-template",
        f"download:{PROGRESS} %(progress.status)s %(progress.downloaded_bytes)s %(progress.total_bytes)s "
        f"%(progress.total_bytes_estimate)s %(progress.speed)s %(progress.eta)s",
        "--print", f"post_process:{STAGE_MARK}",
        "--print", f"after_move:{FILE_MARK}%(filepath)s",
        "-P", workdir, "-o", "%(title).180B.%(ext)s", "--embed-metadata",
    ]
    if opts.kind == "audio":
        fmt = opts.audio_format if opts.audio_format in AUDIO_FORMATS else "mp3"
        args += ["-f", "ba/b", "-x", "--audio-format", fmt, "--audio-quality", "0"]
        if fmt in ("mp3", "m4a"):
            args += ["--embed-thumbnail"]
    else:
        args += ["-f", "bv*+ba/b", "--merge-output-format", "mp4/mkv", "--embed-thumbnail",
                 # fichier unique dans un format sans miniature possible (WebM…) : yt-dlp finissait en erreur et la
                 # vidéo, entièrement téléchargée, était jetée → rangée en MKV, sans réencodage
                 "--remux-video", "/".join(f"{e}>mkv" for e in NO_THUMB)]
        if opts.quality in QUALITIES and opts.quality != "best":
            args += ["-S", f"res:{opts.quality}"]
        if opts.subtitles:
            args += ["--write-subs", "--sub-langs", opts.sub_langs, "--embed-subs"]
    return args + ["--", url]


def live_args(opts: Options, url: str, workdir: str) -> list[str]:
    """Direct : ffmpeg écrit du MPEG-TS (lisible même coupé net), sans « .part » ; rien après coup chez yt-dlp —
    Phémios construit lui-même le MP4 / l'audio à l'arrêt (`build_recording`). Progression : taille du fichier, lue
    par Phémios (le téléchargeur ffmpeg n'en donne pas)."""
    args = common_args(opts.cookies) + [
        "--newline", "--no-playlist", "--no-part", "--no-mtime",
        "--downloader", "ffmpeg", "--hls-use-mpegts",
        # flux combiné, sinon image + son, sinon le meilleur annoncé : certains sites de direct (Chaturbate,
        # retour de Tof) n'annoncent pas leurs flux comme « image + son » et « -f b » seul répondait
        # « Requested format is not available »
        "-P", workdir, "-o", "%(title).180B.%(ext)s", "-f", "b/bv*+ba/bv*/ba/best",
    ]
    if opts.kind == "video" and opts.quality in QUALITIES and opts.quality != "best":
        args += ["-S", f"res:{opts.quality}"]
    return args + ["--", url]


AUDIO_CODECS = {"mp3": ["-c:a", "libmp3lame", "-q:a", "2"], "m4a": ["-c:a", "aac", "-b:a", "192k"],
                "opus": ["-c:a", "libopus", "-b:a", "160k"]}


def build_recording(src: str, opts: Options, out_stem: str) -> str:
    """Fichier final d'un direct enregistré : MP4 sans réencodage (repli MKV), ou l'audio au format choisi (M4A : copie
    du son AAC d'abord, réencodé sinon). Écrit à côté de `src` ; renvoie son chemin."""
    if opts.kind == "audio":
        fmt = opts.audio_format if opts.audio_format in AUDIO_FORMATS else "mp3"
        tries = ([["-vn", "-c:a", "copy"]] if fmt == "m4a" else []) + [["-vn"] + AUDIO_CODECS[fmt]]
        exts = [fmt] * len(tries)
    else:
        tries = [["-map", "0", "-c", "copy", "-movflags", "+faststart"], ["-map", "0", "-c", "copy"]]
        exts = ["mp4", "mkv"]
    last = ""
    for extra, ext in zip(tries, exts):
        out = f"{out_stem}.{ext}"
        try:
            r = _run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", src] + extra + [out], timeout=3600)
        except (OSError, subprocess.SubprocessError) as e:
            last = str(e)
            continue
        if r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0:
            return out
        last = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"ffmpeg: {r.returncode}"
        try:
            os.remove(out)
        except OSError:
            pass
    raise YtdlpError(last or "ffmpeg")


@dataclass
class Progress:
    status: str = ""
    downloaded: float = 0.0
    total: float = 0.0
    speed: float = 0.0
    eta: float = -1.0

    @property
    def fraction(self) -> float:
        return min(1.0, self.downloaded / self.total) if self.total > 0 else 0.0


def _num(v: str) -> float:
    try:
        return float(v)
    except ValueError:
        return 0.0


def parse_progress(line: str) -> Optional[Progress]:
    if not line.startswith(PROGRESS + " "):
        return None
    parts = line.split()
    if len(parts) < 7:
        return None
    _m, status, done, total, estimate, speed, eta = parts[:7]
    p = Progress(status=status, downloaded=_num(done), total=_num(total) or _num(estimate), speed=_num(speed),
                 eta=_num(eta) if eta not in ("NA", "None") else -1.0)
    return p


POSTPROCESS = ("[Merger]", "[ExtractAudio]", "[EmbedThumbnail]", "[Metadata]", "[FFmpeg", "[VideoConvertor]",
               "[VideoRemuxer]", "[EmbedSubtitle]", "[MoveFiles]", "[FixupM3u8]", "[Fixup")


def is_postprocess(line: str) -> bool:
    return line.startswith(POSTPROCESS)
