"""Miniatures des vidéos : téléchargées dans un fil (5 Mo au plus), gardées dans ~/.cache/phemios/thumbs, rendues
en Gdk.Texture dans la boucle GLib. Une seule lecture à la fois par adresse ; les plus récentes d'abord."""

from __future__ import annotations

import hashlib
import os
import threading
import urllib.request
from typing import Callable

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib  # noqa: E402

LIMIT = 5 * 1024 * 1024
_textures: dict[str, Gdk.Texture] = {}
_waiting: dict[str, list] = {}
_lock = threading.Lock()


def cache_dir() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "phemios", "thumbs")


def _fetch(url: str) -> bytes:
    path = os.path.join(cache_dir(), hashlib.sha1(url.encode()).hexdigest())
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        pass
    req = urllib.request.Request(url, headers={"User-Agent": "Phemios"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise OSError("too big")
    try:
        os.makedirs(cache_dir(), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except OSError:
        pass
    return data


def load(url: str, cb: Callable[[Gdk.Texture], None]):
    """`cb(texture)` dans la boucle GLib quand la miniature est prête (jamais si elle échoue)."""
    if not url or not url.startswith(("http://", "https://")):
        return
    tex = _textures.get(url)
    if tex is not None:
        cb(tex)
        return
    with _lock:
        if url in _waiting:
            _waiting[url].append(cb)
            return
        _waiting[url] = [cb]

    def work():
        tex = None
        try:
            tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(_fetch(url)))
        except (OSError, GLib.Error, ValueError):
            tex = None

        def deliver():
            with _lock:
                cbs = _waiting.pop(url, [])
            if tex is not None:
                _textures[url] = tex
                for c in cbs:
                    c(tex)
            return False
        GLib.idle_add(deliver)
    threading.Thread(target=work, daemon=True).start()
