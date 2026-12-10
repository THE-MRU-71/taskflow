"""Annonces de nouveautes : ce que l'administrateur choisit de montrer aux
utilisateurs apres une mise a jour.

Le journal technique (CHANGELOG.md) parle a l'administrateur : noms de
fichiers, versions de dependances, correctifs internes. Les utilisateurs
n'ont besoin que des deux ou trois changements qui touchent leur usage,
dits simplement. Le panneau /admin/annonces sert a faire ce tri : on coche,
on reformule, on publie. Chaque compte voit ensuite l'annonce une fois, a sa
prochaine visite, et la referme d'un clic.
"""

import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import changelog
from .config import settings
from .db import SessionLocal
from .models import (
    ANNONCE_IGNOREE,
    ANNONCE_PUBLIEE,
    ANNONCE_RETIREE,
    Announcement,
    User,
)

log = logging.getLogger("taskflow.annonces")

TITRE_DEFAUT = "Du nouveau dans Taskflow"
# « Message a tous » (2.8) : paragraphes plus longs qu'un point de nouveaute.
MAX_PARAGRAPHES = 6
MAX_PARAGRAPHE = 1000
MESSAGE_ENVOI_EN_COURS = -1   # mailed_count pendant l'envoi des mails
MESSAGE_ENVOI_ECHEC = -2      # aucun mail n'est parti (SMTP en panne...)
MAX_POINTS = 12
MAX_LONGUEUR = 400


def is_admin(user: User | None) -> bool:
    """Le seul compte administrateur est celui de ADMIN_EMAIL.

    Pas de colonne « role » en base : un role stocke se modifie par erreur ou
    par une faille, alors que le .env n'est lisible que par root et par le
    service. Changer d'administrateur, c'est changer une ligne et redemarrer.
    """
    admin = settings.admin_email.strip().lower()
    # L'adresse doit avoir ete confirmee, meme si la confirmation est
    # desactivee pour les autres comptes : sinon n'importe qui pourrait
    # s'inscrire avec ADMIN_EMAIL et obtenir le role.
    return bool(admin and user is not None and user.email.lower() == admin
                and user.email_verified_at is not None)


def derniere_version_traitee(db: Session) -> str | None:
    """Version la plus recente deja annoncee, ignoree ou retiree."""
    versions = db.execute(select(Announcement.version)).scalars().all()
    valides = []
    for v in versions:
        try:
            valides.append((changelog.cle(v), v))
        except ValueError:
            continue
    return max(valides)[1] if valides else None


def versions_a_traiter(db: Session) -> list[dict]:
    """Versions du journal que le panneau n'a encore ni annoncees ni ignorees,
    la plus recente d'abord, chacune avec ses points."""
    derniere = derniere_version_traitee(db)
    resultat = []
    for v in changelog.lire():
        if derniere is not None and changelog.cle(v["version"]) <= changelog.cle(derniere):
            continue
        resultat.append({**v, "items": changelog.items(v["body"])})
    return resultat


def dernier_id(db: Session) -> int:
    """Identifiant de la plus recente annonce, quel que soit son etat."""
    return db.execute(select(func.coalesce(func.max(Announcement.id), 0))).scalar_one()


def nettoyer(points: list[str]) -> list[str]:
    """Points non vides, raccourcis, sans doublon, dans l'ordre donne."""
    vus, resultat = set(), []
    for p in points:
        texte = " ".join((p or "").split())[:MAX_LONGUEUR]
        if texte and texte not in vus:
            vus.add(texte)
            resultat.append(texte)
    return resultat[:MAX_POINTS]


def publier(db: Session, version: str, titre: str, points: list[str]) -> Announcement:
    annonce = Announcement(
        version=version,
        title=(titre or "").strip()[:200] or TITRE_DEFAUT,
        items_json=json.dumps(nettoyer(points), ensure_ascii=False),
        status=ANNONCE_PUBLIEE,
    )
    db.add(annonce)
    db.commit()
    return annonce


