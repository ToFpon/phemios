"""Fenêtre de Phémios : un lien (collé, glissé ou tapé) → analyse par yt-dlp (dans un fil) → fiche avec les choix
(vidéo / audio, qualité, format, sous-titres, dossier) → téléchargements dans la file, en dessous."""

from __future__ import annotations

import os
import re
import threading
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import APP_ID, APP_NAME, features, format as fmt  # noqa: E402
from ..backend import jobs as jb, ytdlp  # noqa: E402
from ..i18n import current_language, ntr, tr  # noqa: E402
from ..settings import settings  # noqa: E402
from . import thumbs  # noqa: E402
from .common import alert, combo_row, shown, toast  # noqa: E402

QUALITY_LABELS = lambda: [tr("Meilleure"), "4K (2160p)", "1440p", "1080p", "720p", "480p"]   # noqa: E731
AUDIO_LABELS = ("MP3", "M4A", "Opus")


def run_bg(fn: Callable, done: Callable[[object, Optional[Exception]], None]):
    """`fn()` dans un fil, puis `done(résultat, erreur)` dans la boucle GLib."""
    def work():
        try:
            res, err = fn(), None
        except Exception as e:          # noqa: BLE001 — rendu à l'interface
            res, err = None, e
        GLib.idle_add(lambda: (done(res, err), False)[1])
    threading.Thread(target=work, daemon=True).start()


def user_dir(kind: str) -> str:
    key = "audio_dir" if kind == "audio" else "video_dir"
    if settings[key]:
        return settings[key]
    special = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC if kind == "audio"
                                        else GLib.UserDirectory.DIRECTORY_VIDEOS)
    return special or os.path.join(GLib.get_home_dir(), "Music" if kind == "audio" else "Videos")


def folder_name(title: str) -> str:
    """Nom de dossier pour une liste de lecture : « / » et caractères refusés par FAT remplacés."""
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f]', "_", title).strip(" .") or tr("Liste de lecture")
    return name[:120]


def clock(seconds: float) -> str:
    """Durée enregistrée d'un direct : « 05:07 », « 1:02:03 »."""
    s = int(max(0, seconds))
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def sub_langs() -> str:
    lang = current_language()
    return "en.*" if lang == "en" else f"{lang}.*,en.*"


def error_text(err: str) -> str:
    if err == "missing":
        return tr("yt-dlp n'est pas installé : Préférences → yt-dlp → Installer")
    if err == "nothing recorded":
        return tr("Rien n'a été enregistré : arrêté avant que le direct arrive")
    if err == "timeout":
        return tr("Le site ne répond pas")
    low = err.lower()
    if "sign in to confirm" in low or "cookies" in low:
        return tr("Le site demande d'être connecté : choisissez votre navigateur dans Préférences → Téléchargements "
                  "→ Cookies") + "\n" + err
    if "unsupported url" in low:
        return tr("Ce site n'est pas pris en charge par yt-dlp")
    return err


# ------------------------------------------------------------------ une ligne de la file

