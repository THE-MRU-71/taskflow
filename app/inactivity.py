"""Purge des comptes dormants.

Conserver indefiniment les donnees de quelqu'un qui ne revient jamais n'a
aucune justification : ni lui ni le service n'en font quoi que ce soit, et
elles restent exposees a une fuite pour rien.

Deux etapes, jamais une seule :

  1. apres `inactive_warn_days` sans connexion, un mail previent et annonce
     la date de suppression ;
  2. apres `inactive_delete_days`, le compte part -- mais seulement s'il a
     recu son avertissement et qu'un delai raisonnable s'est ecoule depuis.

Se reconnecter annule tout : `last_login_at` est mis a jour et
`inactivity_warned_at` remis a NULL par la route de connexion.

Le second garde-fou compte autant que le premier. Si le mail d'avertissement
n'est pas parti -- serveur SMTP en panne, adresse invalide -- la suppression
n'a pas lieu. Effacer sans avoir prevenu serait pire que garder trop
longtemps.
"""

import logging
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from . import deletions, importer, projets
from .config import settings
from .db import SessionLocal
from .mailer import send_email
from .models import Task, User

log = logging.getLogger("taskflow.inactivity")

# Delai minimal entre l'avertissement et la suppression. Meme si les deux
# seuils etaient mal regles (warn = 364, delete = 365), personne ne perd ses
# donnees le lendemain d'un mail qu'il n'a peut-etre pas encore lu.
DELAI_GRACE_JOURS = 14


def _reference(user: User) -> datetime | None:
    """Depuis quand ce compte est-il silencieux ?

    `last_login_at` est vide pour les comptes anterieurs a cette colonne et
    pour ceux qui ne se sont jamais reconnectes depuis leur inscription : on
    retombe alors sur la date de creation, jamais sur « inconnu » -- un
    compte sans date serait soit purge immediatement, soit jamais.
    """
    # Depuis la 2.8, le jour de la derniere visite compte aussi : quelqu'un
    # qui garde sa session ouverte et vient chaque jour n'est pas dormant,
    # meme s'il ne s'est pas reconnecte depuis des mois.
    dates = [d for d in (user.last_login_at, getattr(user, "last_active_at", None)) if d]
    return max(dates) if dates else user.created_at


MAIL_AVERTISSEMENT = """Bonjour {email},

Ton compte Taskflow n'a pas ete utilise depuis {jours} jours.

Sans connexion de ta part, il sera supprime le {date}, avec toutes ses
donnees : taches, categories, activites, creneaux de temps et pieces
jointes.

Pour le conserver, il suffit de te connecter une fois :
  {lien}

Pour partir avec tes donnees, tu peux les telecharger depuis
Reglages > Compte > Telecharger mes donnees.

Si tu n'as plus l'usage de ce compte, tu n'as rien a faire."""


def build_warning(user: User, jour_suppression: datetime) -> tuple[str, str]:
    """Avertissement avant suppression, dans la langue du compte."""
    from .i18n import en_langue, t, tm

    with en_langue(getattr(user, "lang", None)):
        corps = tm(MAIL_AVERTISSEMENT, email=user.email, jours=settings.inactive_warn_days,
                   date=jour_suppression.strftime("%d/%m/%Y"),
                   lien=f"{settings.base_url.rstrip('/')}/login")
        return t("Taskflow : ton compte va etre supprime"), corps


