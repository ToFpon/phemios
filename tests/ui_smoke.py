"""Interface de Phémios avec un faux yt-dlp (tests/fake_ytdlp.py). Doit finir par « Aucune erreur. »

    xvfb-run -a python3.12 tests/ui_smoke.py
    LANGUAGE=en xvfb-run -a python3.12 tests/ui_smoke.py
"""

import json
import os
import shutil
import sys
import threading
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import demo  # noqa: E402

TMP = demo.make()

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from phemios import features  # noqa: E402
from phemios.app import PhemiosApp  # noqa: E402
from phemios.backend import jobs as jb, ytdlp  # noqa: E402
from phemios.i18n import tr  # noqa: E402
from phemios.settings import settings  # noqa: E402
from phemios.ui import window as uiw  # noqa: E402

VIDEOS, MUSIC = settings["video_dir"], settings["audio_dir"]
notified = []
errors: list = []
app = PhemiosApp()
app.send_notification = lambda nid, n: notified.append(nid)        # pas de serveur de notifications sous Xvfb
steps = []
last_toast = []
_orig_toast = uiw.toast


def _spy_toast(widget, text, button="", callback=None, timeout=4):
    last_toast.append(text)
    _orig_toast(widget, text, button, callback, timeout)


uiw.toast = _spy_toast
alerts = []
_orig_alert = uiw.alert


def _spy_alert(parent, heading, body="", **kw):
    alerts.append((heading, body))
    return _orig_alert(parent, heading, body, **kw)


uiw.alert = _spy_alert


def step(fn):
    steps.append(fn)
    return fn


class Wait:
    def __init__(self, seconds=0.3, until=None):
        self.seconds, self.until = seconds, until


def check(cond, msg):
    if cond:
        print("✓", msg)
    else:
        errors.append("ÉCHEC : " + msg)
        print("✗", msg)


def calls():
    with open(os.environ["FAKE_YTDLP_LOG"], encoding="utf-8") as fh:
        return [json.loads(ln) for ln in fh]


CRITICALS = []
_err_r, _err_w = os.pipe()
_err_orig = os.dup(2)
os.dup2(_err_w, 2)


def _tee():
    with os.fdopen(_err_r, "rb", 0) as f:
        for line in iter(f.readline, b""):
            os.write(_err_orig, line)
            if (b"-CRITICAL **" in line or b"-WARNING **" in line) and b"a11y" not in line:
                CRITICALS.append(line.decode("utf-8", "replace").strip())


threading.Thread(target=_tee, daemon=True).start()


@step
def accueil(win):
    check(win.empty.get_visible() and not win.card.get_visible() and not win.queue_group.get_visible(),
          "accueil : « Collez un lien »")
    check(not win.banner.get_revealed() or not ytdlp.js_runtime()[0], "bandeau seulement s'il manque quelque chose")
    win.url_row.set_text("bonjour")
    check(not win.go_button.get_sensitive(), "pas un lien : « Analyser » grisé")
    yield Wait(0.1)


@step
def analyser_video(win):
    win.url_row.set_text("https://example.test/watch?v=aurore")
    check(win.go_button.get_sensitive(), "lien : « Analyser » actif")
    win.analyse()
    yield Wait(5, until=lambda: win.card.get_visible())
    check(win.card.get_visible() and win.card_title.get_label() == "L'aurore aux doigts de rose",
          "analyse : fiche avec le titre")
    check("Aède d'Ithaque" in win.card_sub.get_label(), "fiche : chaîne et durée")
    check(win.empty.get_visible() is False, "accueil caché")
    win.video_toggle.set_active(True)
    yield Wait(0.1)
    check(win.quality_row.get_visible() and not win.format_row.get_visible(), "vidéo : qualité, pas de format audio")
    check(win.dest_row.get_subtitle() == VIDEOS, "vidéo : dossier Vidéos")
    win.audio_toggle.set_active(True)
    yield Wait(0.1)
    check(win.format_row.get_visible() and not win.quality_row.get_visible() and not win.subs_row.get_visible(),
          "audio seul : format, pas de qualité ni de sous-titres")
    check(win.dest_row.get_subtitle() == MUSIC and settings["kind"] == "audio", "audio : dossier Musique, retenu")
    win.download()
    yield Wait(8, until=lambda: app.queue.jobs and app.queue.jobs[-1].state == jb.DONE)
    job = app.queue.jobs[-1]
    check(job.state == jb.DONE and os.listdir(MUSIC) == ["L'aurore aux doigts de rose.mp3"],
          f"téléchargé en MP3 dans Musique : {os.listdir(MUSIC)}")
    check(not win.card.get_visible() and win.url_row.get_text() == "", "fiche refermée, champ vidé")
    row = win.rows[job.id]
    check(row.open.get_visible() and row.folder.get_visible() and row.remove.get_visible()
          and not row.cancel.get_visible(), "ligne finie : Ouvrir, Afficher dans le dossier, Retirer")
    check(win.clear_button.get_visible(), "« Retirer les terminés » proposé")


