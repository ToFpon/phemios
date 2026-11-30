"""Mise à jour de yt-dlp (et installation de deno, le moteur JavaScript que YouTube demande) dans
`~/.local/share/phemios/bin`, sans droits d'administrateur. Entorse voulue par Tof à « paquets apt seulement » :
le yt-dlp d'apt vieillit vite et YouTube le casse.

Binaires OFFICIELS seulement (versions de GitHub de yt-dlp et de deno), empreinte SHA-256 vérifiée contre celle que
le projet publie à côté ; écrits sous un nom caché, fsync, puis `os.replace` : un téléchargement coupé ne laisse
jamais un programme à moitié écrit. Le zipapp de yt-dlp demande Python ≥ 3.9 (Ubuntu 24.04 : 3.12).
"""

from __future__ import annotations

import hashlib
import io
import os
import platform
import re
import tempfile
import urllib.request
import zipfile
from typing import Callable, Optional

from . import ytdlp
from ..i18n import tr

YTDLP_BASE = "https://github.com/yt-dlp/yt-dlp/releases/latest"
DENO_BASE = "https://github.com/denoland/deno/releases/latest"
MAX_BYTES = 200 * 1024 * 1024
TIMEOUT = 60
USER_AGENT = "Phemios (yt-dlp updater)"

Progress = Callable[[float], None]           # 0..1
Log = Callable[[str], None]                  # texte (avec ses fins de ligne) du journal montré dans les Préférences


class UpdateError(Exception):
    pass


def _open(url: str):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=TIMEOUT)


def _say(log: Optional[Log], text: str):
    if log is not None:
        log(text)


def _size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n / 1e3:.0f} kB"


def fetch(url: str, progress: Optional[Progress] = None, limit: int = MAX_BYTES, log: Optional[Log] = None) -> bytes:
    _say(log, f"GET {url}\n")
    try:
        with _open(url) as r:
            total = int(r.headers.get("Content-Length") or 0)
            if r.geturl() != url:
                _say(log, f"  → {r.geturl().split('?')[0]}\n")
            step = 0
            buf = io.BytesIO()
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                buf.write(chunk)
                if buf.tell() > limit:
                    raise UpdateError("too big")
                if progress and total:
                    progress(min(1.0, buf.tell() / total))
                if log is not None and total >= 4 * 1024 * 1024:     # avancement des gros fichiers seulement
                    while step < 9 and buf.tell() >= (step + 1) * total / 10:
                        step += 1
                        log(f"{'  ' if step == 1 else ' '}{step * 10} %")
            if step:
                _say(log, " 100 %\n")
            _say(log, "  " + tr("{size} reçus").format(size=_size(buf.tell())) + "\n")
            return buf.getvalue()
    except OSError as e:                 # URLError, HTTPError, délai
        raise UpdateError(str(getattr(e, "reason", e))) from None


def latest_tag(base: str = YTDLP_BASE) -> str:
    """Dernière version publiée (l'adresse « latest » redirige vers « …/tag/2026.11.23 »)."""
    try:
        with _open(base) as r:
            final = r.geturl()
    except OSError as e:
        raise UpdateError(str(getattr(e, "reason", e))) from None
    m = re.search(r"/tag/([^/?#]+)", final)
    if not m:
        raise UpdateError("no tag")
    return m.group(1).lstrip("v")


def expected_sum(sums: str, name: str) -> str:
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    raise UpdateError(f"no checksum for {name}")


def _check(data: bytes, digest: str, log: Optional[Log] = None):
    got = hashlib.sha256(data).hexdigest()
    _say(log, tr("SHA-256 attendu : {sum}").format(sum=digest) + "\n")
    _say(log, tr("SHA-256 obtenu : {sum}").format(sum=got) + "\n")
    if got != digest:
        raise UpdateError("checksum mismatch")
    _say(log, "  " + tr("Empreinte vérifiée ✓") + "\n")


def _install(data: bytes, name: str, log: Optional[Log] = None) -> str:
    folder = ytdlp.bin_dir()
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{name}-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o755)
        target = os.path.join(folder, name)
        os.replace(tmp, target)
        _say(log, tr("Installé : {path}").format(path=target) + "\n")
        return target
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def install_ytdlp(progress: Optional[Progress] = None, base: str = YTDLP_BASE, log: Optional[Log] = None) -> str:
    """Télécharge, vérifie et pose le yt-dlp officiel ; renvoie sa version."""
    sums = fetch(f"{base}/download/SHA2-256SUMS", limit=1024 * 1024, log=log).decode("utf-8", "replace")
    digest = expected_sum(sums, "yt-dlp")
    data = fetch(f"{base}/download/yt-dlp", progress, log=log)
    _check(data, digest, log)
    if not data.startswith(b"#!") or b"PK" not in data[:4096]:
        raise UpdateError("not a zipapp")
    target = _install(data, "yt-dlp", log)
    v = ytdlp.version()
    _say(log, f"$ {os.path.basename(target)} --version\n{v or '?'}\n")
    if not v:
        raise UpdateError("does not run")
    return v


def deno_asset() -> str:
    arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}.get(
        platform.machine().lower())
    if arch is None:
        raise UpdateError(f"no deno for {platform.machine()}")
    return f"deno-{arch}-unknown-linux-gnu.zip"


def install_deno(progress: Optional[Progress] = None, base: str = DENO_BASE, log: Optional[Log] = None) -> str:
    """Télécharge, vérifie et pose deno (moteur JavaScript de yt-dlp pour YouTube) ; renvoie son chemin."""
    asset = deno_asset()
    digest = expected_sum(fetch(f"{base}/download/{asset}.sha256sum", limit=64 * 1024, log=log).decode(
        "utf-8", "replace"), asset)
    data = fetch(f"{base}/download/{asset}", progress, log=log)
    _check(data, digest, log)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            binary = z.read("deno")
    except (zipfile.BadZipFile, KeyError):
        raise UpdateError("bad zip") from None
    return _install(binary, "deno", log)


def remove_own():
    """Revenir au yt-dlp du système : nos copies retirées."""
    for name in ("yt-dlp", "deno"):
        try:
            os.remove(os.path.join(ytdlp.bin_dir(), name))
        except FileNotFoundError:
            pass
