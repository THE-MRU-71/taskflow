"""Suivi de la phase de test (2.7) : savoir si l'outil sert, sans traceur.

- precision_par_mois : ecart entre duree estimee et duree reelle, mois par
  mois. Pour un compte (son tableau de bord) ou pour toute l'instance (page
  d'administration : des totaux, jamais le detail d'un compte). C'est ce
  qui dit si le « moteur » d'estimation tient sa promesse.
- compteurs anonymes par mois : decalages du Planning proposes et
  appliques. Aucun identifiant de compte n'est stocke ; les propositions
  deja comptees le jour meme sont reconnues en memoire seulement.
- taches quotidiennes : rappel a l'administrateur pour les demandes d'acces
  qui attendent, mail de retour d'experience a J+21 pour les personnes qui
  l'ont accepte, alerte disque.
"""

import hashlib
import logging
import shutil
import threading
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import i18n
from .config import settings
from .i18n import t, tm
from .models import (
    DEMANDE_EN_ATTENTE,
    STATUS_DONE,
    AccessRequest,
    Task,
    UsageCounter,
    User,
)

log = logging.getLogger("taskflow.suivi")

DECALAGES_PROPOSES = "replan_proposed"
DECALAGES_APPLIQUES = "replan_applied"


# ------------------------------------------------------------ precision

def _mois_precedents(n: int, aujourd: date) -> list[str]:
    a, m = aujourd.year, aujourd.month
    sortie = []
    for _ in range(n):
        sortie.append(f"{a:04d}-{m:02d}")
        m -= 1
        if m == 0:
            a, m = a - 1, 12
    return list(reversed(sortie))


def precision_par_mois(db: Session, user_id: int | None = None, mois: int = 6,
                       aujourd: date | None = None) -> list[dict]:
    """[{mois, ecart (en %), taches}] des `mois` derniers mois, du plus
    ancien au plus recent. ecart = somme |reel - estime| / somme reel : 0 %
    veut dire des estimations parfaites. None quand le mois n'a aucune tache
    comparable."""
    aujourd = aujourd or date.today()
    liste = _mois_precedents(mois, aujourd)
    debut = datetime(int(liste[0][:4]), int(liste[0][5:]), 1)
    stmt = select(Task.completed_at, Task.estimated_minutes, Task.actual_minutes).where(
        Task.status == STATUS_DONE,
        Task.completed_at.is_not(None),
        Task.completed_at >= debut,
        Task.estimated_minutes > 0,
        Task.actual_minutes > 0,
    )
    if user_id is not None:
        stmt = stmt.where(Task.user_id == user_id)
    cumul = {m: [0, 0, 0] for m in liste}   # ecart absolu, reel, nombre
    for fini, estime, reel in db.execute(stmt):
        cle = f"{fini.year:04d}-{fini.month:02d}"
        if cle in cumul:
            c = cumul[cle]
            c[0] += abs(reel - estime)
            c[1] += reel
            c[2] += 1
    sortie = []
    for m in liste:
        ecart_abs, reel, n = cumul[m]
        sortie.append({
            "mois": m,
            "ecart": round(ecart_abs * 100 / reel) if reel else None,
            "taches": n,
        })
    return sortie


# ------------------------------------------------------------ compteurs

_deja_vus: set[str] = set()
_jour_vus: date | None = None
_verrou = threading.Lock()


def incrementer(db: Session, cle: str, n: int = 1, quand: date | None = None) -> None:
    if n <= 0:
        return
    mois = (quand or date.today()).strftime("%Y-%m")
    ligne = db.execute(
        select(UsageCounter).where(UsageCounter.month == mois, UsageCounter.key == cle)
    ).scalar_one_or_none()
    if ligne is None:
        db.add(UsageCounter(month=mois, key=cle, value=n))
    else:
        ligne.value += n
    db.commit()