@step
def liste_de_lecture(win):
    win.url_row.set_text("https://example.test/playlist")
    win.analyse()
    yield Wait(5, until=lambda: win.card.get_visible())
    check("3" in win.card_sub.get_label() and "3" in win.download_button.get_label(),
          "liste de lecture : 3 éléments")
    check(win.entries_group.get_visible() and [r.get_title() for r, _c, _i in win.entry_rows]
          == ["L'aurore aux doigts de rose", "Le chant de Phémios", "La mer vineuse"], "éléments listés")
    win.check_all(False)
    check(not win.download_button.get_sensitive(), "rien de coché : bouton grisé")
    win.check_all(True)
    win.entry_rows[1][0].activate()
    yield Wait(0.1)
    check(not win.entry_rows[1][1].get_active() and "2" in win.download_button.get_label(),
          f"un élément décoché (clic sur la ligne) : {win.download_button.get_label()}")
    win.video_toggle.set_active(True)
    settings["parallel"] = 1
    yield Wait(0.1)
    check(win.dest_row.get_subtitle().endswith("Chants de l'Odyssée"), "dossier de la liste dans Vidéos")
    n0 = len(app.queue.jobs)
    win.download()
    yield Wait(0.3)
    running = [j for j in app.queue.jobs[n0:] if j.state in jb.ACTIVE]
    check(len(app.queue.jobs) - n0 == 2 and len(running) <= 1, "2 téléchargements, un à la fois (réglage)")
    yield Wait(15, until=lambda: all(j.state == jb.DONE for j in app.queue.jobs[n0:]))
    folder = os.path.join(VIDEOS, "Chants de l'Odyssée")
    check(sorted(os.listdir(folder)) == ["L'aurore aux doigts de rose.mp4", "La mer vineuse.mp4"],
          f"vidéos cochées rangées, sans fichiers intermédiaires : {os.listdir(folder)}")
    args = calls()[-1]
    check("--ignore-config" in args and "-x" not in args, "yt-dlp lancé sans la config de l'utilisateur")
    settings["parallel"] = 2
    check(not win.entries_group.get_visible() and not win.entry_rows, "liste vidée avec la fiche")


@step
def demander_ou_enregistrer(win):
    asked = []
    orig = (win._ask_file, win._ask_folder)
    win._ask_file = lambda items, dest, opts: asked.append(("file", len(items), opts))
    win._ask_folder = lambda items, dest, opts: asked.append(("folder", len(items), opts))
    win.url_row.set_text("https://example.test/watch?v=mer")
    win.analyse()
    yield Wait(5, until=lambda: win.card.get_visible())
    win.ask_row.set_active(True)
    yield Wait(0.1)
    check(settings["ask_location"] and win.dest_row.get_subtitle() != VIDEOS, "option retenue, dossier « demandé »")
    win.download()
    check(asked and asked[-1][:2] == ("file", 1), "une vidéo : « Enregistrer sous »")
    target = os.path.join(os.path.dirname(VIDEOS), "Ailleurs")
    os.makedirs(target, exist_ok=True)
    n0 = len(app.queue.jobs)
    win.saved_as([win.info], asked[-1][2], os.path.join(target, "Ma mer.mkv"))
    yield Wait(8, until=lambda: len(app.queue.jobs) > n0 and app.queue.jobs[-1].state == jb.DONE)
    check(os.listdir(target) == ["Ma mer.mp4"], f"nom choisi, extension réelle : {os.listdir(target)}")
    win.url_row.set_text("https://example.test/playlist")
    win.analyse()
    yield Wait(5, until=lambda: win.card.get_visible())
    win.download()
    check(asked[-1][:2] == ("folder", 3), "liste de lecture : un seul dossier demandé")
    win.entry_rows[0][1].set_active(False)
    win.entry_rows[1][1].set_active(False)
    win.download()
    check(asked[-1][:2] == ("file", 1), "un seul élément coché : « Enregistrer sous »")
    win.forget_info()
    win.ask_row.set_active(False)
    win._ask_file, win._ask_folder = orig


