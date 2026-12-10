"""Depliage des activites recurrentes sur une plage de dates.

Une activite hebdomadaire est stockee comme une **regle**, pas comme une
suite de lignes. Les occurrences sont calculees a la volee au moment de
l'affichage. Deux raisons, l'une pratique et l'autre de fond :

  - materialiser 52 lignes par an et par activite obligerait a un job de
    generation, qui finit toujours par manquer de lignes le jour ou on
    regarde plus loin que prevu ;
  - une regle reste modifiable : changer l'heure du volley corrige toutes
    les seances a venir d'un coup, alors qu'il faudrait sinon retrouver et
    reecrire chaque ligne deja generee.

Le cout est de quelques millisecondes par affichage, et la regle ne peut
pas deriver de ce qu'on a demande.

Les exceptions (une seance annulee) sont stockees a part, dans
`activity_skips` : ce sont elles qui portent l'irregularite, la regle reste
propre.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

# Garde-fou. Une plage plus large que ca ne vient pas d'un affichage legitime
# (le calendrier montre six semaines, le flux ICS neuf mois) mais d'un
# parametre malformé. Mieux vaut tronquer que produire dix mille occurrences.
MAX_SPAN_DAYS = 400


@dataclass
class Slot:
    """Une occurrence concrete : l'activite, posee un jour donne."""

    activity: object
    day: date
    start_at: datetime
    minutes: int

    @property
    def end_at(self) -> datetime:
        return self.start_at + timedelta(minutes=self.minutes)

    @property
    def title(self) -> str:
        return self.activity.title

    @property
    def kind(self) -> str:
        return self.activity.kind

    @property
    def time_label(self) -> str:
        return f"{self.start_at:%H:%M} - {self.end_at:%H:%M}"

    @property
    def label(self) -> str:
        return f"{self.start_at:%H:%M} {self.activity.title}"


def _clamp(start: date, end: date) -> tuple[date, date]:
    if end < start:
        return start, start
    if (end - start).days > MAX_SPAN_DAYS:
        return start, start + timedelta(days=MAX_SPAN_DAYS)
    return start, end


def occurrence_days(activity, start: date, end: date) -> list[date]:
    """Jours ou cette activite tombe, entre `start` et `end` inclus."""
    start, end = _clamp(start, end)
    if activity.start_at is None:
        return []

    premiere = activity.start_at.date()
    sautes = activity.skipped_days

    if not activity.is_recurring:
        if start <= premiere <= end and premiere not in sautes:
            return [premiere]
        return []

    # Une serie ne commence jamais avant sa premiere seance et ne depasse
    # jamais sa date de fin.
    debut = max(start, premiere)
    fin = end
    if activity.repeat_until is not None:
        fin = min(fin, activity.repeat_until)
    if fin < debut:
        return []

    jours = set(activity.weekdays)
    resultat = []
    courant = debut
    while courant <= fin:
        if courant.weekday() in jours and courant not in sautes:
            resultat.append(courant)
        courant += timedelta(days=1)
    return resultat


def slots_for(activity, start: date, end: date) -> list[Slot]:
    """Occurrences d'une seule activite, avec leur horaire."""
    heure = activity.start_at.time()
    return [
        Slot(
            activity=activity,
            day=jour,
            start_at=datetime.combine(jour, heure),
            minutes=activity.minutes,
        )
        for jour in occurrence_days(activity, start, end)
    ]


def slots_between(activities, start: date, end: date) -> dict:
    """{date: [Slot, ...]} pour un ensemble d'activites, triees par heure."""
    par_jour: dict[date, list[Slot]] = {}
    for activity in activities:
        for slot in slots_for(activity, start, end):
            par_jour.setdefault(slot.day, []).append(slot)
    for creneaux in par_jour.values():
        creneaux.sort(key=lambda s: s.start_at)
    return par_jour


def busy_minutes(activities, start: date, end: date) -> dict:
    """{date: minutes occupees} -- c'est ce qui est retire de la capacite.

    Les chevauchements ne sont pas dedupliques : deux activites qui se
    recouvrent comptent leurs deux durees. Le cas est rare (on ne peut pas
    etre a deux endroits a la fois) et le sur-compter penalise dans le bon
    sens, en laissant moins de marge plutot que plus.
    """
    total: dict[date, int] = {}
    for jour, creneaux in slots_between(activities, start, end).items():
        total[jour] = sum(s.minutes for s in creneaux)
    return total


def capacity_on(user, day: date, busy: dict | None = None) -> int:
    """Capacite reellement disponible ce jour-la, activites deduites.

    Un jour non travaille reste a zero : ce n'est pas une question de temps
    disponible mais de decision, et une activite un dimanche ne rouvre pas
    la journee.
    """
    if not user.works_on(day):
        return 0
    base = max(user.daily_capacity_minutes or 0, 0)
    return max(base - (busy or {}).get(day, 0), 0)
