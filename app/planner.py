"""Replanification assistee : ou ca coince, et quand peux-tu livrer.

Deux questions, un seul calcul de fond -- la capacite libre jour par jour.

  1. « Ma semaine tient-elle debout ? » Les journees au-dessus de la capacite
     sont reperees, et pour chacune l'application propose des decalages
     concrets plutot qu'un simple constat en rouge.
  2. « Je peux m'engager pour quand ? » Question a laquelle il faut repondre
     sans se tromper. On cherche la premiere date ou la capacite libre cumulee
     absorbe le travail demande.

Trois principes de conception, tous issus du meme constat : une proposition
qu'on ne comprend pas est une proposition qu'on n'applique pas.

  - **Rien n'est deplace tout seul.** L'application propose, tu valides. Un
    agenda qui se reorganise pendant la nuit fait perdre la confiance qu'on a
    dans ses propres dates.
  - **On decale vers l'avant en priorite** : avancer une tache tient la
    promesse faite, la repousser la met en danger. Le report n'est propose
    que si rien n'est libre avant.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

# Horizon par defaut. Au-dela, les estimations sont trop incertaines pour que
# la proposition ait un sens : on planifie a la quinzaine, pas au trimestre.
DEFAULT_HORIZON = 21

# On ne remonte pas une tache avant aujourd'hui, evidemment, mais on ne la
# remonte pas non plus de plus de ce nombre de jours : recevoir « fais-le
# 12 jours plus tot » n'aide personne.
MAX_PULL_FORWARD = 7


@dataclass
class Day:
    """Une journee du plan : ce qui y est pose, ce qui reste.

    `capacity` est la capacite **reellement disponible** : les activites hors
    hors travail en ont deja ete deduites. `busy` et `activities` ne servent qu'a
    l'expliquer a l'ecran -- une journee qui passe au rouge sans dire
    pourquoi n'est pas exploitable.
    """

    date: date
    capacity: int
    tasks: list = field(default_factory=list)
    busy: int = 0
    activities: list = field(default_factory=list)
    # 3.8.5 : conge, ferie ou fermeture qui couvre ce jour (DayOff), sinon None.
    off: object = None

    @property
    def minutes(self) -> int:
        return sum(t.estimated_minutes or 0 for t in self.tasks)

    @property
    def free(self) -> int:
        return max(self.capacity - self.minutes, 0)

    @property
    def over_by(self) -> int:
        return max(self.minutes - self.capacity, 0)

    @property
    def is_over(self) -> bool:
        return self.minutes > self.capacity

    @property
    def is_off(self) -> bool:
        return self.capacity == 0

    @property
    def ratio(self) -> float:
        if self.capacity == 0:
            return 1.0 if self.minutes else 0.0
        return min(self.minutes / self.capacity, 1.0)


@dataclass
class Move:
    """Une proposition de decalage, avec de quoi l'expliquer."""

    task: object
    from_date: date
    to_date: date
    reason: str

    @property
    def direction(self) -> str:
        return "avance" if self.to_date < self.from_date else "repousse"

    @property
    def days(self) -> int:
        return abs((self.to_date - self.from_date).days)


def build_days(
    tasks, user, start: date, horizon: int, busy: dict | None = None, slots: dict | None = None
) -> list[Day]:
    """Repartit les taches ouvertes sur les journees de l'horizon.

    Les jours non travailles ont une capacite de zero : ils apparaissent dans
    le plan (sinon la semaine devient illisible) mais ne recoivent rien.

    `busy` (date -> minutes) retire le temps pris par les activites hors
    travail. Le choix est de reduire la capacite plutot que d'ajouter de la
    charge : le volley du mardi soir n'est pas du travail a caser, c'est du
    temps qui n'est pas disponible. L'ajouter a la charge afficherait une
    journee saturee et declencherait des propositions de decalage pour une
    raison qui n'a rien a voir avec le travail.
    """
    capacity = max(user.daily_capacity_minutes or 0, 0)
    busy = busy or {}
    slots = slots or {}
    days = []
    for offset in range(horizon):
        jour = start + timedelta(days=offset)
        pris = busy.get(jour, 0) if user.works_on(jour) else 0
        days.append(
            Day(
                date=jour,
                capacity=max(capacity - pris, 0) if user.works_on(jour) else 0,
                busy=pris,
                activities=slots.get(jour, []),
                off=user.jour_off(jour) if hasattr(user, "jour_off") else None,
            )
        )
    index = {day.date: day for day in days}

    for task in tasks:
        if task.deadline is None:
            continue
        jour = task.deadline.date()
        # Tout ce qui est en retard s'empile sur le premier jour du plan :
        # c'est la realite, ce travail est a faire maintenant.
        if jour < start:
            jour = start
        if jour in index:
            index[jour].tasks.append(task)
    return days