def ignorer(db: Session, version: str) -> Announcement:
    annonce = Announcement(version=version, title="", items_json="[]", status=ANNONCE_IGNOREE)
    db.add(annonce)
    db.commit()
    return annonce


def retirer(db: Session, annonce: Announcement) -> None:
    annonce.status = ANNONCE_RETIREE
    db.commit()


def non_lues(db: Session, user: User) -> list[Announcement]:
    """Annonces publiees apres la derniere que ce compte a refermee,
    de la plus ancienne a la plus recente. Un message envoye par mail
    seulement (banner=False) n'a pas de bandeau."""
    depuis = user.last_seen_announcement_id or 0
    return db.execute(
        select(Announcement)
        .where(Announcement.status == ANNONCE_PUBLIEE, Announcement.id > depuis,
               Announcement.banner.is_(True))
        .order_by(Announcement.id)
    ).scalars().all()


def textes(annonce: Announcement, lang: str | None) -> tuple[str, list[str]]:
    """(titre, points) dans la langue du compte : la version anglaise d'un
    message quand elle existe et que le compte est en anglais, sinon le
    francais."""
    if lang == "en" and annonce.kind == "message" and annonce.items_en:
        return (annonce.title_en or annonce.title), annonce.items_en
    return annonce.title, annonce.items


# ------------------------------------------------------------ message a tous

def paragraphes(texte: str) -> list[str]:
    """Texte libre -> paragraphes (separes par une ligne vide)."""
    blocs = [" ".join(b.split())[:MAX_PARAGRAPHE]
             for b in str(texte or "").replace("\r\n", "\n").split("\n\n")]
    return [b for b in blocs if b][:MAX_PARAGRAPHES]


def dernier_mail_message(db: Session) -> Announcement | None:
    return db.execute(
        # Un envoi en cours ou reussi compte pour la limite ; un envoi dont
        # aucun mail n'est parti ne doit pas bloquer un nouvel essai.
        select(Announcement).where(Announcement.kind == "message",
                                   (Announcement.mailed_count > 0)
                                   | (Announcement.mailed_count == MESSAGE_ENVOI_EN_COURS))
        .order_by(Announcement.id.desc()).limit(1)
    ).scalar_one_or_none()


def prochain_mail_possible(db: Session) -> datetime | None:
    """None si un message par mail peut partir maintenant, sinon la date."""
    jours = settings.broadcast_mail_min_days
    dernier = dernier_mail_message(db)
    if jours <= 0 or dernier is None:
        return None
    prochain = dernier.created_at + timedelta(days=jours)
    return prochain if prochain > datetime.now() else None


def publier_message(db: Session, titre: str, texte: str, titre_en: str, texte_en: str,
                    bandeau: bool, mail: bool, bouton_retour: bool) -> Announcement:
    annonce = Announcement(
        version="message", kind="message",
        title=" ".join((titre or "").split())[:200],
        items_json=json.dumps(paragraphes(texte), ensure_ascii=False),
        title_en=" ".join((titre_en or "").split())[:200],
        items_en_json=json.dumps(paragraphes(texte_en), ensure_ascii=False),
        feedback_link=bool(bouton_retour), banner=bool(bandeau),
        mailed_count=MESSAGE_ENVOI_EN_COURS if mail else 0,
        status=ANNONCE_PUBLIEE,
    )
    db.add(annonce)
    db.commit()
    return annonce


def destinataires(db: Session) -> list[User]:
    """Comptes a l'adresse confirmee et non suspendus."""
    return db.execute(select(User).where(
        User.email_verified_at.is_not(None), User.suspended_at.is_(None)).order_by(User.id)).scalars().all()


MAIL_MESSAGE_PIED = """{lien_retour}--
Tu recois ce message parce que tu as un compte sur Taskflow ({base}).
Ces messages restent rares : un par mois au plus."""


def mail_message(annonce: Announcement, user: User) -> tuple[str, str]:
    from . import i18n
    titre, points = textes(annonce, user.lang)
    with i18n.en_langue(user.lang):
        base = settings.base_url.rstrip("/")
        lien = (i18n.t("Donner mon avis : {0}", f"{base}/settings#apropos") + "\n\n"
                if annonce.feedback_link else "")
        corps = "\n\n".join(points) + "\n\n" + i18n.tm(MAIL_MESSAGE_PIED, lien_retour=lien, base=base)
    return f"Taskflow : {titre}", corps


