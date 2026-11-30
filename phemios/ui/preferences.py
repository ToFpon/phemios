"""Préférences (Adw.PreferencesWindow : vraie fenêtre, le thème du système s'y applique). Repris d'Éos, plus la page
yt-dlp (version, moteur JavaScript, mise à jour)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import features  # noqa: E402
from ..backend import ytdlp  # noqa: E402
from ..i18n import LANGUAGE_NAMES, tr  # noqa: E402
from ..settings import settings  # noqa: E402
from .common import combo_row, shown  # noqa: E402

def bookmark_content(title: str) -> Gdk.ContentProvider:
    """Ce que reçoit la barre des favoris : l'adresse javascript: et son titre, dans les formats que lisent Firefox
    (text/x-moz-url, UTF-16) et Chromium (_NETSCAPE_URL, text/uri-list)."""
    url = ytdlp.bookmarklet()
    providers = [
        Gdk.ContentProvider.new_for_bytes("text/x-moz-url", GLib.Bytes.new(f"{url}\n{title}".encode("utf-16-le"))),
        Gdk.ContentProvider.new_for_bytes("_NETSCAPE_URL", GLib.Bytes.new(f"{url}\n{title}".encode())),
        Gdk.ContentProvider.new_for_bytes("text/uri-list", GLib.Bytes.new(f"{url}\r\n".encode())),
        Gdk.ContentProvider.new_for_bytes("text/plain;charset=utf-8", GLib.Bytes.new(url.encode())),
    ]
    return Gdk.ContentProvider.new_union(providers)


YTDLP_SITE = "https://github.com/yt-dlp/yt-dlp"
DENO_SITE = "https://deno.com"


def link(url: str, text: str) -> str:
    return f'<a href="{GLib.markup_escape_text(url)}">{GLib.markup_escape_text(text)}</a>'


def toast_in(prefs: Adw.PreferencesWindow, text: str):
    t = Adw.Toast.new(text)
    t.set_use_markup(False)
    prefs.add_toast(t)


BROWSERS = ("", "firefox", "chromium", "chrome", "brave", "vivaldi", "opera", "edge")


def apply_theme():
    Adw.StyleManager.get_default().set_color_scheme({
        "light": Adw.ColorScheme.FORCE_LIGHT,
        "dark": Adw.ColorScheme.FORCE_DARK,
    }.get(settings["theme"], Adw.ColorScheme.DEFAULT))


def _choice(title: str, key: str, labels: list[str], values: list, subtitle: str = "") -> Adw.ComboRow:
    cur = settings[key]
    row = combo_row(title, labels, values.index(cur) if cur in values else 0, subtitle)
    row.connect("notify::selected", lambda r, *_: settings.__setitem__(key, values[r.get_selected()]))
    return row


class PreferencesWindow(Adw.PreferencesWindow):
    def __init__(self, parent=None):
        super().__init__(title=tr("Préférences"), search_enabled=False, default_width=760, default_height=620,
                         transient_for=parent)
        self.parent_window = parent
        self.add(self._general())
        self.add(self._ytdlp())
        self.add(self._browser())
        self.add(self._features())

    def _general(self) -> Adw.PreferencesPage:
        page = Adw.PreferencesPage(title=tr("Général"), icon_name="preferences-system-symbolic", name="general")
        look = Adw.PreferencesGroup(title=tr("Apparence"))
        theme = _choice(tr("Style"), "theme", [tr("Comme le système"), tr("Clair"), tr("Sombre")],
                        ["system", "light", "dark"])
        theme.connect("notify::selected", lambda *_: apply_theme())
        look.add(theme)
        codes = list(LANGUAGE_NAMES)
        look.add(_choice(tr("Langue"), "language", [tr("Comme le système")] + [LANGUAGE_NAMES[c] for c in codes[1:]],
                         codes, tr("Appliquée au prochain démarrage")))
        page.add(look)

        dl = Adw.PreferencesGroup(title=tr("Téléchargements"))
        from .window import user_dir
        for key, kind, title in (("video_dir", "video", tr("Dossier des vidéos")),
                                 ("audio_dir", "audio", tr("Dossier de la musique"))):
            row = Adw.ActionRow(subtitle_selectable=True)
            row.set_use_markup(False)
            row.set_title(title)
            row.set_subtitle(shown(user_dir(kind)))
            b = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                           tooltip_text=tr("Choisir le dossier"))
            b.connect("clicked", lambda _b, k=key, kd=kind, r=row: self._pick(k, kd, r))
            row.add_suffix(b)
            dl.add(row)
        par = Adw.SpinRow.new_with_range(1, 4, 1)
        par.set_title(tr("Téléchargements simultanés"))
        par.set_value(settings["parallel"])
        par.connect("notify::value", lambda r, *_: settings.__setitem__("parallel", int(r.get_value())))
        dl.add(par)
        dl.add(_choice(tr("Cookies du navigateur"), "cookies_browser",
                       [tr("Aucun"), "Firefox", "Chromium", "Google Chrome", "Brave", "Vivaldi", "Opera", "Edge"],
                       list(BROWSERS),
                       tr("Pour les vidéos qui demandent d'être connecté (âge, abonnés) : yt-dlp lit la session "
                          "de ce navigateur")))
        page.add(dl)
        return page

    def _pick(self, key: str, kind: str, row: Adw.ActionRow):
        from .window import user_dir
        d = Gtk.FileDialog(title=tr("Choisir le dossier"), modal=True)
        d.set_initial_folder(Gio.File.new_for_path(user_dir(kind)))

        def done(dialog, res):
            try:
                f = dialog.select_folder_finish(res)
            except GLib.Error:
                return
            if f is not None and f.get_path():
                settings[key] = f.get_path()
                row.set_subtitle(shown(f.get_path()))
        d.select_folder(self, None, done)

    def _ytdlp(self) -> Adw.PreferencesPage:
        page = Adw.PreferencesPage(title="yt-dlp", icon_name="software-update-available-symbolic", name="ytdlp")
        intro = Adw.PreferencesGroup()
        # Liens vers les projets (demande d'un utilisateur : savoir ce qu'on installe avant de cliquer).
        self.intro_label = Gtk.Label(
            label=tr("Phémios télécharge avec {ytdlp}. Les sites changent souvent : une version de quelques semaines "
                     "peut ne plus marcher. Phémios peut garder sa propre copie à jour (dans votre dossier personnel, "
                     "sans droits d'administrateur). Pour YouTube, il faut aussi {deno}, un moteur JavaScript : il "
                     "est installé avec, s'il manque.").format(ytdlp=link(YTDLP_SITE, "yt-dlp"),
                                                                deno=link(DENO_SITE, "deno")),
            use_markup=True, wrap=True, xalign=0, css_classes=["dim-label"])
        intro.add(self.intro_label)
        page.add(intro)
        group = Adw.PreferencesGroup()
        self.version_row = Adw.ActionRow()
        self.version_row.set_use_markup(False)
        self.version_row.set_title(tr("Version"))
        group.add(self.version_row)
        self.js_row = Adw.ActionRow()
        self.js_row.set_use_markup(False)
        self.js_row.set_title(tr("Moteur JavaScript"))
        group.add(self.js_row)
        box = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=12)
        self.update_button = Gtk.Button(css_classes=["pill", "suggested-action"])
        self.update_button.connect("clicked", lambda *_: self._update())
        box.append(self.update_button)
        self.spinner = Gtk.Spinner(visible=False)
        box.append(self.spinner)
        group.add(box)
        # Journal de la mise à jour (comme le terminal de l'installateur .deb d'Odysseus) : ce qui est téléchargé,
        # d'où, les empreintes, où c'est posé — transparence, et de quoi chercher si ça échoue.
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=8, bottom_margin=8, left_margin=8,
                                     right_margin=8, css_classes=["terminal-view"])
        self.log_buf = self.log_view.get_buffer()
        self.log_scroll = Gtk.ScrolledWindow(child=self.log_view, min_content_height=200, margin_top=12,
                                             css_classes=["card"], visible=False)
        group.add(self.log_scroll)
        page.add(group)
        self._refresh()
        return page

    def log_text(self) -> str:
        return self.log_buf.get_text(self.log_buf.get_start_iter(), self.log_buf.get_end_iter(), False)

    def _log(self, text: str):
        """Appelé depuis le fil de la mise à jour."""
        def add():
            self.log_buf.insert(self.log_buf.get_end_iter(), text)
            adj = self.log_scroll.get_vadjustment()
            GLib.idle_add(lambda: (adj.set_value(adj.get_upper()), False)[1])
            return False
        GLib.idle_add(add)

    def _refresh(self):
        src = ytdlp.source()
        from .window import run_bg

        def done(v, _err):
            label = {"own": tr("{v} (copie de Phémios)"), "system": tr("{v} (installé sur le système)")}.get(src)
            self.version_row.set_subtitle(label.format(v=v or "?") if label else tr("Pas installé"))
        if src == "none":
            done(None, None)
        else:
            run_bg(ytdlp.version, done)
        name, path = ytdlp.js_runtime()
        if name:
            where = tr("copie de Phémios") if path == ytdlp.own_deno() else path
            self.js_row.set_subtitle(f"{name} ({where})")
        else:
            self.js_row.set_subtitle(tr("Aucun : YouTube demande deno ; il sera installé avec la mise à jour"))
        self.update_button.set_label(tr("Installer yt-dlp") if src == "none" else tr("Mettre à jour yt-dlp"))

    def _update(self):
        app = Gio.Application.get_default()
        self.update_button.set_sensitive(False)
        self.log_buf.set_text("")
        self.log_scroll.set_visible(True)
        self.spinner.set_visible(True)
        self.spinner.start()

        def done(_res, _err):
            self.spinner.stop()
            self.spinner.set_visible(False)
            self.update_button.set_sensitive(True)
            self._refresh()
        app.update_tools(self, done=done, log=self._log)

    def _browser(self) -> Adw.PreferencesPage:
        """Favori « Télécharger avec Phémios » (bookmarklet) : sans extension ni boutique (choix de Tof)."""
        page = Adw.PreferencesPage(title=tr("Navigateur"), icon_name="web-browser-symbolic", name="browser")
        group = Adw.PreferencesGroup(
            title=tr("Télécharger depuis le navigateur"),
            description=tr("1. Affichez la barre des favoris de votre navigateur (Ctrl+Maj+B).\n"
                           "2. Glissez-y le bouton ci-dessous.\n"
                           "3. Sur la page d'une vidéo ou d'une musique, cliquez ce favori : la première fois, "
                           "autorisez le navigateur à ouvrir Phémios (cochez « toujours »)."))
        box = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=6, margin_bottom=6)
        self.bookmark = Gtk.Button(css_classes=["pill", "suggested-action"],
                                   tooltip_text=tr("Glissez ce bouton dans la barre des favoris"))
        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name="io.github.phemios.Phemios-symbolic"))
        content.append(Gtk.Label(label=tr("Télécharger avec Phémios")))
        self.bookmark.set_child(content)
        self.bookmark.connect("clicked", lambda b: toast_in(self, tr("Glissez-le dans la barre des favoris de "
                                                                      "votre navigateur")))
        drag = Gtk.DragSource(actions=Gdk.DragAction.COPY | Gdk.DragAction.LINK)
        drag.connect("prepare", lambda *_: bookmark_content(tr("Télécharger avec Phémios")))
        self.bookmark.add_controller(drag)
        box.append(self.bookmark)
        group.add(box)
        page.add(group)
        group = Adw.PreferencesGroup()                 # lignes et widgets dans un même groupe : lignes d'abord
        code = Adw.ActionRow(subtitle_selectable=True)
        code.set_use_markup(False)
        code.set_title(tr("Ou créez le favori vous-même, avec ce code comme adresse"))
        code.set_subtitle(ytdlp.bookmarklet())
        copy = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                          tooltip_text=tr("Copier"))
        copy.connect("clicked", lambda b: (b.get_clipboard().set(ytdlp.bookmarklet()),
                                           b.set_icon_name("object-select-symbolic")))
        code.add_suffix(copy)
        group.add(code)
        page.add(group)
        if Gio.AppInfo.get_default_for_uri_scheme(ytdlp.SCHEME) is None:
            warn = Adw.PreferencesGroup()
            row = Adw.ActionRow()
            row.set_use_markup(False)
            row.set_title(tr("Phémios n'est pas installé"))
            row.set_subtitle(tr("Le favori ouvre Phémios par des liens « phemios:// », que seul le paquet installé "
                                "déclare (lancé depuis les sources, le navigateur ne le trouvera pas)"))
            row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic"))
            warn.add(row)
            page.add(warn)
        return page

    def _features(self) -> Adw.PreferencesPage:
        page = Adw.PreferencesPage(title=tr("Fonctionnalités"), icon_name="application-x-addon-symbolic",
                                   name="features")
        group = Adw.PreferencesGroup(description=tr("Chaque fonctionnalité s'active ou se coupe tout de "
                                                    "suite, sans redémarrer Phémios"))
        self.feature_rows = {}
        for f in features.FEATURES:
            row = Adw.SwitchRow(title=f.title, subtitle=f.description, active=features.enabled(f.id))
            row.add_prefix(Gtk.Image(icon_name=f.icon))
            if features.blocked(f.id):
                row.set_active(False)
                row.set_subtitle(f.description + "\n⚠ " + f.missing)
                row.set_sensitive(False)
            row.connect("notify::active", lambda r, *_, fid=f.id: features.set_enabled(fid, r.get_active()))
            self.feature_rows[f.id] = row
            group.add(row)
        page.add(group)
        return page
