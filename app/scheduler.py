"""Rappels automatiques par mail.

Un job tourne toutes les `reminder_check_minutes` minutes. Pour chaque tache
non terminee, il verifie trois conditions :

  1. la fenetre est ouverte  : on est a moins de `reminder_days_before` jours
     de l'echeance ;
  2. l'heure est passee      : il est au moins `reminder_hour:reminder_minute`
     dans la journee en cours ;
  3. la relance est due      : le dernier rappel date d'au moins
     `reminder_every_days` jours de calendrier.

`reminder_sent_at` ne signifie donc plus "un rappel est parti" mais "date du
dernier rappel". La comparaison se fait sur les DATES et non sur un ecart en
heures : sinon un envoi a 08h05 lundi empecherait l'envoi de 08h00 mardi,
puisqu'il ne se serait ecoule que 23 h 55.
"""

import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from .config import settings
from .db import SessionLocal
from .mailer import send_email
from .models import STATUS_DONE, Task, User
from .i18n import en_langue, t
from .phrases import reminder_phrase
from .utils import fmt_date, fmt_minutes

log = logging.getLogger("taskflow.scheduler")

# Au-dela, on arrete de relancer : une tache oubliee depuis un mois ne doit
# pas continuer a produire un mail tous les matins jusqu'a la fin des temps.
MAX_DAYS_AFTER_DEADLINE = 14


def _build_message(task: Task) -> tuple[str, str]:
    """Mail de rappel, dans la langue du proprietaire de la tache."""
    with en_langue(getattr(task.user, "lang", None)):
        return _build_message_texte(task)


def _build_message_texte(task: Task) -> tuple[str, str]:
    label = task.category.name if task.category else t("sans categorie")
    late = task.deadline < datetime.now()
    subject = (t("En retard : {0}", task.title) if late
               else t("Echeance proche : {0}", task.title))

    body = (t('La tache "{0}" est en retard.', task.title) if late
            else t('La tache "{0}" arrive a echeance.', task.title)) + "\n\n"
    body += "  " + t("Echeance  : {0}", fmt_date(task.deadline)) + "\n"
    body += "  " + t("Categorie : {0}", label) + "\n"
    if task.variant:
        body += "  " + t("Type      : {0}", task.variant) + "\n"
    if (task.quantity or 1) > 1:
        body += "  " + t("Quantite  : {0}", task.quantity) + "\n"
    body += "  " + t("Duree estimee : {0}", fmt_minutes(task.estimated_minutes)) + "\n"

    for attribute in task.attributes:
        if attribute.value and attribute.field:
            body += f"  {attribute.field.label} : {attribute.value}\n"

    if task.notes:
        body += "\n" + t("Notes :") + f"\n{task.notes}\n"
    body += "\n" + t("Ouvrir la tache : {0}", f"{settings.base_url}/tasks/{task.id}/edit") + "\n"

    # Separateur de signature standard (RFC 3676). Chaine vide si le ton est
    # neutre : le mail redevient alors identique a ce qu'il etait avant.
    phrase = reminder_phrase(task)
    if phrase:
        body += f"\n-- \n{phrase}\n"

    return subject, body


def is_due(task: Task, user: User, now: datetime, ignore_time: bool = False) -> bool:
    """Ce rappel doit-il partir maintenant ?

    ignore_time = True saute la verification de l'heure : c'est le mode du
    bouton « Lancer les rappels maintenant », qui doit permettre de tester
    sans attendre l'heure reglee.
    """
    if task.deadline is None:
        return False

    # Chaque tache peut redefinir ses propres reglages ; sinon elle suit ceux
    # du compte. C'est la tache qui a le dernier mot.
    days_before = task.eff_days_before(user)
    every_days = task.eff_every_days(user)
    send_time = task.eff_time(user)

    # 1. fenetre de rappel ouverte ?
    window_opens = task.deadline - timedelta(days=days_before)
    if now < window_opens:
        return False

    # on arrete de harceler passe un certain retard
    if now.date() - task.deadline.date() > timedelta(days=MAX_DAYS_AFTER_DEADLINE):
        return False

    # 2. heure d'envoi atteinte aujourd'hui ?
    if not ignore_time and now.time() < send_time:
        return False

    # 3. assez de jours depuis la derniere relance ?
    if task.reminder_sent_at is not None:
        if (now.date() - task.reminder_sent_at.date()).days < every_days:
            return False

    return True