def propositions_vues(db: Session, user_id: int, moves) -> None:
    """Compte les decalages proposes, chacun une seule fois par jour.

    La page Planning se rafraichit toute seule : sans ce filtre, chaque
    rechargement recompterait les memes propositions. Le filtre vit en
    memoire (empreintes, sans identifiant lisible) et se vide chaque jour ;
    rien de ce qui est ecrit en base ne permet de remonter a un compte.
    """
    global _jour_vus
    aujourd = date.today()
    nouveaux = 0
    with _verrou:
        if _jour_vus != aujourd:
            _deja_vus.clear()
            _jour_vus = aujourd
        for m in moves:
            empreinte = hashlib.sha256(
                f"{user_id}:{m.task.id}:{m.to_date}".encode()).hexdigest()[:16]
            if empreinte not in _deja_vus:
                _deja_vus.add(empreinte)
                nouveaux += 1
    incrementer(db, DECALAGES_PROPOSES, nouveaux)


def compteurs_par_mois(db: Session, mois: int = 6, aujourd: date | None = None) -> list[dict]:
    liste = _mois_precedents(mois, aujourd or date.today())
    valeurs = {(c.month, c.key): c.value for c in db.execute(
        select(UsageCounter).where(UsageCounter.month.in_(liste))).scalars()}
    return [{"mois": m,
             "proposes": valeurs.get((m, DECALAGES_PROPOSES), 0),
             "appliques": valeurs.get((m, DECALAGES_APPLIQUES), 0)} for m in liste]


# ------------------------------------------------------------ taches du jour

def _envoyer(dest: str, sujet: str, corps: str) -> bool:
    from .mailer import send_email
    succes, detail = send_email(dest, sujet, corps)
    if not succes:
        log.warning("Mail de suivi non envoye : %s", detail)
    return succes


def rappel_candidatures(db: Session, maintenant: datetime | None = None) -> int:
    """Un mail a l'administrateur listant les demandes qui attendent depuis
    plus de CANDIDATURE_REMIND_DAYS jours. Chaque demande n'y figure qu'une
    fois tous les N jours. Renvoie le nombre de demandes rappelees."""
    jours = settings.candidature_remind_days
    admin = settings.admin_email.strip()
    if jours <= 0 or not admin:
        return 0
    maintenant = maintenant or datetime.now()
    seuil = maintenant - timedelta(days=jours)
    demandes = [d for d in db.execute(
        select(AccessRequest).where(AccessRequest.status == DEMANDE_EN_ATTENTE,
                                    AccessRequest.confirmed_at < seuil)
        .order_by(AccessRequest.confirmed_at)).scalars()
        if d.reminded_at is None or d.reminded_at < seuil]
    if not demandes:
        return 0
    lignes = [f"{len(demandes)} demande(s) d’accès attendent ta réponse depuis plus de {jours} jours :", ""]
    for d in demandes:
        lignes.append(f"  - {d.name} <{d.email}>, depuis le {d.confirmed_at:%d/%m/%Y}")
    lignes += ["", f"Accepter ou refuser : {settings.base_url.rstrip('/')}/admin/candidatures",
               "", "Ce rappel revient tous les "
               f"{jours} jours tant qu’une demande attend (CANDIDATURE_REMIND_DAYS)."]
    if _envoyer(admin, f"Taskflow : {len(demandes)} demande(s) d’accès en attente", "\n".join(lignes)):
        for d in demandes:
            d.reminded_at = maintenant
        db.commit()
        return len(demandes)
    return 0


MAIL_RETOUR = """Bonjour,

Cela fait {semaines} semaines que tu utilises Taskflow, et tu avais accepte
de donner un petit retour. Trois questions, deux minutes :

  1. Est-ce que tu planifies encore ta semaine avec Taskflow ?
  2. Les durees proposees sont-elles devenues plus justes avec le temps ?
  3. Qu'est-ce qui te manque, ou qu'est-ce qui t'agace ?

Le formulaire est deja pret dans l'application :

  {lien}

Merci ! Ce message ne sera pas renvoye."""

QUESTIONS_RETOUR = ("1. Est-ce que tu planifies encore ta semaine avec Taskflow ?\n\n"
                    "2. Les durees proposees sont-elles devenues plus justes avec le temps ?\n\n"
                    "3. Qu'est-ce qui te manque, ou qu'est-ce qui t'agace ?\n")