class JobRow(Gtk.ListBoxRow):
    def __init__(self, win: "MainWindow", job: jb.Job):
        super().__init__(activatable=False)
        self.win, self.job = win, job
        box = Gtk.Box(spacing=12, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
        self.thumb = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, width_request=96,
                                 height_request=54, valign=Gtk.Align.CENTER)
        self.thumb.add_css_class("phemios-thumb")
        self.icon = Gtk.Image(icon_name="audio-x-generic-symbolic" if job.opts.kind == "audio"
                              else "video-x-generic-symbolic", pixel_size=32, width_request=96,
                              valign=Gtk.Align.CENTER, css_classes=["dim-label"])
        box.append(self.icon)
        box.append(self.thumb)
        self.thumb.set_visible(False)
        thumbs.load(job.thumbnail, self._thumb)
        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        self.title = Gtk.Label(xalign=0, ellipsize=3, css_classes=["heading"])
        self.title.set_label(shown(job.title))
        self.title.set_tooltip_text(shown(job.title))
        mid.append(self.title)
        self.bar = Gtk.ProgressBar()
        mid.append(self.bar)
        self.status = Gtk.Label(xalign=0, ellipsize=3, css_classes=["caption", "dim-label"])
        mid.append(self.status)
        box.append(mid)
        self.buttons = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        self.pause = self._button("media-playback-pause-symbolic", tr("Mettre en pause"), self._pause)
        self.stop = self._button("media-playback-stop-symbolic", tr("Arrêter l'enregistrement et garder la vidéo"),
                                 lambda: job.stop_recording())
        self.cancel = self._button("process-stop-symbolic", tr("Annuler le téléchargement"), lambda: job.cancel())
        if job.live:
            self.cancel.set_tooltip_text(tr("Annuler (l'enregistrement n'est pas gardé)"))
        self.open = self._button("media-playback-start-symbolic", tr("Ouvrir"), self._open)
        self.folder = self._button("folder-open-symbolic", tr("Afficher dans le dossier"), self._folder)
        self.retry = self._button("view-refresh-symbolic", tr("Réessayer"), lambda: self.win.retry(job))
        self.remove = self._button("window-close-symbolic", tr("Retirer de la liste"), lambda: self.win.forget(job))
        box.append(self.buttons)
        self.set_child(box)
        self.update()

    def _button(self, icon: str, tip: str, cb) -> Gtk.Button:
        b = Gtk.Button(icon_name=icon, tooltip_text=tip, css_classes=["flat", "circular"])
        b.update_property([Gtk.AccessibleProperty.LABEL], [tip])
        b.connect("clicked", lambda *_: cb())
        self.buttons.append(b)
        return b

    def _thumb(self, tex):
        self.thumb.set_paintable(tex)
        self.thumb.set_visible(True)
        self.icon.set_visible(False)

    def update(self):
        j = self.job
        st = j.state
        p = j.progress
        if st == jb.WAITING:
            text = tr("En attente")
        elif st == jb.RUNNING and j.live:
            text = (tr("Arrêt et construction du fichier…") if j._stopping else
                    "🔴 " + tr("Enregistrement") + f" · {clock(j.recorded)} · {fmt.size(p.downloaded)}")
        elif st == jb.RUNNING:
            parts = [fmt.percent(p.fraction)]
            if p.total:
                parts.append(f"{fmt.size(p.downloaded)} / {fmt.size(p.total)}")
            if p.speed:
                parts.append(fmt.speed(p.speed))
            if p.eta and p.eta > 0:
                parts.append(tr("encore {0}").format(fmt.duration(p.eta)))
            if j.opts.kind == "video":                  # vidéo puis son : deux téléchargements à la suite
                parts.insert(0, tr("son") if j.stream >= 1 else tr("vidéo"))
            text = " · ".join(x for x in parts if x)
        elif st == jb.PROCESSING:
            text = tr("Assemblage et conversion…")
        elif st == jb.PAUSED:
            text = tr("En pause") + f" · {fmt.percent(p.fraction)}"
        elif st == jb.DONE:
            text = tr("Terminé") + (f" · {shown(os.path.basename(j.files[0]))}" if j.files else "")
        elif st == jb.ERROR:
            text = shown(error_text(j.error)).split("\n")[0]
        else:
            text = tr("Annulé")
        self.status.set_label(text)
        self.status.set_tooltip_text(shown(error_text(j.error)) if st == jb.ERROR else None)
        if st == jb.ERROR:
            self.status.add_css_class("error")
        else:
            self.status.remove_css_class("error")
        if st == jb.PROCESSING or j.live and st == jb.RUNNING:
            self.bar.pulse()
        else:
            self.bar.set_fraction(j.fraction)
        self.bar.set_visible(st in (jb.WAITING, jb.RUNNING, jb.PROCESSING, jb.PAUSED))
        self.pause.set_visible(st in (jb.RUNNING, jb.PAUSED) and not j.live)   # une pause perdrait le direct
        self.stop.set_visible(j.live and st == jb.RUNNING and not j._stopping)
        self.pause.set_icon_name("media-playback-start-symbolic" if st == jb.PAUSED else "media-playback-pause-symbolic")
        self.pause.set_tooltip_text(tr("Reprendre") if st == jb.PAUSED else tr("Mettre en pause"))
        self.cancel.set_visible(st in (jb.WAITING, jb.RUNNING, jb.PROCESSING, jb.PAUSED))
        self.open.set_visible(st == jb.DONE and bool(j.files))
        self.folder.set_visible(st == jb.DONE and bool(j.files))
        self.retry.set_visible(st in (jb.ERROR, jb.CANCELLED))
        self.remove.set_visible(st in jb.FINISHED)

    def _pause(self):
        if self.job.state == jb.PAUSED:
            self.job.resume()
        else:
            self.job.pause()

    def _open(self):
        if self.job.files:
            Gtk.FileLauncher.new(Gio.File.new_for_path(self.job.files[0])).launch(self.win, None, None)

    def _folder(self):
        if self.job.files:
            Gtk.FileLauncher.new(Gio.File.new_for_path(self.job.files[0])).open_containing_folder(self.win, None, None)


