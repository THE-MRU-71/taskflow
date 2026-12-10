"""Recap du matin : un seul mail, une fois par jour.

Distinct des rappels par tache, qui continuent exactement comme avant. Le
rappel repond a « cette echeance approche » ; le recap repond a « voila ta
journee ». Ce ne sont pas les memes informations, et surtout ce n'est pas
la meme frequence : un rappel suit la fenetre et la relance reglees sur
chaque tache, le recap part tous les matins.

Trois decisions qui expliquent le code :

  - **Le suivi vit sur le compte** (`digest_sent_at`), pas sur les taches.
    Partager `reminder_sent_at` ferait que l'envoi de 9 h remettrait le
    compteur a zero et empecherait le rappel de 7 h 30 du lendemain.
  - **Rien a signaler = pas de mail.** Un recap vide recu tous les matins
    devient un mail qu'on n'ouvre plus, et le jour ou il contient quelque
    chose d'important, on ne le voit pas. La date d'envoi est quand meme
    enregistree : sinon le passage suivant, a 9 h 15, verrait une tache
    creee entre-temps et enverrait un « recap du matin » a midi.
  - **La charge annoncee est celle du jour, activites deduites.** C'est le
    chiffre qui sert a decider si on accepte un travail de plus, donc il
    doit dire la verite : 6 h de capacite moins 1 h 30 de volley font
    4 h 30, pas 6 h.
"""

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from .activities import capacity_on, slots_between
from .config import settings
from .i18n import en_langue, libelle, t
from .db import SessionLocal
from .mailer import send_email
from .models import STATUS_DONE, Activity, Task, User
from .phrases import digest_phrase
from .utils import fmt_date, fmt_day, fmt_minutes

log = logging.getLogger("taskflow.digest")

def is_due(user: User, now: datetime, ignore_time: bool = False) -> bool:
    """Le recap de ce compte doit-il partir maintenant ?"""
    if not user.digest_enabled:
        return False
    # 3.8.5 : pas de recap un jour de conge, ferie ou de fermeture.
    if user.pause_mails_off and user.jour_off(now.date()) is not None:
        return False
    if not ignore_time and now.time() < user.digest_time:
        return False
    # un seul par jour de calendrier, comme pour les relances
    if user.digest_sent_at is not None and user.digest_sent_at.date() >= now.date():
        return False
    return True


def collect(db, user: User, now: datetime) -> dict:
    """Tout ce qui concerne la journee, sans mise en forme."""
    aujourdhui = now.date()
    fin_journee = datetime.combine(aujourdhui, datetime.max.time())

    ouvertes = (
        db.execute(
            select(Task)
            .options(joinedload(Task.category))
            .where(
                Task.user_id == user.id,
                Task.status != STATUS_DONE,
                Task.deadline.is_not(None),
                Task.deadline <= fin_journee,
            )
            .order_by(Task.deadline)
        )
        .unique()
        .scalars()
        .all()
    )
    debut_journee = datetime.combine(aujourdhui, datetime.min.time())
    en_retard = [t for t in ouvertes if t.deadline < debut_journee]
    du_jour = [t for t in ouvertes if t.deadline >= debut_journee]

    activites = (
        db.execute(
            select(Activity)
            .options(selectinload(Activity.skips))
            .where(Activity.user_id == user.id)
        )
        .unique()
        .scalars()
        .all()
    )
    creneaux = slots_between(activites, aujourdhui, aujourdhui).get(aujourdhui, [])

    occupe = {aujourdhui: sum(s.minutes for s in creneaux)}
    return {
        "date": aujourdhui,
        "overdue": en_retard,
        "today": du_jour,
        "activities": creneaux,
        "minutes": sum(t.estimated_minutes or 0 for t in du_jour),
        "busy": occupe[aujourdhui],
        "capacity": capacity_on(user, aujourdhui, occupe),
        "works_today": user.works_on(aujourdhui),
        "off_today": user.jour_off(aujourdhui),
        "a_venir": jours_off_a_venir(user, aujourdhui) if user.notify_days_off else [],
    }


def jours_off_a_venir(user: User, depuis, jours: int = 7) -> list:
    """Periodes off des `jours` prochains jours, regroupees : [(debut, fin,
    periode)]. Une semaine de conges donne une seule ligne, pas sept."""
    blocs = []
    for k in range(1, jours + 1):
        jour = depuis + timedelta(days=k)
        periode = user.jour_off(jour)
        if periode is None:
            continue
        if blocs and blocs[-1][2] is periode and blocs[-1][1] == jour - timedelta(days=1):
            blocs[-1] = (blocs[-1][0], jour, periode)
        else:
            blocs.append((jour, jour, periode))
    return blocs


def has_content(data: dict) -> bool:
    return bool(data["overdue"] or data["today"] or data["activities"] or data.get("a_venir"))


def build_message(user: User, data: dict, now: datetime) -> tuple[str, str]:
    """Recap du matin, dans la langue du compte."""
    with en_langue(getattr(user, "lang", None)):
        return _build_message_texte(user, data, now)


