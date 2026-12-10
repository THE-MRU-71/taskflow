import re
from datetime import datetime

from . import i18n

MONTHS_FR = [
    "janvier", "fevrier", "mars", "avril", "mai", "juin",
    "juillet", "aout", "septembre", "octobre", "novembre", "decembre",
]
# Affichage accentue (i18n.ACCENTS) ; les formes sans accents restent pour
# les tests historiques, qui comparent les pages aux cles du code.
MONTHS_FR_ACCENTS = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]
DAYS_FR = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
DAYS_FULL_FR = [
    "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche",
]
MONTHS_EN = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
DAYS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAYS_FULL_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _en() -> bool:
    return i18n.langue() == "en"


def days_short() -> list[str]:
    """Jours abreges dans la langue courante (lun / Mon...)."""
    return DAYS_EN if _en() else DAYS_FR


def month_name(month: int) -> str:
    if _en():
        return MONTHS_EN[month - 1]
    return (MONTHS_FR_ACCENTS if i18n.ACCENTS else MONTHS_FR)[month - 1]


def day_name(weekday: int) -> str:
    return (DAYS_FULL_EN if _en() else DAYS_FULL_FR)[weekday]

# Paliers proposes pour les durees. On ne saisit plus un nombre libre :
# une liste courte se remplit plus vite et rend les durees comparables
# entre elles, ce qui ameliore la qualite de l'apprentissage.
DURATION_CHOICES = [
    10, 15, 20, 30, 45,
    60, 90, 120, 150, 180,
    240, 300, 360, 420, 480,
]

# Relances possibles, en jours.
REMINDER_FREQUENCIES = [1, 2, 3, 7]


def fmt_minutes(minutes) -> str:
    """90 -> 1h30 | 45 -> 45min | 480 -> 8h | None -> --"""
    if minutes is None:
        return "--"
    minutes = int(minutes)
    if minutes < 60:
        return f"{minutes}min"
    hours, rest = divmod(minutes, 60)
    return f"{hours}h" if rest == 0 else f"{hours}h{rest:02d}"


def snap_minutes(minutes):
    """Ramene une duree quelconque au palier le plus proche.

    Sert a deux choses : afficher une suggestion calculee (par ex. 97 min)
    sur un palier existant (90 min), et pre-selectionner la bonne option
    d'une liste deroulante pour une tache creee avant cette version.
    """
    if minutes is None:
        return None
    minutes = int(minutes)
    if minutes <= 0:
        return None
    return min(DURATION_CHOICES, key=lambda choice: abs(choice - minutes))


DUREE_MAX = 7 * 24 * 60   # une semaine : au-dela, c'est une faute de frappe

_DUREE_HM = re.compile(
    r"^(?:(?P<h>\d+(?:[.,]\d+)?)\s*(?:h|hr|hrs|heures?|hours?))?"
    r"\s*(?:(?P<m>\d+)\s*(?:m|mn|min|mins|minutes?)?)?$"
)
_DUREE_DEUX_POINTS = re.compile(r"^(?P<h>\d+):(?P<m>[0-5]\d)$")


def parse_duree(texte) -> int | None:
    """Duree ecrite librement -> minutes, ou None si illisible.

    90 | 90min | 45 m | 1h | 1h30 | 1 h 30 min | 1,5h | 1.5 h | 1:30 | 2 heures
    Un nombre seul compte en minutes. Les decimales ne valent que pour les
    heures (« 1,5h » = 90 min) : « 1,5h30 » est refuse plutot que devine.
    """
    s = str(texte or "").strip().lower()
    if not s:
        return None
    m = _DUREE_DEUX_POINTS.match(s)
    if m:
        total = int(m["h"]) * 60 + int(m["m"])
    else:
        m = _DUREE_HM.match(s)
        if not m or (m["h"] is None and m["m"] is None):
            return None
        heures = m["h"].replace(",", ".") if m["h"] else None
        if heures and "." in heures and m["m"]:
            return None
        total = round(float(heures) * 60) if heures else 0
        total += int(m["m"]) if m["m"] else 0
    return total if 1 <= total <= DUREE_MAX else None


def duration_options() -> list[tuple[int, str]]:
    """[(10, '10min'), (60, '1h'), ...] pour construire les listes deroulantes."""
    return [(value, fmt_minutes(value)) for value in DURATION_CHOICES]


def parse_time_of_day(raw: str | None, fallback: tuple[int, int] = (8, 0)):
    """'07:30' -> (7, 30). Renvoie fallback si la saisie est inexploitable."""
    try:
        hour, minute = str(raw).strip().split(":")[:2]
        hour, minute = int(hour), int(minute)
    except (AttributeError, TypeError, ValueError):
        return fallback
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return fallback
    return hour, minute


def fmt_date(value: datetime | None) -> str:
    """12 octobre a 14:30 / 12 October at 14:30"""
    if value is None:
        return i18n.t("sans echeance")
    if _en():
        return f"{value.day} {month_name(value.month)} at {value:%H:%M}"
    a = "à" if i18n.ACCENTS else "a"
    return f"{value.day} {month_name(value.month)} {a} {value:%H:%M}"


def fmt_day(value) -> str:
    """date(2026, 8, 21) -> 'vendredi 21 aout' / 'Friday 21 August'"""
    if value is None:
        return ""
    return f"{day_name(value.weekday())} {value.day} {month_name(value.month)}"


def month_label(year: int, month: int) -> str:
    return f"{month_name(month)} {year}"


def relative_days(deadline: datetime | None) -> str:
    if deadline is None:
        return ""
    delta = deadline.date() - datetime.now().date()
    days = delta.days
    if days < 0:
        return i18n.t("en retard de {0} j", abs(days))
    if days == 0:
        return i18n.t("aujourd'hui")
    if days == 1:
        return i18n.t("demain")
    return i18n.t("dans {0} j", days)


def frequency_label(days: int) -> str:
    days = max(int(days or 1), 1)
    if days == 1:
        return i18n.t("tous les jours")
    if days == 7:
        return i18n.t("toutes les semaines")
    return i18n.t("tous les {0} jours", days)


# --- saisies : formes acceptees ---------------------------------------------
# Ces garde-fous servent surtout aux traitements partages (rappels, recap,
# mails) : une valeur hors norme saisie sur UN compte ne doit jamais pouvoir
# les faire echouer pour les autres.

ANNEE_MIN, ANNEE_MAX = 2000, 2100
_EMAIL = re.compile(r"^[^@\s\x00-\x1f\x7f]+@[^@\s\x00-\x1f\x7f]+\.[^@\s\x00-\x1f\x7f]+$")


def une_ligne(texte, limite: int | None = None) -> str:
    """Texte sur une seule ligne, sans caracteres de controle (titres)."""
    s = "".join(c if c.isprintable() else " " for c in str(texte or ""))
    s = " ".join(s.split())
    return s[:limite] if limite else s


def date_plausible(d):
    """La date si son annee est raisonnable (2000-2100), sinon None."""
    if d is None:
        return None
    return d if ANNEE_MIN <= d.year <= ANNEE_MAX else None


def email_valide(adresse: str) -> bool:
    return bool(adresse) and len(adresse) <= 255 and _EMAIL.match(adresse) is not None
