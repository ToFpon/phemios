"""Point d'entrée de Phémios : une seule instance, une fenêtre, la file de téléchargements, les notifications, la
veille empêchée pendant un téléchargement, et la mise à jour de yt-dlp (bouton, et chaque semaine si activé)."""

from __future__ import annotations

import os
import signal
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, APP_NAME, VERSION, features  # noqa: E402
from .backend import jobs as jb, updater, ytdlp  # noqa: E402
from .i18n import tr  # noqa: E402
from .settings import settings  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
WEEK = 7 * 86400


class PhemiosApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        GLib.set_application_name(APP_NAME)
        self.window = None
        self.queue = jb.Queue(parallel=lambda: max(1, min(4, int(settings["parallel"]))))
        self.queue.on_change = lambda j: GLib.idle_add(lambda: (self._job_changed(j), False)[1])
        self.queue.on_finished = lambda j: GLib.idle_add(lambda: (self._job_finished(j), False)[1])
        self._inhibit = 0
        self._updating = False
        self._quitting = False

    def do_startup(self):
        Adw.Application.do_startup(self)
        display = Gdk.Display.get_default()
        if display is not None:
            css = Gtk.CssProvider()
            css.load_from_path(os.path.join(DATA_DIR, "base.css"))
            Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            Gtk.IconTheme.get_for_display(display).add_search_path(os.path.join(DATA_DIR, "icons"))
            Gtk.Window.set_default_icon_name(APP_ID)
        from .ui.preferences import apply_theme
        apply_theme()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: (self._quit_now(), False)[1])
        for name, cb, accels in (("preferences", self._prefs, ["<Control>comma"]),
                                 ("about", self._about, []),
                                 ("quit", self._quit, ["<Control>q"])):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _p, cb=cb: cb())
            self.add_action(a)
            if accels:
                self.set_accels_for_action(f"app.{name}", accels)
        from .ui.window import user_dir
        jb.sweep_workdirs([user_dir("video"), user_dir("audio")])
        GLib.timeout_add_seconds(20, lambda: (self._auto_update(), False)[1])

    def do_activate(self):
        self._quitting = False              # rouvert pendant qu'un direct finit de se construire
        if self.window is None:
            from .ui.window import MainWindow
            self.window = MainWindow(self)
        self.window.present()

    def do_open(self, files, n_files, hint):
        self.do_activate()
        for f in files:
            uri = f.get_uri() or ""
            uri = ytdlp.from_scheme(uri) or uri             # favori « Télécharger avec Phémios » (phemios://)
            if uri and ytdlp.looks_like_url(uri):
                self.window.url_row.set_text(uri)
                self.window.analyse()
                break

    # ---------------------------------------------------------------- file

    def _job_changed(self, job):
        if self.window is not None:
            self.window.job_changed(job)
        self._sync_inhibit()

    def _job_finished(self, job):
        self._sync_inhibit()
        if job.state not in (jb.DONE, jb.ERROR) or not features.enabled("notify"):
            return
        if self.window is not None and self.window.is_active():
            return                                  # la fenêtre est sous les yeux : la ligne suffit
        from .ui.common import shown
        n = Gio.Notification.new(tr("Téléchargement terminé") if job.state == jb.DONE
                                 else tr("Échec du téléchargement"))
        n.set_body(shown(job.title))
        n.set_icon(Gio.ThemedIcon.new(APP_ID))
        self.send_notification(f"job-{job.id}", n)

    def _sync_inhibit(self):
        busy = self.queue.busy() and features.enabled("inhibit")
        if busy and not self._inhibit:
            self._inhibit = self.inhibit(self.window, Gtk.ApplicationInhibitFlags.SUSPEND,
                                         tr("Téléchargement en cours"))
        elif not busy and self._inhibit:
            self.uninhibit(self._inhibit)
            self._inhibit = 0

    # ---------------------------------------------------------------- yt-dlp

    def update_tools(self, parent=None, quiet: bool = False, done=None, log=None):
        """Installe / met à jour yt-dlp (notre copie), et deno s'il n'y a aucun moteur JavaScript. Dans un fil.
        `log(texte)` (journal des Préférences) est appelé DEPUIS LE FIL : à l'appelant de repasser par idle_add."""
        if self._updating:
            return
        self._updating = True
        from .ui.common import alert, toast
        from .ui.window import run_bg
        if not quiet and parent is not None:
            toast(parent, tr("Mise à jour de yt-dlp…"))

        def work():
            try:
                v = updater.install_ytdlp(log=log)
                deno = ""
                if not ytdlp.js_runtime()[0]:
                    if log is not None:
                        log("\n" + tr("Aucun moteur JavaScript : installation de deno") + "\n")
                    deno = updater.install_deno(log=log)
            except Exception as e:
                if log is not None:
                    log("\n" + tr("Erreur : {msg}").format(msg=e) + "\n")
                raise
            if log is not None:
                log("\n" + tr("Terminé.") + "\n")
            return v, deno

        def finished(res, err):
            self._updating = False
            settings["last_update_check"] = time.time()
            if self.window is not None:
                self.window.sync_banner()
            if done:
                done(res, err)
            if quiet:
                return
            target = parent or self.window
            if err is not None:
                alert(target, tr("Mise à jour impossible"), str(err))
            elif target is not None:
                toast(target, tr("yt-dlp {v} installé").format(v=res[0]) + (" · deno" if res[1] else ""))
        run_bg(work, finished)

    def _auto_update(self):
        """Une fois par semaine, NOTRE copie seulement (celle du système n'est jamais touchée)."""
        if not features.enabled("auto_update") or ytdlp.source() != "own" or self._updating:
            return
        if time.time() - float(settings["last_update_check"] or 0) < WEEK:
            return
        if self.queue.unfinished():         # yt-dlp relit son zip en route : jamais remplacé pendant qu'il tourne
            GLib.timeout_add_seconds(600, lambda: (self._auto_update(), False)[1])
            return
        current = ytdlp.version()
        from .ui.window import run_bg

        def done(tag, err):
            if err is not None:
                return
            if tag and current and tag != current:
                self.update_tools(quiet=True)
            else:
                settings["last_update_check"] = time.time()
        run_bg(updater.latest_tag, done)

    # ---------------------------------------------------------------- fermeture

    def window_closing(self, win) -> bool:
        """Téléchargements en cours : une question avant de les arrêter (True = fermeture retenue)."""
        if self._quitting or not self.queue.unfinished():       # en pause = pas fini : la question aussi
            self.window = None
            return False
        from .ui.common import alert

        lives = [j for j in self.queue.jobs if j.live and j.state in jb.ACTIVE]

        def answer(r):
            if r == "stop":
                self._quitting = True
                self._stop_all()
                win.close()
        body = tr("Les fermer les arrête ; les fichiers commencés ne sont pas gardés.")
        if lives:
            body = tr("Les enregistrements en direct sont arrêtés et gardés (Phémios finit de construire leurs "
                      "fichiers avant de quitter) ; les autres téléchargements sont arrêtés, sans rien garder.")
        alert(win, tr("Des téléchargements sont en cours"), body,
              responses=(("cancel", tr("Continuer")), ("stop", tr("Arrêter et fermer"))),
              default="cancel", destructive="stop", callback=answer)
        return True

    def _stop_all(self, then=None):
        """Directs arrêtés PROPREMENT puis construits, le reste annulé ; l'application reste en vie jusqu'à ce que
        chacun ait fini et retiré son dossier de travail (`.phemios-*` restait dans Vidéos sinon)."""
        jobs = self.queue.unfinished()
        for j in jobs:
            if j.live and j.state in jb.ACTIVE:
                j.stop_recording()
        self.queue.cancel_all()
        self.hold()

        def check():
            if any(j.state not in jb.FINISHED for j in jobs):
                return True
            self.release()
            if then is not None:
                then()
            return False
        GLib.timeout_add(100, check)

    def _quit(self):
        if self.window is not None:
            self.window.close()
        else:
            self.quit()

    def _quit_now(self):
        self._quitting = True
        self._stop_all(self.quit)               # fin de session, Ctrl+C : un direct en cours est gardé

    def _prefs(self):
        from .ui.preferences import PreferencesWindow
        PreferencesWindow(self.window).present()

    def _about(self):
        about = Adw.AboutWindow(
            transient_for=self.window, application_name=APP_NAME, application_icon=APP_ID, version=VERSION,
            developer_name="Tof", license_type=Gtk.License.GPL_3_0,
            comments=tr("Télécharger l'audio et la vidéo des sites"),
            website="https://github.com/ToFpon/Phemios", issue_url="https://github.com/ToFpon/Phemios/issues")
        about.add_credit_section(tr("Moteur"), ["yt-dlp https://github.com/yt-dlp/yt-dlp",
                                                "deno https://deno.com", "FFmpeg https://ffmpeg.org"])
        about.add_credit_section(tr("Remerciements"), ["Ponce De Leon https://forum.zorin.com/u/Ponce-De-Leon"])
        about.add_legal_section("yt-dlp", None, Gtk.License.UNKNOWN,
                                tr("yt-dlp est un logiciel libre (Unlicense). Téléchargez seulement ce que vous avez "
                                   "le droit de garder."))
        about.present()


def _process_name(name: str):
    """Nom du processus : « phemios » dans le Moniteur système, ps, killall (sinon « python3 »)."""
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        libc.prctl(15, ctypes.c_char_p(name.encode()[:15]), 0, 0, 0)     # 15 = PR_SET_NAME
    except (OSError, AttributeError):
        pass


def main(argv=None) -> int:
    if "--version" in (argv or sys.argv[1:]):
        print(f"{APP_NAME} {VERSION}")
        return 0
    _process_name("phemios")
    GLib.set_prgname(APP_ID)
    return PhemiosApp().run(argv if argv is not None else sys.argv)