def envoyer_message(annonce_id: int) -> int:
    """Tache de fond : envoie le message a chaque compte, dans sa langue.
    Un echec sur une adresse n'arrete pas les autres. Renvoie le nombre
    de mails partis."""
    from .mailer import send_email
    envoyes = 0
    with SessionLocal() as db:
        annonce = db.get(Announcement, annonce_id)
        if annonce is None:
            return 0
        for user in destinataires(db):
            try:
                sujet, corps = mail_message(annonce, user)
                succes, detail = send_email(user.email, sujet, corps)
                if succes:
                    envoyes += 1
                else:
                    log.warning("Message a tous non envoye a un compte : %s", detail)
            except Exception:
                log.exception("Message a tous : echec pour un compte")
        annonce.mailed_count = envoyes or MESSAGE_ENVOI_ECHEC
        db.commit()
    log.info("Message a tous n° %s : %s mail(s) envoye(s)", annonce_id, envoyes)
    return envoyes


def pour_affichage(user: User | None) -> dict | None:
    """Ce que le bandeau doit montrer a ce compte, ou None.

    Appelee par le gabarit commun, sur chaque page : d'ou une session a
    part, courte, qui ne depend pas de celle de la route. Plusieurs annonces
    non lues sont fondues en une seule : quelqu'un qui revient apres trois
    mises a jour lit un bandeau, pas trois.
    """
    if user is None or getattr(user, "id", None) is None:
        return None
    with SessionLocal() as db:
        compte = db.get(User, user.id)
        if compte is None:
            return None
        annonces = non_lues(db, compte)
        if not annonces:
            return None
        par_langue = [textes(a, compte.lang) for a in annonces]
        messages = all(a.kind == "message" for a in annonces)
        points = [p for _, pts in par_langue for p in pts]
        points = points[:MAX_PARAGRAPHES * 2] if messages else nettoyer(points)
        if not points:
            return None
        return {
            "title": par_langue[-1][0] or TITRE_DEFAUT,
            "items": points,
            "version": annonces[-1].version,
            "last_id": annonces[-1].id,
            # 2.8 : un message de l'administrateur s'affiche en paragraphes,
            # avec le bouton vers le formulaire de retour s'il l'a demande.
            "message": messages,
            "feedback_link": any(a.feedback_link for a in annonces),
        }


def marquer_lues(db: Session, user: User, jusqu_a: int | None = None) -> None:
    """Referme les annonces jusqu'a `jusqu_a` (par defaut : toutes).

    La borne est celle que le bandeau affichait. Si une annonce est publiee
    pendant que la personne lit, son clic ne doit pas refermer une annonce
    qu'elle n'a jamais vue.
    """
    plafond = dernier_id(db)
    cible = plafond if jusqu_a is None else max(0, min(jusqu_a, plafond))
    if cible > (user.last_seen_announcement_id or 0):
        user.last_seen_announcement_id = cible
        db.commit()


def statistiques(db: Session) -> dict:
    """Pour chaque annonce publiee : combien de comptes l'ont refermee, sur
    combien etaient concernes.

    Seuls comptent les comptes qui existaient a la publication : un compte
    cree ensuite part de la derniere annonce sans l'avoir vue, et le compter
    comme lecteur gonflerait le chiffre.
    """
    total = db.execute(select(func.count()).select_from(User)).scalar_one()
    vues = {}
    for a in db.execute(select(Announcement).where(Announcement.status == ANNONCE_PUBLIEE)).scalars():
        concernes = select(func.count()).select_from(User).where(User.created_at <= a.created_at)
        vues[a.id] = {
            "vues": db.execute(concernes.where(User.last_seen_announcement_id >= a.id)).scalar_one(),
            "concernes": db.execute(concernes).scalar_one(),
        }
    return {"comptes": total, "vues": vues}
