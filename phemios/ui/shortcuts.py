"""Fenêtre « Raccourcis clavier » (Gtk.ShortcutsWindow, décrite en XML : add_section n'existe qu'à
partir de GTK 4.14, le XML marche partout)."""

from __future__ import annotations

from xml.sax.saxutils import escape

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk  # noqa: E402

from ..i18n import tr  # noqa: E402


def _groups():
    return [
        (tr("Téléchargements"), [
            ("<Control>v", tr("Coller un lien")),
            ("<Control>l", tr("Aller au champ du lien")),
            ("Return", tr("Analyser le lien / télécharger")),
            ("Escape", tr("Oublier le lien analysé")),
        ]),
        (tr("Fenêtre"), [
            ("<Control>comma", tr("Préférences")),
            ("F1 <Control>question", tr("Raccourcis clavier")),
            ("<Control>w", tr("Fermer la fenêtre")),
            ("<Control>q", tr("Quitter")),
        ]),
    ]


def shortcuts_window() -> Gtk.ShortcutsWindow:
    # max-height : tout sur UNE page. Sur deux pages, GTK 4.14 ajoute des boutons « 1 / 2 » dont les
    # étiquettes se mesurent en négatif (« GtkLabel reported min width -4 », vu chez Tof) ; la ligne
    # « Raccourcis clavier » ajoutée en 1.0.3 avait fait passer la fenêtre à deux pages.
    parts =['<interface><object class="GtkShortcutsWindow" id="win"><property name="modal">1</property>'
             '<child><object class="GtkShortcutsSection"><property name="section-name">main</property>'
             '<property name="max-height">12</property>']
    for title, rows in _groups():
        parts.append(f'<child><object class="GtkShortcutsGroup"><property name="title">{escape(title)}</property>')
        for accel, text in rows:
            parts.append('<child><object class="GtkShortcutsShortcut">')
            if accel:
                parts.append(f'<property name="accelerator">{escape(accel)}</property>')
            else:
                parts.append('<property name="shortcut-type">gesture</property><property name="icon">'
                             '<object class="GThemedIcon"><property name="name">input-mouse-symbolic</property>'
                             '</object></property>')
            parts.append(f'<property name="title">{escape(text)}</property></object></child>')
        parts.append('</object></child>')
    parts.append('</object></child></object></interface>')
    Gio.ThemedIcon.new("x")             # type GThemedIcon enregistré : le XML le crée par son nom
    builder = Gtk.Builder.new_from_string("".join(parts), -1)
    return builder.get_object("win")