def run_inactivity(now: datetime | None = None) -> tuple[int, int]:
    """Avertit puis supprime. Renvoie (avertis, supprimes)."""
    if settings.inactive_warn_days <= 0 or settings.inactive_delete_days <= 0:
        return (0, 0)

    now = now or datetime.now()
    avertis = supprimes = 0

    with SessionLocal() as db:
        for user in db.execute(select(User)).scalars().all():
            ident = user.id
            # Un compte a la fois : une erreur sur l'un ne bloque pas les autres.
            try:
                # Un compte jamais confirme n'est pas concerne : son adresse n'a
                # jamais ete verifiee, on n'y envoie rien. Il est traite par
                # run_unverified_purge, avec un delai de quelques jours.
                if settings.require_email_verification and user.email_verified_at is None:
                    continue
                # Compte suspendu : il ne peut pas se connecter, l'avertir de
                # se connecter n'aurait pas de sens. Son sort est decide par
                # l'administrateur (reactivation ou suppression).
                if user.suspended_at is not None:
                    continue
                depuis = _reference(user)
                if depuis is None:
                    continue
                jours = (now - depuis).days

                # --- suppression ---------------------------------------------
                if jours >= settings.inactive_delete_days:
                    if user.inactivity_warned_at is None:
                        continue           # jamais prevenu : on ne touche a rien
                    if (now - user.inactivity_warned_at).days < DELAI_GRACE_JOURS:
                        continue           # prevenu trop recemment

                    adresse, uid = user.email, user.id
                    projets.avant_suppression_compte(db, user)
                    dossiers = [
                        Path(settings.upload_dir) / f"task_{t.id}"
                        for t in db.execute(
                            select(Task).where(Task.user_id == user.id)
                        ).scalars()
                    ]
                    db.delete(user)
                    db.commit()
                    for dossier in dossiers:
                        shutil.rmtree(dossier, ignore_errors=True)
                    importer.oublier(uid)
                    deletions.compte_supprime(adresse, motif="inactivite")
                    log.info("Compte supprime pour inactivite : %s", adresse)
                    supprimes += 1
                    continue

                # --- avertissement -------------------------------------------
                if jours >= settings.inactive_warn_days and user.inactivity_warned_at is None:
                    jour_suppression = depuis + timedelta(
                        days=max(
                            settings.inactive_delete_days,
                            settings.inactive_warn_days + DELAI_GRACE_JOURS,
                        )
                    )
                    sujet, corps = build_warning(user, jour_suppression)
                    succes, detail = send_email(user.email, sujet, corps)
                    if not succes:
                        # Sans mail parti, pas d'avertissement enregistre : le
                        # compte sera represente au passage suivant plutot que
                        # supprime sans que personne n'ait ete prevenu.
                        log.warning("Avertissement non envoye a %s : %s", user.email, detail)
                        continue
                    user.inactivity_warned_at = now
                    db.commit()
                    log.info("Avertissement d'inactivite envoye a %s", user.email)
                    avertis += 1
            except Exception:
                db.rollback()
                log.exception("Inactivite : compte %s ignore", ident)

    return (avertis, supprimes)


def run_unverified_purge(now: datetime | None = None) -> int:
    """Supprime les comptes dont l'adresse n'a jamais ete confirmee.

    Pas d'avertissement ici, contrairement aux comptes dormants : l'adresse
    n'a jamais ete verifiee, et y ecrire serait justement ecrire a quelqu'un
    qui n'a peut-etre rien demande. Le delai est annonce sur la page
    d'attente et dans le mail de confirmation.

    Supprimer libere aussi l'adresse : si quelqu'un s'est inscrit avec
    l'adresse d'un autre, le vrai proprietaire peut ensuite creer son compte.
    """
    if not settings.require_email_verification or settings.unverified_delete_days <= 0:
        return 0

    now = now or datetime.now()
    limite = now - timedelta(days=settings.unverified_delete_days)
    supprimes = 0

    with SessionLocal() as db:
        comptes = db.execute(
            select(User).where(
                User.email_verified_at.is_(None),
                User.created_at < limite,
            )
        ).scalars().all()
        for user in comptes:
            ident = user.id
            # Un compte a la fois : une erreur sur l'un ne bloque pas les autres.
            try:
                adresse, uid = user.email, user.id
                projets.avant_suppression_compte(db, user)
                dossiers = [
                    Path(settings.upload_dir) / f"task_{t.id}"
                    for t in db.execute(
                        select(Task).where(Task.user_id == user.id)
                    ).scalars()
                ]
                db.delete(user)
                db.commit()
                for dossier in dossiers:
                    shutil.rmtree(dossier, ignore_errors=True)
                importer.oublier(uid)
                deletions.compte_supprime(adresse, motif="non_confirme")
                log.info("Compte non confirme supprime : %s", adresse)
                supprimes += 1
            except Exception:
                db.rollback()
                log.exception("Purge : compte %s ignore", ident)

    return supprimes
