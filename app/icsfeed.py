"""Flux ICS (RFC 5545) des echeances, a brancher sur n'importe quel agenda.

Pourquoi ecrire le format a la main plutot qu'installer une bibliotheque :
le sous-ensemble necessaire tient en cinquante lignes, et cela evite une
dependance de plus a mettre a jour sur un service qui doit tourner seul
pendant des mois.

Trois regles du format qui expliquent le code ci-dessous :

  - les lignes se terminent par CRLF, pas par un simple saut de ligne ;
  - au-dela de 75 octets une ligne doit etre pliee, la suite commencant par
    une espace ;
  - les virgules, points-virgules et antislashs doivent etre echappes dans
    les champs texte, sinon ils sont lus comme des separateurs.

Un agenda ne sachant pas s'authentifier, l'URL contient un jeton secret.
Le flux est donc en lecture seule et ne montre que les echeances.
"""

from datetime import datetime, timedelta

from . import i18n


def _txt(sans: str, avec: str) -> str:
    """Libelle du flux, accentue sauf quand i18n.ACCENTS est coupe (tests)."""
    return avec if i18n.ACCENTS else sans

PRODID = "-//Taskflow//FR"


def _escape(text: str) -> str:
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        # \r\n (textarea) puis \r seul : un retour chariot couperait la ligne
        # du fichier agenda, et certains lecteurs y verraient une autre propriete.
        .replace("\r\n", "\\n")
        .replace("\r", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """Plie une ligne a 75 octets, les suivantes commencant par une espace."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line

    chunks = []
    current = b""
    for char in line:
        encoded = char.encode("utf-8")
        # 74 pour laisser la place a l'espace de continuation
        limit = 75 if not chunks else 74
        if len(current) + len(encoded) > limit:
            chunks.append(current)
            current = b""
        current += encoded
    chunks.append(current)

    first = chunks[0].decode("utf-8")
    rest = ["".join(" " + c.decode("utf-8")) for c in chunks[1:]]
    return "\r\n".join([first] + rest)


def _stamp(value: datetime) -> str:
    """Horodatage en heure locale, sans suffixe Z (pas de conversion UTC).

    Les evenements sont produits en heure flottante : ils s'affichent a
    l'heure indiquee quel que soit le fuseau du lecteur. C'est le comportement
    voulu pour une echeance de travail, qui ne se decale pas parce qu'on
    consulte son agenda depuis un autre pays.
    """
    return value.strftime("%Y%m%dT%H%M%S")


# Codes de jour de la RFC 5545, dans l'ordre lundi -> dimanche, le meme que
# celui de datetime.weekday() et des masques de l'application.
ICS_WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


def _activity_event(activity, base_url: str, now: str) -> list[str]:
    """Activite hors travail : un seul evenement, avec sa regle de repetition.

    On emet une RRULE plutot qu'une occurrence par semaine. C'est le format
    prevu par la RFC pour exactement ce cas, le flux reste leger quelle que
    soit la duree de la serie, et surtout modifier l'heure du volley corrige
    l'agenda du lecteur d'un seul coup au lieu de laisser trainer les
    anciennes seances. Les seances annulees sortent en EXDATE.
    """
    lignes = [
        "BEGIN:VEVENT",
        f"UID:taskflow-activity-{activity.id}@taskflow",
        f"DTSTAMP:{now}",
        f"DTSTART:{_stamp(activity.start_at)}",
        f"DTEND:{_stamp(activity.end_at)}",
        f"SUMMARY:{_escape(activity.title)}",
    ]

    if activity.is_recurring:
        jours = ",".join(ICS_WEEKDAYS[i] for i in activity.weekdays)
        regle = f"RRULE:FREQ=WEEKLY;BYDAY={jours}"
        if activity.repeat_until is not None:
            # UNTIL doit couvrir la fin de la derniere journee, sinon une
            # seance tombant le jour meme de la fin serait exclue.
            fin = datetime.combine(activity.repeat_until, activity.end_at.time())
            regle += f";UNTIL={_stamp(fin)}"
        lignes.append(regle)

        sautes = sorted(activity.skipped_days)
        if sautes:
            heure = activity.start_at.time()
            lignes.append(
                "EXDATE:"
                + ",".join(_stamp(datetime.combine(j, heure)) for j in sautes)
            )

    description = []
    if activity.kind:
        description.append(f"Type : {activity.kind}")
    description.append(f"{_txt('Duree', 'Durée')} : {activity.minutes} min")
    if activity.notes:
        description.append("")
        description.append(activity.notes)
    description.append("")
    description.append(f"{base_url}/activities")

    lignes += [
        f"DESCRIPTION:{_escape(chr(10).join(description))}",
        f"URL:{base_url}/activities",
        # Une activite bloque le temps : elle doit apparaitre occupee dans
        # les agendas partages, comme un rendez-vous et non comme un pense-bete.
        "TRANSP:OPAQUE",
        "CATEGORIES:Hors travail",
        "STATUS:CONFIRMED",
        "END:VEVENT",
    ]
    return lignes


def build_calendar(
    tasks, base_url: str, calendar_name: str = "Taskflow", activities=None
) -> str:
    now = _stamp(datetime.now())
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(calendar_name)}",
        # intervalle de rafraichissement suggere : 1 heure
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
        "X-PUBLISHED-TTL:PT1H",
    ]

    for task in tasks:
        if task.deadline is None:
            continue

        description = []
        if task.category:
            description.append(f"{_txt('Categorie', 'Catégorie')} : {task.category.name}")
        if task.variant_label:
            description.append(f"Type : {task.variant_label}")
        if task.estimated_minutes:
            hours, rest = divmod(task.estimated_minutes, 60)
            duree = f"{hours}h{rest:02d}" if hours else f"{rest}min"
            description.append(f"{_txt('Duree estimee', 'Durée estimée')} : {duree}")
        if task.subtasks:
            description.append(
                f"{_txt('Etapes', 'Étapes')} : {task.subtasks_done}/{len(task.subtasks)}"
            )
        if task.notes:
            description.append("")
            description.append(task.notes)
        description.append("")
        description.append(f"{base_url}/tasks/{task.id}/edit")

        # DTSTART = echeance moins la duree estimee : le creneau apparait
        # comme un vrai bloc de travail et non comme un point a 17h06
        minutes = task.estimated_minutes or 30
        start = task.deadline - timedelta(minutes=minutes)

        lines += [
            "BEGIN:VEVENT",
            f"UID:taskflow-{task.id}@taskflow",
            f"DTSTAMP:{now}",
            f"DTSTART:{_stamp(start)}",
            f"DTEND:{_stamp(task.deadline)}",
            f"SUMMARY:{_escape(task.title)}",
            f"DESCRIPTION:{_escape(chr(10).join(description))}",
            f"URL:{base_url}/tasks/{task.id}/edit",
            f"STATUS:{'COMPLETED' if task.status == 'done' else 'CONFIRMED'}",
            "END:VEVENT",
        ]

    for activity in activities or []:
        if activity.start_at is not None:
            lines += _activity_event(activity, base_url, now)

    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
