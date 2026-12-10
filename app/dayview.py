"""Vue jour du Calendrier (3.6.1) : une journee sur une grille horaire.

Ce module ne fait que du calcul (aucune requete, aucun HTML) : il recoit les
taches et les creneaux d'activites d'un jour et rend des blocs positionnes.

Ce qu'un bloc represente :
  - une ACTIVITE est a sa vraie place : elle commence a son heure et dure ce
    qu'elle dure (sport, rendez-vous...).
  - une TACHE n'a pas d'heure de debut dans Taskflow, seulement une echeance
    (« a finir avant 17 h ») et une duree estimee. Le bloc est donc la
    fenetre qui FINIT a l'echeance : 2 h estimees pour 17 h -> 15 h - 17 h.
    C'est une indication de « quand il faudrait s'y mettre au plus tard »,
    pas un rendez-vous : le gabarit le dit, et le dessine differemment.

Deux blocs qui se recouvrent sont places cote a cote, comme dans un agenda :
chaque groupe de blocs qui se touchent se partage la largeur.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

MINUTES_JOUR = 24 * 60
DUREE_INCONNUE = 30   # une tache sans estimation occupe une demi-heure
DUREE_MIN_VISIBLE = 20  # en dessous, le texte ne tient plus dans le bloc
HEURE_DEBUT = 7       # la grille montre au moins 7 h - 20 h...
HEURE_FIN = 20        # ...et s'etend si un bloc en sort


@dataclass
class Bloc:
    kind: str              # "task" ou "activity"
    obj: object            # la Task, ou le Slot d'activite
    debut: int             # minutes depuis minuit
    fin: int
    colonne: int = 0
    colonnes: int = 1
    # pour l'affichage
    haut: float = 0.0      # px depuis le haut de la grille
    hauteur: float = 0.0   # px
    gauche: float = 0.0    # % de la largeur
    largeur: float = 100.0  # %


@dataclass
class Journee:
    blocs: list = field(default_factory=list)
    heure_debut: int = HEURE_DEBUT
    heure_fin: int = HEURE_FIN
    px_heure: int = 56

    @property
    def heures(self) -> list[int]:
        return list(range(self.heure_debut, self.heure_fin))

    @property
    def hauteur(self) -> int:
        return (self.heure_fin - self.heure_debut) * self.px_heure

    def position(self, minutes: int) -> float:
        """px depuis le haut de la grille pour une heure du jour."""
        return (minutes - self.heure_debut * 60) * self.px_heure / 60


def _minutes(moment: datetime) -> int:
    return moment.hour * 60 + moment.minute


def bloc_tache(task) -> Bloc:
    duree = task.estimated_minutes or DUREE_INCONNUE
    fin = _minutes(task.deadline)
    # Echeance a minuit pile (00:00) : rien avant dans la journee, on montre
    # la tache tout en haut plutot que de la faire disparaitre.
    fin = max(fin, DUREE_MIN_VISIBLE)
    debut = max(fin - duree, 0)
    return Bloc("task", task, debut, fin)


def bloc_activite(slot) -> Bloc:
    debut = _minutes(slot.start_at)
    fin = min(debut + max(slot.minutes, 1), MINUTES_JOUR)
    return Bloc("activity", slot, debut, fin)


def _ranger(blocs: list[Bloc]) -> None:
    """Colonnes cote a cote pour les blocs qui se recouvrent.

    On parcourt les blocs par heure de debut. Un « groupe » rassemble les
    blocs qui se recouvrent de proche en proche ; dans un groupe, chaque bloc
    prend la premiere colonne libre, et tout le groupe se partage la largeur
    en autant de colonnes qu'il en a fallu.
    """
    blocs.sort(key=lambda b: (b.debut, -(b.fin - b.debut)))
    groupe: list[Bloc] = []
    fin_groupe = -1
    fins_colonnes: list[int] = []

    def fermer():
        n = max(len(fins_colonnes), 1)
        for b in groupe:
            b.colonnes = n

    for b in blocs:
        # Un bloc trop court pour etre lu est etire a l'affichage : il faut
        # tenir compte de cette hauteur visible pour eviter les recouvrements.
        fin_visible = max(b.fin, b.debut + DUREE_MIN_VISIBLE)
        if groupe and b.debut >= fin_groupe:
            fermer()
            groupe, fins_colonnes = [], []
        for i, fin_col in enumerate(fins_colonnes):
            if fin_col <= b.debut:
                b.colonne = i
                fins_colonnes[i] = fin_visible
                break
        else:
            b.colonne = len(fins_colonnes)
            fins_colonnes.append(fin_visible)
        groupe.append(b)
        fin_groupe = max(fin_groupe, fin_visible)
    if groupe:
        fermer()


def construire(taches, creneaux) -> Journee:
    """Journee prete a dessiner a partir des taches et creneaux d'un jour."""
    blocs = [bloc_tache(t) for t in taches if t.deadline is not None]
    blocs += [bloc_activite(s) for s in creneaux]
    _ranger(blocs)

    j = Journee(blocs=blocs)
    if blocs:
        j.heure_debut = min(HEURE_DEBUT, min(b.debut for b in blocs) // 60)
        j.heure_fin = max(HEURE_FIN, -(-max(b.fin for b in blocs) // 60))
    j.heure_fin = min(j.heure_fin, 24)

    for b in blocs:
        b.haut = j.position(b.debut)
        b.hauteur = max(b.fin - b.debut, DUREE_MIN_VISIBLE) * j.px_heure / 60
        b.largeur = 100 / b.colonnes
        b.gauche = b.colonne * b.largeur
    return j