@step
def pause_annuler(win):
    win.url_row.set_text("https://example.test/watch?v=slow")
    win.analyse()
    yield Wait(5, until=lambda: win.card.get_visible())
    win.download()
    yield Wait(6, until=lambda: app.queue.jobs[-1].progress.downloaded > 0)
    job = app.queue.jobs[-1]
    row = win.rows[job.id]
    row.pause.emit("clicked")
    yield Wait(0.4)
    check(job.state == jb.PAUSED and "pause" in row.status.get_label().lower() or job.state == jb.PAUSED,
          "pause : en pause")
    row.pause.emit("clicked")
    yield Wait(0.3)
    check(job.state in (jb.RUNNING, jb.PROCESSING), "reprise")
    row.cancel.emit("clicked")
    yield Wait(8, until=lambda: job.state == jb.CANCELLED)
    check(job.state == jb.CANCELLED and row.retry.get_visible(), "annulé : « Réessayer » proposé")
    check(not [f for f in os.listdir(VIDEOS) if f.startswith(".phemios-")], "rien de laissé (dossier caché retiré)")


@step
def direct(win):
    alerts.clear()
    win.url_row.set_text("https://example.test/watch?v=upcoming")
    win.analyse()
    yield Wait(5, until=lambda: alerts)
    check(alerts and not win.card.get_visible(), "direct pas encore commencé : message, pas de fiche")
    for w in Gtk.Window.list_toplevels():
        if isinstance(w, Adw.MessageDialog):
            w.close()
    win.url_row.set_text("https://example.test/watch?v=live")
    win.analyse()
    yield Wait(5, until=lambda: win.card.get_visible())
    win.video_toggle.set_active(True)
    yield Wait(0.1)
    check("🔴" in win.card_sub.get_label() and "⏺" in win.download_button.get_label()
          and not win.subs_row.get_visible(), "direct : « En direct », bouton « Enregistrer », pas de sous-titres")
    win.download()
    yield Wait(6, until=lambda: app.queue.jobs[-1].progress.downloaded > 0)
    job = app.queue.jobs[-1]
    row = win.rows[job.id]
    check(job.live and "🔴" in row.status.get_label() and row.stop.get_visible() and not row.pause.get_visible(),
          f"enregistrement : durée et taille, « Arrêter », pas de pause ({row.status.get_label()})")
    row.stop.emit("clicked")
    yield Wait(30, until=lambda: job.state in jb.FINISHED)
    check(job.state == jb.DONE and job.files and job.files[0].endswith(".mp4")
          and os.path.dirname(job.files[0]) == VIDEOS, f"« Arrêter » : vidéo construite et rangée {job.files}")
    check(row.open.get_visible() and not row.stop.get_visible(), "ligne finie : Ouvrir")


@step
def erreurs(win):
    alerts.clear()
    win.url_row.set_text("https://example.test/broken")
    win.analyse()
    yield Wait(5, until=lambda: alerts)
    check(alerts and "pris en charge" in alerts[-1][1] or alerts and "supported" in alerts[-1][1].lower()
          or alerts and "unterstützt" in alerts[-1][1], f"lien refusé : message clair {alerts[-1:]}")
    for w in Gtk.Window.list_toplevels():
        if isinstance(w, Adw.MessageDialog):
            w.close()
    win.url_row.set_text("https://example.test/watch?v=fail")
    win.analyse()
    yield Wait(5, until=lambda: win.card.get_visible())
    win.download()
    yield Wait(8, until=lambda: app.queue.jobs[-1].state == jb.ERROR)
    job = app.queue.jobs[-1]
    row = win.rows[job.id]
    check(job.state == jb.ERROR and "403" in row.status.get_label() and row.status.has_css_class("error"),
          "échec en route : message de yt-dlp, en rouge")
    check(f"job-{job.id}" in notified, "notification de l'échec (fenêtre pas au premier plan)")
    n = len(app.queue.jobs)
    row.retry.emit("clicked")
    yield Wait(0.3)
    check(len(app.queue.jobs) == n and app.queue.jobs[-1] is not job, "« Réessayer » : relancé")
    yield Wait(8, until=lambda: app.queue.jobs[-1].state in jb.FINISHED)
    win.clear_finished()
    yield Wait(0.2)
    check(not app.queue.jobs and not win.rows and win.empty.get_visible(), "« Retirer les terminés » : liste vide")