# ------------------------------------------------------------------ fenêtre

class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        self.app = app
        self.set_default_size(settings["window_width"], settings["window_height"])
        self.set_size_request(360, 480)
        if settings["window_maximized"]:
            self.maximize()
        self.queue: jb.Queue = app.queue
        self.info: Optional[ytdlp.Info] = None
        self.rows: dict[int, JobRow] = {}
        self._probe_seq = 0

        self.toast_overlay = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        menu = Gio.Menu()
        menu.append(tr("Préférences"), "app.preferences")
        menu.append(tr("Raccourcis clavier"), "win.show-help-overlay")
        menu.append(tr("À propos de Phémios"), "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True,
                                       tooltip_text=tr("Menu principal")))
        self.clear_button = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text=tr("Retirer les terminés"))
        self.clear_button.connect("clicked", lambda *_: self.clear_finished())
        header.pack_end(self.clear_button)
        view.add_top_bar(header)
        self.banner = Adw.Banner()
        self.banner.connect("button-clicked", lambda *_: self.app.update_tools(self))
        view.add_top_bar(self.banner)

        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        clamp = Adw.Clamp(maximum_size=720, margin_top=18, margin_bottom=24, margin_start=12, margin_end=12)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        clamp.set_child(self.body)
        scroll.set_child(clamp)

        # --- le lien
        link = Adw.PreferencesGroup()
        self.url_row = Adw.EntryRow(title=tr("Lien d'une vidéo, d'une musique ou d'une liste de lecture"))
        self.url_row.connect("entry-activated", lambda *_: self.analyse())
        self.url_row.connect("changed", lambda *_: self._url_changed())
        self.spinner = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        self.url_row.add_suffix(self.spinner)
        paste = Gtk.Button(icon_name="edit-paste-symbolic", tooltip_text=tr("Coller"), valign=Gtk.Align.CENTER,
                           css_classes=["flat"])
        paste.connect("clicked", lambda *_: self.paste())
        self.url_row.add_suffix(paste)
        self.go_button = Gtk.Button(label=tr("Analyser"), valign=Gtk.Align.CENTER, css_classes=["suggested-action"])
        self.go_button.connect("clicked", lambda *_: self.analyse())
        self.url_row.add_suffix(self.go_button)
        link.add(self.url_row)
        self.body.append(link)

        # --- la fiche
        # Adw.PreferencesGroup range les lignes AVANT les autres widgets : en-tête, lignes et bouton à part
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, visible=False)
        rows = Adw.PreferencesGroup()
        head = Gtk.Box(spacing=14)
        self.card_thumb = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, width_request=176,
                                      height_request=99, valign=Gtk.Align.START)
        self.card_thumb.add_css_class("phemios-thumb")
        self.card_icon = Gtk.Image(icon_name="video-x-generic-symbolic", pixel_size=64, width_request=176,
                                   css_classes=["dim-label"])
        head.append(self.card_icon)
        head.append(self.card_thumb)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER, hexpand=True)
        self.card_title = Gtk.Label(xalign=0, wrap=True, css_classes=["title-4"])
        self.card_sub = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"])
        texts.append(self.card_title)
        texts.append(self.card_sub)
        head.append(texts)
        self.card.append(head)
        self.card.append(rows)

        self.kind_row = Adw.ActionRow()
        self.kind_row.set_use_markup(False)
        self.kind_row.set_title(tr("Télécharger"))
        kinds = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
        self.video_toggle = Gtk.ToggleButton(label=tr("Vidéo"))
        self.audio_toggle = Gtk.ToggleButton(label=tr("Audio seul"), group=self.video_toggle)
        kinds.append(self.video_toggle)
        kinds.append(self.audio_toggle)
        self.kind_row.add_suffix(kinds)
        rows.add(self.kind_row)
        self.quality_row = combo_row(tr("Qualité"), QUALITY_LABELS(),
                                     ytdlp.QUALITIES.index(settings["video_quality"])
                                     if settings["video_quality"] in ytdlp.QUALITIES else 0)
        self.quality_row.connect("notify::selected", lambda r, *_: settings.__setitem__(
            "video_quality", ytdlp.QUALITIES[r.get_selected()]))
        rows.add(self.quality_row)
        self.format_row = combo_row(tr("Format"), list(AUDIO_LABELS),
                                    ytdlp.AUDIO_FORMATS.index(settings["audio_format"])
                                    if settings["audio_format"] in ytdlp.AUDIO_FORMATS else 0,
                                    tr("MP3 : lu partout ; M4A et Opus : meilleure qualité pour la même taille"))
        self.format_row.connect("notify::selected", lambda r, *_: settings.__setitem__(
            "audio_format", ytdlp.AUDIO_FORMATS[r.get_selected()]))
        rows.add(self.format_row)
        self.subs_row = Adw.SwitchRow(active=settings["subtitles"])
        self.subs_row.set_use_markup(False)
        self.subs_row.set_title(tr("Sous-titres"))
        self.subs_row.set_subtitle(tr("Ceux du site dans votre langue et en anglais, intégrés à la vidéo"))
        self.subs_row.connect("notify::active", lambda r, *_: settings.__setitem__("subtitles", r.get_active()))
        rows.add(self.subs_row)
        self.dest_row = Adw.ActionRow(subtitle_selectable=True)
        self.dest_row.set_use_markup(False)
        self.dest_row.set_title(tr("Dossier"))
        pick = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text=tr("Choisir le dossier"),
                          valign=Gtk.Align.CENTER, css_classes=["flat"])
        pick.connect("clicked", lambda *_: self.pick_folder())
        self.dest_row.add_suffix(pick)
        rows.add(self.dest_row)
        actions = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        self.download_button = Gtk.Button(css_classes=["pill", "suggested-action"])
        self.download_button.connect("clicked", lambda *_: self.download())
        actions.append(self.download_button)
        self.card.append(actions)
        for t in (self.video_toggle, self.audio_toggle):          # les deux : l'ordre des signaux du groupe varie
            t.connect("toggled", lambda b, *_: b.get_active() and self._kind_changed())
        (self.audio_toggle if settings["kind"] == "audio" else self.video_toggle).set_active(True)
        self.body.append(self.card)

        # --- la file
        self.queue_group = Adw.PreferencesGroup(title=tr("Téléchargements"))
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.queue_group.add(self.listbox)
        self.body.append(self.queue_group)
        self.empty = Adw.StatusPage(icon_name=APP_ID + "-symbolic", title=tr("Collez un lien"),
                                    description=tr("Une vidéo, une musique ou une liste de lecture : YouTube, "
                                                   "PeerTube, Vimeo, SoundCloud, Bandcamp et des centaines "
                                                   "d'autres sites. Vous pouvez aussi glisser le lien ici."))
        self.empty.add_css_class("compact")
        self.body.append(self.empty)

        self.toast_overlay.set_child(scroll)
        view.set_content(self.toast_overlay)
        self.set_content(view)

        drop = Gtk.DropTarget.new(str, Gdk.DragAction.COPY | Gdk.DragAction.LINK)
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        from .shortcuts import shortcuts_window
        for name, cb, accels in (("focus-url", lambda: self.url_row.grab_focus(), ["<Control>l"]),
                                 ("close", self.close, ["<Control>w"]),
                                 ("show-help-overlay", lambda: self._present(shortcuts_window()),
                                  ["F1", "<Control>question"])):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _p, cb=cb: cb())
            self.add_action(a)
            app.set_accels_for_action(f"win.{name}", accels)
        self.connect("close-request", self._on_close)
        for j in self.queue.jobs:
            self._add_row(j)
        self.sync()
        self.sync_banner()
        if features.enabled("clipboard"):
            GLib.idle_add(lambda: (self._clipboard_offer(), False)[1])

    # ---------------------------------------------------------------- état

    def sync(self):
        has_jobs = bool(self.queue.jobs)
        self.queue_group.set_visible(has_jobs)
        self.empty.set_visible(not has_jobs and not self.card.get_visible())
        self.clear_button.set_visible(any(j.state in jb.FINISHED for j in self.queue.jobs))

    def sync_banner(self):
        src = ytdlp.source()
        if src == "none":
            self.banner.set_title(tr("yt-dlp n'est pas installé : Phémios en a besoin pour télécharger"))
            self.banner.set_button_label(tr("Installer"))
            self.banner.set_revealed(True)
        elif not ytdlp.js_runtime()[0]:
            self.banner.set_title(tr("YouTube demande deno, un moteur JavaScript, pour marcher correctement"))
            self.banner.set_button_label(tr("Installer"))
            self.banner.set_revealed(True)
        else:
            self.banner.set_revealed(False)

    def _url_changed(self):
        self.go_button.set_sensitive(ytdlp.looks_like_url(self.url_row.get_text()))

    def _kind_changed(self):
        audio = self.audio_toggle.get_active()
        settings["kind"] = "audio" if audio else "video"
        live = self.info is not None and self.info.live
        self.quality_row.set_visible(not audio)
        self.subs_row.set_visible(not audio and not live)
        self.format_row.set_visible(audio)
        self.card_icon.set_from_icon_name("audio-x-generic-symbolic" if audio else "video-x-generic-symbolic")
        self._sync_dest()

    def _sync_dest(self):
        folder = user_dir(settings["kind"])
        if self.info is not None and self.info.playlist:
            folder = os.path.join(folder, folder_name(self.info.title))
        self.dest_row.set_subtitle(shown(folder))
        n = len(self.info.entries) if self.info is not None and self.info.playlist else 1
        if self.info is not None and self.info.live:
            self.download_button.set_label("⏺ " + tr("Enregistrer"))
        else:
            self.download_button.set_label(tr("Télécharger") if n == 1
                                           else tr("Télécharger les {n} éléments").format(n=n))

    # ---------------------------------------------------------------- lien

    def paste(self):
        self.get_clipboard().read_text_async(None, self._pasted)

    def _pasted(self, clip, res):
        try:
            text = clip.read_text_finish(res) or ""
        except GLib.Error:
            return
        text = text.strip()
        if not ytdlp.looks_like_url(text):
            toast(self, tr("Le presse-papiers ne contient pas de lien"))
            return
        self.url_row.set_text(text)
        self.analyse()

    def _clipboard_offer(self):
        if self.url_row.get_text():
            return

        def got(clip, res):
            try:
                text = (clip.read_text_finish(res) or "").strip()
            except GLib.Error:
                return
            if ytdlp.looks_like_url(text) and not self.url_row.get_text():
                self.url_row.set_text(text)
        self.get_clipboard().read_text_async(None, got)

    def _on_drop(self, _target, value, _x, _y):
        text = (value or "").strip().splitlines()[0] if value else ""
        if ytdlp.looks_like_url(text):
            self.url_row.set_text(text)
            self.analyse()
            return True
        return False

    def analyse(self):
        url = self.url_row.get_text().strip()
        if not ytdlp.looks_like_url(url):
            toast(self, tr("Ce n'est pas un lien (il commence par https://)"))
            return
        if ytdlp.source() == "none":
            self.app.update_tools(self)
            return
        self._probe_seq += 1
        seq = self._probe_seq
        self.spinner.set_visible(True)
        self.spinner.start()
        self.go_button.set_sensitive(False)
        cookies = settings["cookies_browser"]

        def done(info, err):
            if seq != self._probe_seq:
                return
            self.spinner.stop()
            self.spinner.set_visible(False)
            self._url_changed()
            if err is not None:
                alert(self, tr("Impossible de lire ce lien"), shown(error_text(str(err))))
                return
            if info.upcoming:
                alert(self, tr("Ce direct n'a pas encore commencé"),
                      tr("Revenez quand il aura commencé : Phémios l'enregistrera à partir de ce moment."))
                return
            self.show_info(info)
        run_bg(lambda: ytdlp.probe(url, cookies), done)

    def show_info(self, info: ytdlp.Info):
        self.info = info
        self.card_title.set_label(shown(info.title))
        if info.playlist:
            sub = ntr("Liste de lecture · {n} élément", "Liste de lecture · {n} éléments",
                      len(info.entries)).format(n=len(info.entries))
        elif info.live:
            sub = " · ".join(x for x in ("🔴 " + tr("En direct"), shown(info.uploader),
                                         tr("enregistré à partir du clic, jusqu'à « Arrêter »")) if x)
        else:
            sub = " · ".join(x for x in (shown(info.uploader), fmt.duration(info.duration) if info.duration else "",
                                         shown(info.extractor)) if x)
        self.card_sub.set_label(sub)
        self.card_thumb.set_visible(False)
        self.card_icon.set_visible(True)
        thumbs.load(info.thumbnail, self._card_thumb)
        self.card.set_visible(True)
        self._kind_changed()
        self.sync()
        self.download_button.set_sensitive(not info.playlist or bool(info.entries))
        self.download_button.grab_focus()

    def _card_thumb(self, tex):
        if self.info is not None:
            self.card_thumb.set_paintable(tex)
            self.card_thumb.set_visible(True)
            self.card_icon.set_visible(False)

    def forget_info(self):
        self.info = None
        self.card.set_visible(False)
        self.sync()

    def pick_folder(self):
        d = Gtk.FileDialog(title=tr("Choisir le dossier"), modal=True)
        d.set_initial_folder(Gio.File.new_for_path(user_dir(settings["kind"])))

        def done(dialog, res):
            try:
                f = dialog.select_folder_finish(res)
            except GLib.Error:
                return
            if f is not None and f.get_path():
                settings["audio_dir" if settings["kind"] == "audio" else "video_dir"] = f.get_path()
                self._sync_dest()
        d.select_folder(self, None, done)

    # ---------------------------------------------------------------- télécharger

    def options(self) -> ytdlp.Options:
        return ytdlp.Options(kind=settings["kind"], quality=settings["video_quality"],
                             audio_format=settings["audio_format"], subtitles=settings["subtitles"],
                             sub_langs=sub_langs(), cookies=settings["cookies_browser"])

    def download(self):
        info = self.info
        if info is None:
            return
        opts = self.options()
        opts.live = info.live
        if info.live:
            opts.subtitles = False
        dest = user_dir(opts.kind)
        if info.playlist:
            dest = os.path.join(dest, folder_name(info.title))
            items = info.entries
        else:
            items = [info]
        for it in items:
            self.queue.add(jb.Job(it.url, it.title, dest, opts, thumbnail=it.thumbnail or info.thumbnail,
                                  uploader=it.uploader, duration=it.duration))
        self.url_row.set_text("")
        self.forget_info()
        toast(self, ntr("Téléchargement lancé", "{n} téléchargements lancés", len(items)).format(n=len(items)))

    def retry(self, job: jb.Job):
        self.forget(job)
        self.queue.add(jb.Job(job.url, job.title, job.dest, job.opts, thumbnail=job.thumbnail,
                              uploader=job.uploader, duration=job.duration))

    def forget(self, job: jb.Job):
        with self.queue.lock:
            if job in self.queue.jobs and job.state in jb.FINISHED:
                self.queue.jobs.remove(job)
        row = self.rows.pop(job.id, None)
        if row is not None:
            self.listbox.remove(row)
        self.sync()

    def clear_finished(self):
        for j in [j for j in self.queue.jobs if j.state in jb.FINISHED]:
            self.forget(j)

    def job_changed(self, job: jb.Job):
        """Appelé dans la boucle GLib (l'application y repasse les rappels des fils)."""
        row = self.rows.get(job.id)
        if row is None:
            if job in self.queue.jobs:
                self._add_row(job)
        else:
            row.update()
        self.sync()

    def _add_row(self, job: jb.Job):
        row = JobRow(self, job)
        self.rows[job.id] = row
        self.listbox.prepend(row)

    # ---------------------------------------------------------------- clavier, fermeture

    def _on_key(self, ctl, keyval, keycode, state):
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        focus = self.get_focus()
        typing = isinstance(focus, (Gtk.Text, Gtk.Editable))
        if ctrl and keyval in (Gdk.KEY_v, Gdk.KEY_V) and not typing:
            self.paste()
            return True
        if keyval == Gdk.KEY_Escape and not ctrl and self.card.get_visible():
            self.forget_info()
            return True
        if ctrl:                                        # Ctrl+? sur tous les claviers (repris de Nausicaa)
            typed = keyval
            try:
                ok, typed, *_ = self.get_display().translate_key(keycode, state & ~Gdk.ModifierType.CONTROL_MASK, 0)
                if not ok:
                    typed = keyval
            except (TypeError, ValueError, AttributeError):
                typed = keyval
            if Gdk.keyval_to_unicode(typed) == ord("?"):
                self.activate_action("win.show-help-overlay", None)
                return True
        return False

    def _present(self, w: Gtk.Window):
        w.set_transient_for(self)
        w.present()

    def _on_close(self, *_):
        settings["window_maximized"] = self.is_maximized()
        if not self.is_maximized():
            w, h = self.get_default_size()
            if w > 0 and h > 0:
                settings["window_width"], settings["window_height"] = w, h
        return self.app.window_closing(self)
