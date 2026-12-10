"""Ajout rapide : une ligne de texte devient une tache.

    « Rappeler le garage demain a 14h 30min #Perso ! »
      -> titre « Rappeler le garage », demain 14h00, 30 min, categorie Perso,
         priorite haute.

Les regles sont volontairement simples et previsibles plutot que « malignes » :
un apercu montre l'interpretation avant validation, et ce qui n'est pas
reconnu reste dans le titre -- rien n'est perdu en silence.

  Echeance : aujourd'hui, ce soir, demain, apres-demain, lundi...dimanche
             (le prochain), dans 3 jours, dans 2 semaines, semaine prochaine,
             le 12, 12/10, 12/10/2026
  Heure    : a 14h, a 14h30, vers 9h, 14:30. Sans heure : 18h00 (comme le
             formulaire complet). Ce soir : 19h00.
  Duree    : 30min, 45 mn, 1h30, 2h. Un nombre d'heures seul vaut une duree
             jusqu'a 6h ; a partir de 7h, c'est une heure (« 9h » = a 9h00).
  Categorie: #Perso, #Travail (cree si elle n'existe pas)
  Priorite : ! ou !! (haute), !bas (basse)
"""

import re
import unicodedata
from datetime import date, datetime, time, timedelta

from . import i18n

HEURE_DEFAUT = time(18, 0)
HEURE_SOIR = time(19, 0)
MAX_MINUTES = 24 * 60
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
# Les mots anglais sont reconnus dans les deux langues de l'interface : on
# tape comme on pense, et « tomorrow » n'a pas d'autre sens en francais.
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
JOURS_COURTS = {"lun": 0, "mar": 1, "mer": 2, "jeu": 3, "ven": 4, "sam": 5, "dim": 6}
LIBELLES_JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def _sans_accents(texte: str) -> str:
    """Meme longueur que l'original : les positions trouvees dans la version
    sans accents servent a decouper l'original. Chaque caractere accentue
    precompose donne exactement une lettre de base."""
    resultat = []
    for c in texte:
        base = unicodedata.normalize("NFD", c)[0]
        resultat.append(base if len(base) == 1 else c)
    bas = "".join(resultat).lower().replace("’", "'")
    # Quelques rares caracteres changent de longueur en minuscule (« İ »).
    # Les positions ne correspondraient plus : on garde alors l'original.
    return bas if len(bas) == len(texte) else texte


class _Texte:
    """Le texte en cours d'analyse. Chaque motif reconnu est efface (remplace
    par des espaces) pour ne pas etre relu par le motif suivant, et ce qui
    reste a la fin forme le titre."""

    def __init__(self, brut: str):
        self.brut = brut
        self.bas = _sans_accents(brut)

    def chercher(self, motif: str):
        return re.search(motif, self.bas, re.I)

    def effacer(self, m) -> None:
        a, b = m.span()
        self.bas = self.bas[:a] + " " * (b - a) + self.bas[b:]
        self.brut = self.brut[:a] + " " * (b - a) + self.brut[b:]

    def reste(self) -> str:
        titre = " ".join(self.brut.split())
        return titre.strip(" ,;:-")


def _prochain(jour: int, aujourd: date) -> date:
    ecart = (jour - aujourd.weekday()) % 7
    return aujourd + timedelta(days=ecart or 7)


def _jour_du_mois(j: int, aujourd: date) -> date | None:
    """« le 12 » : le 12 de ce mois, ou du suivant s'il est deja passe."""
    for decalage in (0, 1, 2):
        mois = (aujourd.month - 1 + decalage) % 12 + 1
        annee = aujourd.year + (aujourd.month - 1 + decalage) // 12
        try:
            d = date(annee, mois, j)
        except ValueError:
            continue
        if d >= aujourd:
            return d
    return None