def mail_retour(user: User) -> tuple[str, str]:
    with i18n.en_langue(user.lang):
        return (t("Taskflow : ton avis apres quelques semaines ?"),
                tm(MAIL_RETOUR, semaines=max(1, round(settings.feedback_after_days / 7)),
                   lien=f"{settings.base_url.rstrip('/')}/settings?retour=1#apropos"))


def demandes_de_retour(db: Session, maintenant: datetime | None = None) -> int:
    """Une seule fois par compte, FEEDBACK_AFTER_DAYS jours apres sa
    creation, et seulement si la personne l'a accepte dans sa demande."""
    jours = settings.feedback_after_days
    if jours <= 0:
        return 0
    maintenant = maintenant or datetime.now()
    comptes = db.execute(select(User).where(
        User.feedback_ok.is_(True), User.feedback_asked_at.is_(None),
        User.suspended_at.is_(None), User.email_verified_at.is_not(None),
        User.created_at < maintenant - timedelta(days=jours))).scalars().all()
    n = 0
    for user in comptes:
        try:
            sujet, corps = mail_retour(user)
            if _envoyer(user.email, sujet, corps):
                user.feedback_asked_at = maintenant
                db.commit()
                n += 1
        except Exception:
            db.rollback()
            log.exception("Demande de retour en echec pour un compte")
    return n


def espace_libre_mb() -> int | None:
    from .main import upload_root
    try:
        return shutil.disk_usage(upload_root()).free // (1024 * 1024)
    except OSError:
        return None


def alerte_disque() -> bool:
    """Mail a l'administrateur si l'espace libre passe sous DISK_ALERT_MB."""
    seuil = settings.disk_alert_mb
    admin = settings.admin_email.strip()
    libre = espace_libre_mb()
    if seuil <= 0 or not admin or libre is None or libre >= seuil:
        return False
    corps = "\n".join([
        f"Il reste {libre} Mo libres sur le disque de Taskflow (seuil d’alerte : {seuil} Mo).",
        "",
        f"Sous {settings.min_free_disk_mb} Mo, les envois de pièces jointes seront refusés "
        "(MIN_FREE_DISK_MB). La base, elle, continue de grandir.",
        "",
        "À regarder : sauvegardes de base gardées dans /opt/taskflow/data/,",
        "archives dans /opt/taskflow/updates/, journaux (journalctl --disk-usage),",
        "ou agrandir le disque du conteneur depuis Proxmox.",
    ])
    return _envoyer(admin, f"Taskflow : disque presque plein ({libre} Mo libres)", corps)


def run_quotidien() -> None:
    """Tache planifiee, une fois par jour. Chaque partie est isolee : un
    echec sur l'une n'empeche pas les autres."""
    from .db import SessionLocal
    from . import projets
    for nom, travail in (("rappel des demandes", lambda db: rappel_candidatures(db)),
                         ("demandes de retour", lambda db: demandes_de_retour(db)),
                         ("alerte disque", lambda db: alerte_disque()),
                         # 3.0 : une invitation expiree ne garde pas d'adresse.
                         ("invitations de projet expirees",
                          lambda db: projets.purger_invitations(db))):
        try:
            with SessionLocal() as db:
                travail(db)
        except Exception:
            log.exception("Suivi quotidien : %s en echec", nom)


# ------------------------------------------------------------ bilan du mois

def _debut_mois(d: date) -> datetime:
    return datetime(d.year, d.month, 1)