@step
def coller_glisser(win):
    win.get_clipboard().set("https://example.test/watch?v=chant")
    yield Wait(0.2)
    win._on_key(None, Gdk.KEY_v, 0, Gdk.ModifierType.CONTROL_MASK)
    yield Wait(5, until=lambda: win.card.get_visible())
    check(win.card_title.get_label() == "Le chant de Phémios", "Ctrl+V hors d'un champ : lien collé et analysé")
    win._on_key(None, Gdk.KEY_Escape, 0, 0)
    yield Wait(0.2)
    check(not win.card.get_visible(), "Échap : fiche oubliée")
    win._on_drop(None, "https://example.test/watch?v=mer\n", 0, 0)
    yield Wait(5, until=lambda: win.card.get_visible())
    check(win.card_title.get_label() == "La mer vineuse", "lien glissé : analysé")
    win.forget_info()
    check(win._on_drop(None, "pas un lien", 0, 0) is False, "texte glissé qui n'est pas un lien : refusé")


@step
def favori_du_navigateur(win):
    from gi.repository import Gio
    uri = "phemios://download?url=" + GLib.uri_escape_string("https://example.test/watch?v=mer", None, False)
    app.do_open([Gio.File.new_for_uri(uri)], 1, "")
    yield Wait(5, until=lambda: win.card.get_visible())
    check(win.url_row.get_text() == "https://example.test/watch?v=mer" and win.card_title.get_label()
          == "La mer vineuse", "lien phemios:// (favori du navigateur) : page analysée")
    win.forget_info()
    win.url_row.set_text("")
    app.do_open([Gio.File.new_for_uri("phemios://download?url=file%3A%2F%2F%2Fetc%2Fpasswd")], 1, "")
    yield Wait(0.5)
    check(win.url_row.get_text() == "" and not win.card.get_visible(), "phemios:// vers autre chose que http(s) : ignoré")
    from phemios.ui.preferences import PreferencesWindow, bookmark_content
    p = PreferencesWindow(win)
    p.set_visible_page_name("browser")
    p.present()
    yield Wait(0.5)
    formats = bookmark_content("x").ref_formats().get_mime_types()
    check({"text/x-moz-url", "_NETSCAPE_URL", "text/uri-list"} <= set(formats),
          "bouton à glisser : formats de Firefox et de Chromium")
    p.close()


@step
def sans_ytdlp(win):
    old_env, old_path = os.environ.pop("PHEMIOS_YTDLP"), os.environ["PATH"]
    os.environ["PATH"] = TMP
    win.sync_banner()
    check(win.banner.get_revealed() and "yt-dlp" in win.banner.get_title(), "yt-dlp absent : bandeau « Installer »")
    os.environ["PHEMIOS_YTDLP"], os.environ["PATH"] = old_env, old_path
    win.sync_banner()
    yield Wait(0.1)