def parse(texte: str, now: datetime | None = None) -> dict:
    """Analyse une ligne. Renvoie titre, echeance, minutes, categorie,
    priorite, et la liste de ce qui a ete reconnu (pour l'apercu)."""
    now = now or datetime.now()
    aujourd = now.date()
    t = _Texte((texte or "").strip()[:300])
    reconnu: list[str] = []
    jour: date | None = None
    heure: time | None = None
    minutes: int | None = None
    categorie: str | None = None
    priorite: int | None = None

    # --- categorie : #Nom (tirets et soulignes deviennent des espaces)
    m = t.chercher(r"(?:^|\s)#([\w][\w-]{0,40})")
    if m:
        debut = m.start(1)
        categorie = t.brut[debut:m.end(1)].replace("_", " ").replace("-", " ").strip()
        t.effacer(m)

    # --- priorite
    m = t.chercher(r"(?:^|\s)!(?:bas|basse|low|3)(?=\s|$)")
    if m:
        priorite = 3
        t.effacer(m)
    else:
        m = t.chercher(r"(?:^|\s)(?:!!?|!haut|!haute|!high|!1)(?=\s|$)")
        if m:
            priorite = 1
            t.effacer(m)

    # --- heure explicite : « a 14h », « vers 9h30 », « 14:30 » ;
    #     en anglais « at 2pm », « 2:30pm », « at 14:00 »
    m = t.chercher(r"(?:^|\s)(?:at\s+|around\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)(?=\s|$|[,.;])")
    if m and 1 <= int(m.group(1)) <= 12 and int(m.group(2) or 0) < 60:
        h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
        heure = time(h, int(m.group(2) or 0))
        t.effacer(m)
    if heure is None:
        m = t.chercher(r"(?:^|\s)(?:a|vers)\s+(\d{1,2})\s*h\s*(\d{2})?(?=\s|$|[,.;])")
        if not m:
            m = t.chercher(r"(?:^|\s)(?:at\s+|around\s+)?(\d{1,2}):(\d{2})(?=\s|$|[,.;])")
        if m and int(m.group(1)) < 24 and int(m.group(2) or 0) < 60:
            heure = time(int(m.group(1)), int(m.group(2) or 0))
            t.effacer(m)

    # --- duree : minutes, puis heures (avec la regle des 6 heures)
    m = t.chercher(r"(?:^|\s)(\d{1,3})\s*(?:min|mins|minutes?|mn)(?=\s|$|[,.;])")
    if m:
        minutes = int(m.group(1))
        t.effacer(m)
    elif (m := t.chercher(r"(?:^|\s)(\d{1,2})\s*(?:hours?|hrs?|heures?)(?=\s|$|[,.;])")):
        # « 2 hours », « 3 heures » : le mot ne laisse aucun doute, c'est une duree.
        minutes = int(m.group(1)) * 60
        t.effacer(m)
    else:
        m = t.chercher(r"(?:^|\s)(\d{1,2})\s*h\s*(\d{2})?(?:min)?(?=\s|$|[,.;])")
        if m:
            h, mn = int(m.group(1)), int(m.group(2) or 0)
            if h <= 6:
                minutes = h * 60 + mn
                t.effacer(m)
            elif heure is None and h < 24 and mn < 60:
                heure = time(h, mn)
                t.effacer(m)

    # --- echeance
    regles = [
        (r"(?:^|\s)(?:aujourd'hui|aujourdhui|auj)(?=\s|$|[,.;])", lambda m: aujourd),
        (r"(?:^|\s)ce\s+soir(?=\s|$|[,.;])", lambda m: aujourd),
        (r"(?:^|\s)apres[- ]demain(?=\s|$|[,.;])", lambda m: aujourd + timedelta(days=2)),
        (r"(?:^|\s)demain(?=\s|$|[,.;])", lambda m: aujourd + timedelta(days=1)),
        (r"(?:^|\s)semaine\s+prochaine(?=\s|$|[,.;])", lambda m: _prochain(0, aujourd)),
        (r"(?:^|\s)dans\s+(\d{1,3})\s+jours?(?=\s|$|[,.;])",
         lambda m: aujourd + timedelta(days=int(m.group(1)))),
        (r"(?:^|\s)dans\s+(\d{1,2})\s+semaines?(?=\s|$|[,.;])",
         lambda m: aujourd + timedelta(weeks=int(m.group(1)))),
        (r"(?:^|\s)(?:(?:ce|le)\s+)?(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)(?:\s+prochain)?(?=\s|$|[,.;])",
         lambda m: _prochain(JOURS.index(m.group(1).lower()), aujourd)),
        (r"(?:^|\s)(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?(?=\s|$|[,;])", None),
        (r"(?:^|\s)le\s+(\d{1,2})(?:er)?(?=\s|$|[,.;])",
         lambda m: _jour_du_mois(int(m.group(1)), aujourd)),
        # --- anglais
        (r"(?:^|\s)today(?=\s|$|[,.;])", lambda m: aujourd),
        (r"(?:^|\s)tonight(?=\s|$|[,.;])", lambda m: aujourd),
        (r"(?:^|\s)(?:the\s+)?day\s+after\s+tomorrow(?=\s|$|[,.;])", lambda m: aujourd + timedelta(days=2)),
        (r"(?:^|\s)(?:tomorrow|tmrw)(?=\s|$|[,.;])", lambda m: aujourd + timedelta(days=1)),
        (r"(?:^|\s)next\s+week(?=\s|$|[,.;])", lambda m: _prochain(0, aujourd)),
        (r"(?:^|\s)in\s+(\d{1,3})\s+days?(?=\s|$|[,.;])",
         lambda m: aujourd + timedelta(days=int(m.group(1)))),
        (r"(?:^|\s)in\s+(\d{1,2})\s+weeks?(?=\s|$|[,.;])",
         lambda m: aujourd + timedelta(weeks=int(m.group(1)))),
        (r"(?:^|\s)(?:(?:on|next|this)\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?=\s|$|[,.;])",
         lambda m: _prochain(DAYS.index(m.group(1).lower()), aujourd)),
        (r"(?:^|\s)on\s+the\s+(\d{1,2})(?:st|nd|rd|th)?(?=\s|$|[,.;])",
         lambda m: _jour_du_mois(int(m.group(1)), aujourd)),
    ]
    for motif, calcul in regles:
        m = t.chercher(motif)
        if not m:
            continue
        if calcul is None:   # 12/10 ou 12/10/2026
            j, mo = int(m.group(1)), int(m.group(2))
            an = m.group(3)
            annee = (2000 + int(an) if an and len(an) == 2 else int(an)) if an else aujourd.year
            try:
                d = date(annee, mo, j)
            except ValueError:
                continue
            if not an and d < aujourd:
                d = date(annee + 1, mo, j) if not (mo == 2 and j == 29) else d
            jour = d
        else:
            jour = calcul(m)
            if jour is None:
                continue
        if ("soir" in m.group(0).lower() or "tonight" in m.group(0).lower()) and heure is None:
            heure = HEURE_SOIR
        t.effacer(m)
        break

    # Une heure sans date : aujourd'hui, ou demain si elle est deja passee.
    if heure is not None and jour is None:
        jour = aujourd if datetime.combine(aujourd, heure) > now else aujourd + timedelta(days=1)

    echeance = datetime.combine(jour, heure or HEURE_DEFAUT) if jour else None
    if minutes is not None:
        minutes = max(1, min(minutes, MAX_MINUTES))

    # Apercu dans la langue de l'interface. i18n.t et non t : ici, t est le
    # texte en cours d'analyse.
    if echeance:
        reconnu.append(i18n.t("echeance {0}", formater(echeance, now)))
    if minutes:
        reconnu.append(i18n.t("duree {0}", minutes_lisibles(minutes)))
    if categorie:
        reconnu.append(i18n.t("categorie {0}", categorie))
    if priorite == 1:
        reconnu.append(i18n.t("priorite haute"))
    elif priorite == 3:
        reconnu.append(i18n.t("priorite basse"))

    return {
        "title": t.reste()[:200],
        "deadline": echeance,
        "minutes": minutes,
        "category": categorie,
        "priority": priorite,
        "recognized": reconnu,
    }


def minutes_lisibles(m: int) -> str:
    h, mn = divmod(m, 60)
    if not h:
        return f"{mn} min"
    return f"{h}h{mn:02d}" if mn else f"{h}h"


def formater(d: datetime, now: datetime | None = None) -> str:
    now = now or datetime.now()
    ecart = (d.date() - now.date()).days
    nom = {0: i18n.t("aujourd'hui"), 1: i18n.t("demain"), 2: i18n.t("apres-demain")}.get(ecart)
    if nom is None:
        from .utils import day_name
        nom = f"{day_name(d.weekday())} {d.day:02d}/{d.month:02d}"
        if d.year != now.year:
            nom += f"/{d.year}"
    return i18n.t("{0} a {1}", nom, f"{d.hour}h{d.minute:02d}")