def bilan(db: Session, debut: datetime, fin: datetime) -> dict:
    """Totaux d'une periode [debut, fin[ : aucun nom, aucune adresse.

    Compte actif = venu au moins un jour de la periode (jour de derniere
    visite, ou date de derniere connexion, dans la periode ou apres). Les
    dates ne gardant que la plus recente visite, un compte venu dans la
    periode puis revenu ensuite compte bien ; un compte venu seulement
    apres la fin aussi -- d'ou l'envoi au matin du 1er, quand l'ecart est
    de quelques heures au plus.
    """
    from sqlalchemy import or_
    from .models import Attachment
    comptes = db.execute(select(func.count()).select_from(User)).scalar_one()
    actifs = db.execute(select(func.count()).select_from(User).where(
        or_(User.last_active_at >= debut, User.last_login_at >= debut),
        User.created_at < fin)).scalar_one()
    nouveaux = db.execute(select(func.count()).select_from(User).where(
        User.created_at >= debut, User.created_at < fin)).scalar_one()
    suspendus = db.execute(select(func.count()).select_from(User).where(
        User.suspended_at.is_not(None))).scalar_one()
    terminees = db.execute(select(func.count()).select_from(Task).where(
        Task.status == STATUS_DONE, Task.completed_at >= debut, Task.completed_at < fin)).scalar_one()
    en_attente = db.execute(select(func.count()).select_from(AccessRequest).where(
        AccessRequest.status == DEMANDE_EN_ATTENTE)).scalar_one()
    stockage = db.execute(select(func.coalesce(func.sum(Attachment.size_bytes), 0))).scalar_one()
    mois = debut.strftime("%Y-%m")
    precision = next((p for p in precision_par_mois(db, None, 1, debut.date())), None)
    compteur = next((c for c in compteurs_par_mois(db, 1, debut.date())), None)
    return {
        "mois": mois, "comptes": comptes, "actifs": actifs, "nouveaux": nouveaux,
        "suspendus": suspendus, "terminees": terminees, "en_attente": en_attente,
        "stockage_mb": round(int(stockage) / (1024 * 1024), 1), "libre_mb": espace_libre_mb(),
        "ecart": precision["ecart"] if precision else None,
        "proposes": compteur["proposes"] if compteur else 0,
        "appliques": compteur["appliques"] if compteur else 0,
    }


MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
           "septembre", "octobre", "novembre", "décembre"]


def mail_bilan(b: dict, en_cours: bool = False) -> tuple[str, str]:
    """Bilan pour l'administrateur, en francais, sans aucun nom."""
    a, m = int(b["mois"][:4]), int(b["mois"][5:])
    nom = f"{MOIS_FR[m - 1]} {a}"
    pct = round(b["actifs"] * 100 / b["comptes"]) if b["comptes"] else 0
    lignes = [
        f"Bilan de Taskflow pour {nom}" + (" (mois en cours, jusqu’à aujourd’hui)" if en_cours else "") + ".",
        "",
        f"  Comptes actifs     : {b['actifs']} sur {b['comptes']} ({pct} %)",
        f"  Nouveaux comptes   : {b['nouveaux']}",
        f"  Comptes suspendus  : {b['suspendus']}",
        f"  Tâches terminées   : {b['terminees']}",
        f"  Écart d’estimation : " + (f"{b['ecart']} %" if b["ecart"] is not None else "pas de donnée"),
        f"  Demandes en attente: {b['en_attente']}",
        f"  Pièces jointes     : {b['stockage_mb']} Mo"
        + (f" (disque libre : {b['libre_mb']} Mo)" if b.get("libre_mb") is not None else ""),
        "",
        "Compte actif : venu au moins un jour dans le mois. Ce bilan ne contient",
        "que des totaux : aucun nom ni aucune adresse.",
        "",
        f"Détail : {settings.base_url.rstrip('/')}/admin/candidatures",
        "Pour ne plus le recevoir : MONTHLY_REPORT=false dans le .env.",
    ]
    return f"Taskflow : bilan de {nom}", "\n".join(lignes)


def envoyer_bilan(db: Session, aujourd: date | None = None, en_cours: bool = False) -> bool:
    """Le 1er du mois : bilan du mois precedent. en_cours=True : du 1er du
    mois courant a maintenant (bouton « Recevoir le bilan maintenant »)."""
    admin = settings.admin_email.strip()
    if not admin:
        return False
    aujourd = aujourd or date.today()
    if en_cours:
        debut, fin = _debut_mois(aujourd), datetime.now() + timedelta(seconds=1)
    else:
        fin = _debut_mois(aujourd)
        debut = _debut_mois((fin - timedelta(days=1)).date())
    sujet, corps = mail_bilan(bilan(db, debut, fin), en_cours)
    return _envoyer(admin, sujet, corps)


def run_bilan_mensuel() -> None:
    if not settings.monthly_report:
        return
    from .db import SessionLocal
    try:
        with SessionLocal() as db:
            envoyer_bilan(db)
    except Exception:
        log.exception("Bilan mensuel en echec")