def run_reminders(force: bool = False, user_id: int | None = None) -> int:
    """Envoie les rappels dus. Renvoie le nombre de mails partis.

    force = True : declenchement manuel depuis les reglages, l'heure d'envoi
    est ignoree (la fenetre et la frequence restent respectees).

    user_id : limite l'envoi aux taches de ce seul compte. Le job automatique
    passe sur tous les comptes ; le bouton des reglages ne doit toucher que
    celui qui a clique. Sans cette borne, sur une instance partagee, une
    personne enverrait les rappels de tous les autres.

    Chaque mail part sur l'adresse de connexion du proprietaire de la tache
    (`task.user.email`) : c'est cette adresse, et aucune autre, qui recoit.
    """
    sent = 0
    now = datetime.now()

    with SessionLocal() as db:
        stmt = (
            select(Task)
            .options(
                joinedload(Task.user),
                joinedload(Task.category),
                joinedload(Task.attributes),
            )
            .where(
                Task.status != STATUS_DONE,
                Task.deadline.is_not(None),
            )
        )
        if user_id is not None:
            stmt = stmt.where(Task.user_id == user_id)

        tasks = (
            db.execute(stmt)
            .unique()
            .scalars()
            .all()
        )

        for task in tasks:
            # Chaque tache est traitee isolement : une donnee inattendue sur
            # UNE tache ne doit ni bloquer les rappels des autres comptes ni
            # faire renvoyer ceux deja partis. Chaque envoi reussi est
            # enregistre aussitot.
            try:
                if not task.user.email_reminders or task.user.suspended_at is not None:
                    continue
                # 3.8.5 : conge, ferie, fermeture -> pas de rappel ce jour-la.
                # La tache n'est pas marquee : le rappel repart au retour.
                if task.user.pause_mails_off and task.user.jour_off(now.date()) is not None:
                    continue
                # Adresse jamais confirmee : on n'y ecrit pas.
                if settings.require_email_verification and task.user.email_verified_at is None:
                    continue
                if not is_due(task, task.user, now, ignore_time=force):
                    continue

                subject, body = _build_message(task)
                success, detail = send_email(task.user.email, subject, body)
                if success:
                    task.reminder_sent_at = now
                    db.commit()
                    sent += 1
                else:
                    # on ne marque pas la tache : le rappel sera retente au
                    # prochain passage, une fois le probleme corrige
                    log.warning("Rappel non envoye pour la tache %s : %s", task.id, detail)
            except Exception:
                db.rollback()
                log.exception("Rappel ignore pour la tache %s", task.id)

        db.commit()

    if sent:
        log.info("%s rappel(s) envoye(s)", sent)
    return sent


scheduler = BackgroundScheduler(daemon=True)


def start_scheduler() -> None:
    scheduler.add_job(
        run_reminders,
        "interval",
        minutes=settings.reminder_check_minutes,
        id="reminders",
        replace_existing=True,
        next_run_time=datetime.now() + timedelta(seconds=20),
    )
    # Deuxieme job, volontairement separe. Il partage l'intervalle de passage
    # (donc la meme precision de 15 min) mais rien d'autre : le recap a sa
    # propre condition de declenchement et son propre suivi sur le compte.
    # Import tardif : digest importe scheduler indirectement via db/mailer,
    # le faire en tete de fichier creerait un cycle.
    from .digest import run_digests

    scheduler.add_job(
        run_digests,
        "interval",
        minutes=settings.reminder_check_minutes,
        id="digests",
        replace_existing=True,
        next_run_time=datetime.now() + timedelta(seconds=30),
    )
    # Troisieme job : les comptes dormants. Une fois par jour suffit
    # largement -- il s'agit de delais en mois, pas en minutes -- et un
    # passage toutes les 15 minutes ferait relire la table des comptes pour
    # rien 96 fois par jour.
    from .inactivity import run_inactivity

    scheduler.add_job(
        run_inactivity,
        "cron",
        hour=4,
        minute=20,
        id="inactivity",
        replace_existing=True,
    )
    # Quatrieme job : les comptes jamais confirmes. Quotidien lui aussi, le
    # delai se compte en jours.
    from .inactivity import run_unverified_purge

    scheduler.add_job(
        run_unverified_purge,
        "cron",
        hour=4,
        minute=35,
        id="unverified",
        replace_existing=True,
    )
    # Cinquieme job : les demandes d'acces perimees (voir candidatures.py).
    from .candidatures import run_purge

    scheduler.add_job(
        run_purge,
        "cron",
        hour=4,
        minute=50,
        id="candidatures",
        replace_existing=True,
    )
    # Sixieme job (2.7) : suivi de la phase de test -- rappel des demandes en
    # attente, demandes de retour a J+21, alerte disque.
    from .suivi import run_quotidien

    scheduler.add_job(
        run_quotidien,
        "cron",
        hour=8,
        minute=10,
        id="suivi",
        replace_existing=True,
    )
    # Septieme job (2.8) : bilan du mois precedent, le 1er a 8h20.
    from .suivi import run_bilan_mensuel

    scheduler.add_job(
        run_bilan_mensuel,
        "cron",
        day=1,
        hour=8,
        minute=20,
        id="bilan",
        replace_existing=True,
    )
    scheduler.start()
    log.info(
        "Planificateur demarre (verification toutes les %s min)",
        settings.reminder_check_minutes,
    )


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
