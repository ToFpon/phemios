"""Capture de la fenêtre sur la session de démonstration (tests/demo.py : faux yt-dlp, miniatures locales), sous Xvfb :

    xvfb-run -a -s "-screen 0 1400x1000x24" python3.12 tools/screenshot.py SORTIE.png [--dark] [--size=LxH]
        [--card=video|audio|playlist|live] [--record] [--queue] [--empty] [--prefs=general|ytdlp|features] [--update-log] [--delay=MS]
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import demo  # noqa: E402

opts = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "1") for a in sys.argv[2:] if a.startswith("--"))
demo.make(thumbs=True, home="/home/tof", own=True)
_size = opts.get("size", "760x820").split("x")

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from phemios.app import PhemiosApp  # noqa: E402
from phemios.backend import jobs as jb, ytdlp  # noqa: E402
from phemios.settings import settings  # noqa: E402

settings["window_width"], settings["window_height"] = int(_size[0]), int(_size[1])
out = sys.argv[1]
app = PhemiosApp()


def shoot(win):
    target = getattr(app, "_shot_target", None) or win
    snap = Gtk.WidgetPaintable.new(target)
    width, height = target.get_width(), target.get_height()
    s = Gtk.Snapshot()
    snap.snapshot(s, width, height)
    tex = target.get_native().get_renderer().render_texture(s.to_node(), None)
    tex.save_to_png(out)
    print(out, width, "x", height)
    app._quitting = True
    app.queue.cancel_all()
    app.quit()
    return False


def queue_scene(win):
    """Un fini, un en cours, un en pause, un en échec."""
    base = os.environ["FAKE_THUMB_BASE"]
    music = settings["audio_dir"]
    videos = settings["video_dir"]
    settings["parallel"] = 4
    for k, title, kind in (("aurore", "L'aurore aux doigts de rose", "audio"), ("fail", "Un chant interrompu", "video"),
                           ("slow2", "Le chant de Phémios", "video"), ("slow", "Une très longue épopée", "video")):
        url = f"https://example.test/watch?v={k}"
        thumb = f"{base}/{'slow' if k == 'slow2' else k}.jpg"
        app.queue.add(jb.Job(url, title, music if kind == "audio" else videos,
                             ytdlp.Options(kind=kind, audio_format="mp3"), thumbnail=thumb,
                             uploader="Aède d'Ithaque", duration=245))

    def pause_one():
        for j in app.queue.jobs:
            if "slow2" in j.url and j.state == jb.RUNNING and j.progress.downloaded > 0:
                j.pause()
                return False
        return True
    GLib.timeout_add(100, pause_one)


def ready(win):
    card = opts.get("card")
    if card:
        win.url_row.set_text({"playlist": "https://example.test/playlist",
                              "live": "https://example.test/watch?v=live"}.get(card, "https://example.test/watch?v=chant"))
        if card == "audio":
            win.audio_toggle.set_active(True)
        win.analyse()
        if "record" in opts:                    # direct : enregistrement lancé, carte d'un nouveau lien par-dessus
            GLib.timeout_add(1500, lambda: (win.download(), False)[1])
    if "queue" in opts:
        queue_scene(win)
    if "prefs" in opts:
        from phemios.ui.preferences import PreferencesWindow
        p = PreferencesWindow(win)
        p.set_default_size(int(_size[0]), int(_size[1]))
        p.set_visible_page_name(opts["prefs"])
        p.present()
        app._shot_target = p
        if "update-log" in opts:                # journal d'une mise à jour (vraie suite d'appels, faux réseau)
            p.log_scroll.set_visible(True)
            p._log(update_sample(p))
    GLib.timeout_add(int(opts.get("delay", "2500")), shoot, win)
    return False


def update_sample(p) -> str:
    from phemios.backend import updater
    from phemios.i18n import tr
    base, home = "https://github.com/yt-dlp/yt-dlp/releases", "/home/tof/.local/share/phemios/bin"
    digest = "8a1f0c3e9d6b47f25e0a1c9b3d7f64e2a5c8b0d1e4f7a3c6b9d2e5f8a1b4c7d0"
    lines = [f"GET {base}/latest/download/SHA2-256SUMS\n", f"  → {base}/download/2026.11.23/SHA2-256SUMS\n",
             "  " + tr("{size} reçus").format(size=updater._size(2900)) + "\n",
             f"GET {base}/latest/download/yt-dlp\n", f"  → {base}/download/2026.11.23/yt-dlp\n",
             "  10 % 20 % 30 % 40 % 50 % 60 % 70 % 80 % 90 % 100 %\n",
             "  " + tr("{size} reçus").format(size=updater._size(3_201_000)) + "\n",
             tr("SHA-256 attendu : {sum}").format(sum=digest) + "\n",
             tr("SHA-256 obtenu : {sum}").format(sum=digest) + "\n", "  " + tr("Empreinte vérifiée ✓") + "\n",
             tr("Installé : {path}").format(path=home + "/yt-dlp") + "\n", "$ yt-dlp --version\n2026.11.23\n",
             "\n" + tr("Terminé.") + "\n"]
    return "".join(lines)


def start(_a, win):
    if "dark" in opts:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    if getattr(app, "_started", False):
        return
    app._started = True
    GLib.timeout_add(400, ready, win)


app.connect("window-added", start)
app.run([sys.argv[0]])
