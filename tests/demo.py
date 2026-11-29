"""Session de démonstration (tests et captures) : dossiers XDG jetables, faux yt-dlp, dossiers Vidéos / Musique,
miniatures servies par un petit serveur local (captures). À appeler AVANT d'importer Gtk."""

import http.server
import json
import os
import subprocess
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake_ytdlp.py")
COLORS = {"aurore": ("#f6b26b", "#c2577a"), "chant": ("#8f5b34", "#3d2416"), "mer": ("#1c71d8", "#0b3b6e"),
          "slow": ("#26a269", "#0f4f2f"), "fail": ("#c01c28", "#5c0a10"), "live": ("#e01b24", "#3d0a0d")}


def make(thumbs: bool = False, home: str = "", own: bool = False) -> str:
    """`home` : dossier personnel affiché (captures : /home/tof) ; `own` : copies de yt-dlp (le faux, en zipapp) et de
    deno « de Phémios », comme après la mise à jour."""
    root = tempfile.mkdtemp(prefix="phemios-demo-")
    for k, d in (("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache")):
        os.environ[k] = os.path.join(root, d)
        os.makedirs(os.environ[k], exist_ok=True)
    en = os.environ.get("LANGUAGE", "").startswith("en")
    base = home or root
    videos = os.path.join(base, "Videos" if en else "Vidéos")
    music = os.path.join(base, "Music" if en else "Musique")
    os.makedirs(videos, exist_ok=True)
    os.makedirs(music, exist_ok=True)
    os.makedirs(os.path.join(root, "config", "phemios"))
    with open(os.path.join(root, "config", "phemios", "settings.json"), "w") as fh:
        json.dump({"video_dir": videos, "audio_dir": music, "features": {"clipboard": False}}, fh)
    os.chmod(FAKE, 0o755)
    if own:
        import zipfile
        bindir = os.path.join(root, "data", "phemios", "bin")
        os.makedirs(bindir)
        with zipfile.ZipFile(os.path.join(bindir, "yt-dlp"), "w") as z:
            z.writestr("__main__.py", f"import runpy\nrunpy.run_path({FAKE!r}, run_name='__main__')\n")
        with open(os.path.join(bindir, "deno"), "w") as fh:
            fh.write("#!/bin/sh\necho deno 2.6.0\n")
        os.chmod(os.path.join(bindir, "deno"), 0o755)
    else:
        os.environ["PHEMIOS_YTDLP"] = FAKE
    os.environ["FAKE_YTDLP_LOG"] = os.path.join(root, "calls.log")
    if thumbs:
        os.environ["FAKE_THUMB_BASE"] = _serve_thumbs(root)
    return root


def _serve_thumbs(root: str) -> str:
    folder = os.path.join(root, "thumbs")
    os.makedirs(folder)
    for k, (a, b) in COLORS.items():
        subprocess.run(["convert", "-size", "640x360", f"gradient:{a}-{b}", "-swirl", "60",
                        os.path.join(folder, f"{k}.jpg")], check=True)

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=folder, **kw)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["no_proxy"] = os.environ.get("no_proxy", "") + ",127.0.0.1"
    return f"http://127.0.0.1:{srv.server_port}"