def suggest_moves(days: list[Day], today: date) -> list[Move]:
    """Propose de quoi ramener chaque journee saturee sous sa capacite.

    L'algorithme est volontairement simple et previsible : pour chaque journee
    en depassement, on prend ses taches de la moins prioritaire a la plus
    prioritaire, et on cherche a chacune un jour d'accueil -- au plus pres,
    en regardant d'abord vers l'arriere. On s'arrete des que la journee repasse
    sous la capacite.

    Un algorithme plus malin (optimisation globale) donnerait parfois un
    meilleur resultat, mais personne ne pourrait expliquer pourquoi telle
    tache a bouge. Ici, chaque decalage se justifie en une phrase.
    """
    # Copie de travail : on simule les deplacements pour que deux propositions
    # ne remplissent pas deux fois le meme creneau.
    libre = {day.date: day.free for day in days}
    charge = {day.date: day.minutes for day in days}
    capacite = {day.date: day.capacity for day in days}

    moves: list[Move] = []

    for day in days:
        if not day.is_over:
            continue

        # moins prioritaire d'abord (priority 3 = basse), puis la plus longue :
        # deplacer un gros bloc libere plus de place en un seul mouvement
        candidats = sorted(
            day.tasks,
            key=lambda t: (-(t.priority or 2), -(t.estimated_minutes or 0)),
        )

        for task in candidats:
            if charge[day.date] <= capacite[day.date]:
                break
            besoin = task.estimated_minutes or 0
            if not besoin:
                continue

            accueil = _find_slot(libre, capacite, day.date, besoin, today)
            if accueil is None:
                continue

            # Depassement restant AVANT ce decalage : deux propositions
            # successives sur la meme journee doivent annoncer des chiffres
            # decroissants, sinon la seconde parait injustifiee.
            excedent = charge[day.date] - capacite[day.date]
            moves.append(
                Move(
                    task=task,
                    from_date=day.date,
                    to_date=accueil,
                    reason=_explain(day.date, accueil, excedent),
                )
            )
            libre[accueil] -= besoin
            charge[day.date] -= besoin
            charge[accueil] = charge.get(accueil, 0) + besoin

    return moves


def _find_slot(
    libre: dict,
    capacite: dict,
    origine: date,
    besoin: int,
    today: date,
) -> date | None:
    """Jour d'accueil le plus proche : d'abord avant, puis apres."""
    jours = sorted(libre)

    # 1. vers l'arriere, sans remonter avant aujourd'hui ni trop loin
    avant = [
        d
        for d in jours
        if today <= d < origine
        and (origine - d).days <= MAX_PULL_FORWARD
        and capacite[d] > 0
        and libre[d] >= besoin
    ]
    if avant:
        return avant[-1]        # le plus proche de la journee saturee

    # 2. vers l'avant, au plus pres
    apres = [
        d for d in jours if d > origine and capacite[d] > 0 and libre[d] >= besoin
    ]
    return apres[0] if apres else None


def _explain(origine: date, accueil: date, excedent: int) -> str:
    """Raison du decalage, affichee sur la page Planning (langue courante)."""
    from .i18n import t

    ecart = abs((accueil - origine).days)
    heures = excedent // 60
    reste = excedent % 60
    trop = f"{heures}h{reste:02d}" if heures else f"{reste} min"
    jour = f"{origine:%d/%m}"
    if accueil < origine:
        if ecart > 1:
            return t("avancer de {0} jours : la journee du {1} depasse encore de {2}", ecart, jour, trop)
        return t("avancer de 1 jour : la journee du {0} depasse encore de {1}", jour, trop)
    if ecart > 1:
        return t("repousser de {0} jours : la journee du {1} depasse encore de {2}", ecart, jour, trop)
    return t("repousser de 1 jour : la journee du {0} depasse encore de {1}", jour, trop)


def earliest_completion(
    days: list[Day], minutes: int, from_date: date | None = None
) -> dict:
    """Premiere date ou un travail de `minutes` peut etre termine.

    C'est la reponse a « tu peux me livrer quand ? ». On additionne la capacite
    libre jour apres jour jusqu'a couvrir le besoin ; la date renvoyee est
    celle ou la derniere minute est absorbee.

    Renvoie aussi le detail par journee : annoncer une date sans pouvoir dire
    d'ou elle sort n'inspire pas confiance, surtout quand le client trouve
    qu'elle est loin.
    """
    if minutes <= 0:
        return {"date": None, "minutes": 0, "spread": [], "enough": True}

    reste = minutes
    detail = []
    for day in days:
        if day.free <= 0:
            continue
        pris = min(day.free, reste)
        detail.append({"date": day.date, "minutes": pris, "free_after": day.free - pris})
        reste -= pris
        if reste <= 0:
            return {
                "date": day.date,
                "minutes": minutes,
                "spread": detail,
                "enough": True,
            }

    # L'horizon ne suffit pas : on le dit, plutot que de renvoyer une date
    # fausse ou de laisser croire que c'est impossible.
    return {"date": None, "minutes": minutes, "spread": detail, "enough": False}


def totals(days: list[Day]) -> dict:
    charge = sum(d.minutes for d in days)
    capacite = sum(d.capacity for d in days)
    return {
        "minutes": charge,
        "capacity": capacite,
        "free": max(capacite - charge, 0),
        "over_days": sum(1 for d in days if d.is_over),
        "ratio": (charge / capacite) if capacite else 0.0,
        "first_free": next((d.date for d in days if d.capacity and d.free), None),
    }