def _build_message_texte(user: User, data: dict, now: datetime) -> tuple[str, str]:
    jour = data["date"]
    sujet_parts = []
    if data["overdue"]:
        sujet_parts.append(t("{0} en retard", len(data["overdue"])))
    if data["today"]:
        sujet_parts.append(t("{0} aujourd'hui", len(data["today"])))
    subject = t("Ta journee du {0}", f"{jour:%d/%m}")
    if sujet_parts:
        subject += " : " + ", ".join(sujet_parts)

    # Majuscule sur la premiere lettre seulement : str.capitalize() passait
    # le reste en minuscules (« Wednesday 4 november » en anglais).
    titre = fmt_day(jour)
    lignes = [f"{titre[:1].upper()}{titre[1:]}.", ""]

    if data["overdue"]:
        lignes.append(t("EN RETARD ({0})", len(data["overdue"])))
        for task in data["overdue"]:
            lignes.append(
                "  - " + t("{0} - echeance {1} - {2}", task.title, fmt_date(task.deadline),
                           fmt_minutes(task.estimated_minutes))
            )
        lignes.append("")

    if data["today"]:
        lignes.append(t("AUJOURD'HUI ({0})", len(data["today"])))
        for task in data["today"]:
            detail = f"  - {task.deadline:%H:%M} {task.title}"
            if task.variant_label:
                detail += f" [{task.variant_label}]"
            detail += f" - {fmt_minutes(task.estimated_minutes)}"
            lignes.append(detail)
        lignes.append("")

    if data["activities"]:
        lignes.append(t("HORS TRAVAIL"))
        for slot in data["activities"]:
            ligne = f"  - {slot.time_label} {slot.title}"
            if slot.kind:
                ligne += f" ({libelle(slot.kind)})"
            lignes.append(ligne)
        lignes.append("")

    # 3.8.5 : conges, feries et fermeture des 7 prochains jours.
    if data.get("a_venir"):
        lignes.append(t("JOURS OFF A VENIR"))
        for debut, fin, periode in data["a_venir"]:
            quand = fmt_day(debut) if debut == fin else t("du {0} au {1}", fmt_day(debut), fmt_day(fin))
            lignes.append(f"  - {quand} : {periode.titre}")
        lignes.append("")

    # Charge du jour. On annonce la capacite reellement disponible : sans
    # cette soustraction, le chiffre laisserait croire a une marge qui
    # n'existe pas.
    if data.get("off_today") is not None:
        lignes.append(t("CHARGE : jour off ({0}).", data["off_today"].titre))
    elif not data["works_today"]:
        lignes.append(t("CHARGE : jour non travaille."))
    else:
        if data["busy"]:
            charge = t("CHARGE : {0} de travail prevu sur {1} disponibles ({2} pris par tes activites).",
                       fmt_minutes(data["minutes"]), fmt_minutes(data["capacity"]), fmt_minutes(data["busy"]))
        else:
            charge = t("CHARGE : {0} de travail prevu sur {1} disponibles.",
                       fmt_minutes(data["minutes"]), fmt_minutes(data["capacity"]))
        lignes.append(charge)
        if data["capacity"] and data["minutes"] > data["capacity"]:
            depasse = data["minutes"] - data["capacity"]
            lignes.append(
                "  " + t("La journee depasse de {0}. Le planning propose des decalages : {1}",
                         fmt_minutes(depasse), f"{settings.base_url}/replan")
            )

    lignes.append("")
    lignes.append(t("Tableau de bord : {0}", f"{settings.base_url}/"))

    phrase = digest_phrase(user.id, now, late=bool(data["overdue"]))
    if phrase:
        lignes += ["", "-- ", phrase]

    return subject, "\n".join(lignes) + "\n"


def run_digests(force: bool = False, user_id: int | None = None) -> int:
    """Envoie les recaps dus. Renvoie le nombre de mails partis.

    force = True : bouton « Envoyer le recap maintenant » des reglages,
    l'heure est ignoree. La regle « un seul par jour » reste appliquee,
    sinon le bouton permettrait de s'auto-spammer.

    user_id : limite l'envoi a ce seul compte. Le job automatique passe sur
    tous les comptes, mais le bouton des reglages ne doit toucher que la
    personne qui a clique -- sinon, sur une instance partagee, un utilisateur
    declencherait les mails de tous les autres.
    """
    envoyes = 0
    now = datetime.now()

    with SessionLocal() as db:
        stmt = select(User)
        if user_id is not None:
            stmt = stmt.where(User.id == user_id)
        users = db.execute(stmt).scalars().all()
        for user in users:
            ident = user.id
            # Un compte a la fois : une erreur sur l'un ne bloque pas les autres.
            try:
                # Jamais de recap vers une adresse non confirmee, ni vers un
                # compte suspendu.
                if settings.require_email_verification and user.email_verified_at is None:
                    continue
                if user.suspended_at is not None:
                    continue
                if not is_due(user, now, ignore_time=force):
                    continue

                data = collect(db, user, now)
                if not has_content(data):
                    # Journee vide : pas de mail, mais le passage est enregistre
                    # pour ne pas ressortir un « recap du matin » a 14 h.
                    user.digest_sent_at = now
                    continue

                subject, body = build_message(user, data, now)
                succes, detail = send_email(user.email, subject, body)
                if succes:
                    user.digest_sent_at = now
                    db.commit()
                    envoyes += 1
                else:
                    log.warning("Recap non envoye a %s : %s", user.email, detail)
            except Exception:
                db.rollback()
                log.exception("Recap ignore pour le compte %s", ident)

        db.commit()

    if envoyes:
        log.info("%s recap(s) du matin envoye(s)", envoyes)
    return envoyes