@step
def fenetres(win):
    from phemios.ui.preferences import PreferencesWindow
    p = PreferencesWindow(win)
    p.present()
    yield Wait(1.0)
    check(set(p.feature_rows) == {f.id for f in features.FEATURES}, "préférences : fonctionnalités")
    check("2026.11.23" in p.version_row.get_subtitle(), "préférences : version de yt-dlp")
    intro = p.intro_label.get_label()
    check('href="https://github.com/yt-dlp/yt-dlp"' in intro and 'href="https://deno.com"' in intro,
          "préférences : liens vers yt-dlp et deno")
    check(not p.log_scroll.get_visible(), "journal de la mise à jour caché avant de cliquer")
    from phemios.backend import updater
    saved = updater.install_ytdlp, updater.install_deno

    def fake_install(log=None, **_kw):
        log("GET https://example.test/yt-dlp\n")
        return "2099.12.31"

    def fake_deno(log=None, **_kw):
        log("GET https://example.test/deno.zip\n")
        return "/x/deno"
    updater.install_ytdlp, updater.install_deno = fake_install, fake_deno
    try:
        p.update_button.emit("clicked")
        yield Wait(5, until=lambda: p.update_button.get_sensitive())
        yield Wait(0.2)
    finally:
        updater.install_ytdlp, updater.install_deno = saved
    text = p.log_text()
    check(p.log_scroll.get_visible() and "GET https://example.test/yt-dlp" in text and text.rstrip().endswith(
        tr("Terminé.")), "mise à jour : journal affiché sous le bouton")

    def failing(log=None, **_kw):
        log("GET https://example.test/yt-dlp\n")
        raise updater.UpdateError("checksum mismatch")
    updater.install_ytdlp = failing
    try:
        p.update_button.emit("clicked")
        yield Wait(5, until=lambda: p.update_button.get_sensitive())
        yield Wait(0.2)
    finally:
        updater.install_ytdlp = saved[0]
    check("checksum mismatch" in p.log_text(), "mise à jour ratée : erreur dans le journal")
    for w in Gtk.Window.list_toplevels():
        if isinstance(w, Adw.MessageDialog) and w.get_visible():
            w.close()
    p.close()
    win.activate_action("win.show-help-overlay", None)
    yield Wait(0.5)
    sw = [w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.ShortcutsWindow) and w.get_visible()]
    check(bool(sw), "F1 : raccourcis clavier")
    for w in sw:
        w.close()
    app.activate_action("about", None)
    yield Wait(0.5)
    about = [w for w in Gtk.Window.list_toplevels() if isinstance(w, Adw.AboutWindow) and w.get_visible()]
    check(bool(about), "À propos")
    for w in about:
        w.close()
    # fermeture pendant un téléchargement : question
    win.url_row.set_text("https://example.test/watch?v=slow")
    win.analyse()
    yield Wait(5, until=lambda: win.card.get_visible())
    win.download()
    yield Wait(0.5)
    app.queue.jobs[-1].pause()
    check(app.window_closing(win) is True, "fermer pendant un téléchargement, même en pause : question")
    for w in Gtk.Window.list_toplevels():
        if isinstance(w, Adw.MessageDialog):
            w.response("stop")
    yield Wait(6, until=lambda: not app.queue.busy())
    check(not app.queue.busy(), "« Arrêter et fermer » : téléchargements arrêtés")


def run_all(win):
    def driver():
        for fn in steps:
            gen = fn(win)
            if gen is not None and hasattr(gen, "__next__"):
                yield from gen
            yield Wait(0.1)

    it = driver()

    def tick():
        try:
            w = next(it)
        except StopIteration:
            app._quitting = True
            app.queue.cancel_all()
            app.quit()
            return False
        except Exception:
            errors.append(traceback.format_exc())
            app._quitting = True
            app.queue.cancel_all()
            app.quit()
            return False
        end = time.time() + w.seconds

        def waiting():
            if w.until is None and time.time() < end or w.until is not None and not w.until() \
                    and time.time() < end:
                return True
            GLib.idle_add(tick)
            return False
        GLib.timeout_add(20, waiting)
        return False

    GLib.idle_add(tick)
    return False


started = []


def on_window(_a, w):
    if not started:
        started.append(w)
        GLib.timeout_add(300, run_all, w)


app.connect("window-added", on_window)
app.run([sys.argv[0]])
left = [f for f in os.listdir(VIDEOS) if f.startswith(".phemios-")]
if left:
    errors.append(f"ÉCHEC : dossiers cachés laissés à la fermeture : {left}")
shutil.rmtree(TMP, ignore_errors=True)
sys.stderr.flush()
time.sleep(0.2)
for line in CRITICALS:
    errors.append("ÉCHEC : avertissement critique de GTK / GLib : " + line)
if not started:
    errors.append("ÉCHEC : la fenêtre ne s'est jamais ouverte (exception au démarrage ?)")
print("\n".join(errors) if errors else "\nAucune erreur.")
sys.exit(1 if errors else 0)
