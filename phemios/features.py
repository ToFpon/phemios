"""Fonctionnalités facultatives de Phémios, toutes désactivables sans redémarrage.

Chaque fonctionnalité se consulte au moment de l'usage (enabled(id)), jamais à l'import :
Préférences → Fonctionnalités l'active ou la coupe tout de suite. (Repris d'Éos.)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from .i18n import tr
from .settings import settings


@dataclass(frozen=True)
class Feature:
    id: str
    title: str
    description: str
    icon: str
    default: bool = True
    available: Optional[Callable[[], bool]] = None    # composant indispensable présent ? (sinon grisée)
    missing: str = ""                                 # ce qu'il faut installer


FEATURES = [
    Feature("auto_update", tr("Mettre yt-dlp à jour tout seul"),
            tr("Une fois par semaine, la copie de yt-dlp de Phémios est mise à jour (les sites changent souvent, "
               "une vieille version ne marche plus) ; celle du système n'est jamais touchée"),
            "software-update-available-symbolic"),
    Feature("notify", tr("Prévenir à la fin"),
            tr("Une notification quand un téléchargement est fini ou a échoué"),
            "preferences-system-notifications-symbolic"),
    Feature("inhibit", tr("Empêcher la mise en veille"),
            tr("L'ordinateur ne se met pas en veille pendant un téléchargement"),
            "weather-clear-night-symbolic"),
    Feature("clipboard", tr("Proposer le lien copié"),
            tr("À l'ouverture de la fenêtre, un lien copié dans le presse-papiers est proposé tout de suite"),
            "edit-paste-symbolic"),
]

BY_ID = {f.id: f for f in FEATURES}


def enabled(fid: str) -> bool:
    f = BY_ID.get(fid)
    if f is None:
        return False
    value = settings["features"].get(fid, f.default)
    return value if isinstance(value, bool) else f.default     # « "no" » écrit à la main ne vaut pas vrai


def blocked(fid: str) -> bool:
    f = BY_ID.get(fid)
    return f is not None and f.available is not None and not f.available()


def set_enabled(fid: str, value: bool):
    feats = dict(settings["features"])
    feats[fid] = bool(value)
    settings["features"] = feats
