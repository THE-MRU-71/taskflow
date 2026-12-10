"""Entree sur l'instance par demande d'acces (REGISTRATION_MODE=candidature).

Le parcours :

1. La personne remplit le formulaire /candidature. Rien n'est encore visible
   de l'administrateur : un lien de confirmation part sur l'adresse donnee.
   Une demande dont l'adresse n'est pas prouvee ne derange personne, et le
   formulaire ne peut pas servir a faire ecrire l'administrateur au nom
   d'une adresse qui n'est pas la sienne.
2. Le lien ouvert, la demande passe « en attente » et l'administrateur est
   prevenu par mail. Il la voit dans /admin/candidatures.
3. Acceptee : une invitation part (lien valable INVITATION_DAYS jours). La
   personne y choisit son mot de passe et le compte est cree, adresse deja
   confirmee -- elle vient de cliquer sur un lien recu a cette adresse.
   Refusee : un mail poli si l'administrateur le souhaite.

L'administrateur peut aussi inviter directement une adresse (kind=invitation).

Jetons : signes avec SECRET_KEY (itsdangerous), sels propres a chaque usage.
Le jeton d'invitation porte le `nonce` de la demande : un renvoi ou une
annulation en tire un nouveau, ce qui rend caducs les liens precedents.

Donnees personnelles : aucune adresse IP ; demande non confirmee
effacee apres CANDIDATURE_CONFIRM_HOURS, refusee ou invitation inutilisee
apres CANDIDATURE_KEEP_DAYS, acceptee effacee des que le compte existe.
"""

import logging
import secrets
from datetime import datetime, timedelta

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import i18n
from .config import settings
from .i18n import t, tm
from .models import (
    DEMANDE_ACCEPTEE,
    DEMANDE_EN_ATTENTE,
    DEMANDE_NON_CONFIRMEE,
    DEMANDE_REFUSEE,
    AccessRequest,
    User,
)
from .utils import une_ligne

log = logging.getLogger("taskflow.candidatures")

SEL_CONFIRMATION = "taskflow-candidature"
SEL_INVITATION = "taskflow-invitation"

# Listes du formulaire : (valeur stockee, libelle). Les libelles sont des
# cles de traduction ; la valeur stockee ne change jamais.
ACTIVITES = [
    ("artisan", "Artisan"),
    ("independant", "Independant / freelance"),
    ("technicien", "Technicien / support informatique"),
    ("salarie", "Salarie"),
    ("etudiant", "Etudiant"),
    ("autre", "Autre"),
]
OUTILS = [
    ("rien", "Rien de particulier / papier"),
    ("todoist", "Todoist"),
    ("google", "Google Tasks"),
    ("tableur", "Excel ou un autre tableur"),
    ("trello", "Trello ou Notion"),
    ("autre", "Autre outil"),
]
SOURCES = [
    ("bouche", "Bouche-a-oreille"),
    ("recommande", "Recommande par quelqu'un"),
    ("reseaux", "Reseaux sociaux"),
    ("autre", "Autre"),
]

USAGE_MIN, USAGE_MAX = 20, 600


def libelle(liste, valeur: str) -> str:
    return next((lib for v, lib in liste if v == valeur), "")


# ----------------------------------------------------------------- mode

def mode() -> str:
    """open, candidature ou closed -- le mode effectivement applique."""
    if not settings.allow_registration:
        return "closed"
    m = (settings.registration_mode or "").strip().lower()
    if m not in ("open", "candidature", "closed"):
        m = "candidature"
    if m == "candidature" and _aucun_compte():
        # Instance neuve : le premier compte (celui de l'administrateur)
        # s'inscrit librement, sinon personne ne pourrait jamais entrer.
        return "open"
    if m == "candidature" and not settings.admin_email.strip():
        # Personne pour traiter les demandes : les recueillir serait mentir.
        return "closed"
    return m


def _aucun_compte() -> bool:
    from .db import SessionLocal
    try:
        with SessionLocal() as db:
            return db.execute(select(User.id).limit(1)).first() is None
    except Exception:
        return False


# ----------------------------------------------------------------- jetons

def _serie(sel: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.secret_key, salt=sel)


def jeton_confirmation(demande: AccessRequest) -> str:
    return _serie(SEL_CONFIRMATION).dumps({"r": demande.id, "e": demande.email})


def jeton_invitation(demande: AccessRequest) -> str:
    return _serie(SEL_INVITATION).dumps({"r": demande.id, "e": demande.email, "n": demande.nonce})


def _base() -> str:
    return settings.base_url.rstrip("/")


def lien_confirmation(demande: AccessRequest) -> str:
    return f"{_base()}/candidature/confirmer/{jeton_confirmation(demande)}"


def lien_invitation(demande: AccessRequest) -> str:
    return f"{_base()}/invitation/{jeton_invitation(demande)}"


def _lire(sel: str, jeton: str, max_age: int) -> tuple[str, dict | None]:
    try:
        data = _serie(sel).loads(jeton, max_age=max_age)
    except SignatureExpired:
        return "expire", None
    except BadSignature:
        return "invalide", None
    if not isinstance(data, dict) or "r" not in data or "e" not in data:
        return "invalide", None
    return "ok", data


# ----------------------------------------------------------------- formulaire

class TropDeDemandes(Exception):
    pass


def nettoyer(form: dict) -> tuple[dict, list[str]]:
    """Champs du formulaire -> (valeurs propres, erreurs lisibles)."""
    from .utils import email_valide

    v = {
        "email": une_ligne(form.get("email", ""), 255).strip().lower(),
        "name": une_ligne(form.get("name", ""), 80).strip(),
        "activity": str(form.get("activity", "")).strip(),
        "activity_other": une_ligne(form.get("activity_other", ""), 80).strip(),
        "usage_text": "".join(c for c in str(form.get("usage_text", "")).replace("\r\n", "\n")
                              if c == "\n" or c.isprintable()).strip()[:USAGE_MAX],
        "current_tool": str(form.get("current_tool", "")).strip(),
        "source": str(form.get("source", "")).strip(),
        "referrer": une_ligne(form.get("referrer", ""), 120).strip(),
        "feedback_ok": bool(form.get("feedback_ok")),
    }
    erreurs = []
    if not v["name"]:
        erreurs.append(t("Indique ton prenom ou un pseudo."))
    if not email_valide(v["email"]):
        erreurs.append(t("Cette adresse ne semble pas valide."))
    if v["activity"] not in {a for a, _ in ACTIVITES}:
        erreurs.append(t("Choisis ton activite dans la liste."))
    if len(v["usage_text"]) < USAGE_MIN:
        erreurs.append(t("Dis en quelques mots ce que tu veux organiser ({0} caracteres au moins).", USAGE_MIN))
    if v["current_tool"] not in {a for a, _ in OUTILS}:
        v["current_tool"] = ""
    if v["source"] not in {a for a, _ in SOURCES}:
        v["source"] = ""
    if v["activity"] != "autre":
        v["activity_other"] = ""
    if not form.get("privacy_ok"):
        erreurs.append(t("Coche la case de confidentialite pour envoyer ta demande."))
    return v, erreurs


def soumettre(db: Session, valeurs: dict, lang: str) -> AccessRequest | None:
    """Enregistre (ou met a jour) la demande. Renvoie la demande a laquelle
    envoyer un lien de confirmation, ou None s'il ne faut rien envoyer.

    La page affichee ensuite est la meme dans tous les cas : elle ne doit pas
    dire si une adresse a deja un compte ou une demande en cours.
    """
    email = valeurs["email"]
    if db.execute(select(User.id).where(User.email == email)).first():
        log.info("Demande d'acces pour une adresse deja inscrite : rien n'est envoye")
        return None

    demande = db.execute(
        select(AccessRequest).where(AccessRequest.email == email)
        .order_by(AccessRequest.id.desc())
    ).scalars().first()
    if demande is not None and demande.status in (DEMANDE_EN_ATTENTE, DEMANDE_ACCEPTEE):
        # Deja entre les mains de l'administrateur : on ne relance rien.
        return None

    if demande is None:
        en_cours = db.execute(
            select(func.count()).select_from(AccessRequest)
            .where(AccessRequest.status.in_([DEMANDE_NON_CONFIRMEE, DEMANDE_EN_ATTENTE]))
        ).scalar_one()
        if settings.candidature_max_pending and en_cours >= settings.candidature_max_pending:
            raise TropDeDemandes()
        demande = AccessRequest(email=email, kind="candidature")
        db.add(demande)

    # Nouvelle demande, demande non confirmee reprise, ou demande refusee
    # puis refaite : les champs sont remplaces, le compteur repart.
    for cle in ("name", "activity", "activity_other", "usage_text", "current_tool",
                "source", "referrer", "feedback_ok"):
        setattr(demande, cle, valeurs[cle])
    demande.lang = i18n.valide(lang)
    demande.status = DEMANDE_NON_CONFIRMEE
    demande.created_at = datetime.now()
    demande.confirmed_at = demande.decided_at = demande.invited_at = None
    demande.nonce = ""
    db.commit()
    return demande


def confirmer(db: Session, jeton: str) -> tuple[str, AccessRequest | None, bool]:
    """(etat, demande, premiere_fois). etat : ok, expire, invalide."""
    etat, data = _lire(SEL_CONFIRMATION, jeton, settings.candidature_confirm_hours * 3600)
    if etat != "ok":
        return etat, None, False
    demande = db.get(AccessRequest, data["r"])
    if demande is None or demande.email != data["e"]:
        return "invalide", None, False
    if demande.status == DEMANDE_NON_CONFIRMEE:
        demande.status = DEMANDE_EN_ATTENTE
        demande.confirmed_at = datetime.now()
        db.commit()
        return "ok", demande, True
    return "ok", demande, False


# ----------------------------------------------------------------- administration

def en_attente(db: Session) -> list[AccessRequest]:
    return list(db.execute(
        select(AccessRequest).where(AccessRequest.status == DEMANDE_EN_ATTENTE)
        .order_by(AccessRequest.confirmed_at)
    ).scalars())


def invitations(db: Session) -> list[AccessRequest]:
    return list(db.execute(
        select(AccessRequest).where(AccessRequest.status == DEMANDE_ACCEPTEE)
        .order_by(AccessRequest.invited_at.desc())
    ).scalars())


def refusees(db: Session) -> list[AccessRequest]:
    return list(db.execute(
        select(AccessRequest).where(AccessRequest.status == DEMANDE_REFUSEE)
        .order_by(AccessRequest.decided_at.desc()).limit(20)
    ).scalars())


def nombre_en_attente(db: Session) -> int:
    return db.execute(
        select(func.count()).select_from(AccessRequest)
        .where(AccessRequest.status == DEMANDE_EN_ATTENTE)
    ).scalar_one()


def invitation_expiree(demande: AccessRequest) -> bool:
    return (demande.invited_at is None
            or demande.invited_at < datetime.now() - timedelta(days=settings.invitation_days))


def expire_le(demande: AccessRequest):
    return demande.invited_at + timedelta(days=settings.invitation_days) if demande.invited_at else None


def accepter(db: Session, demande: AccessRequest) -> None:
    """Accepte (ou renvoie) : nouveau nonce, les anciens liens meurent."""
    demande.status = DEMANDE_ACCEPTEE
    demande.decided_at = demande.decided_at or datetime.now()
    demande.nonce = secrets.token_hex(16)
    demande.invited_at = datetime.now()
    db.commit()


def refuser(db: Session, demande: AccessRequest) -> None:
    demande.status = DEMANDE_REFUSEE
    demande.decided_at = datetime.now()
    demande.nonce = ""
    db.commit()


def inviter(db: Session, email: str, nom: str, lang: str) -> AccessRequest | None:
    """Invitation directe. None si l'adresse a deja un compte."""
    if db.execute(select(User.id).where(User.email == email)).first():
        return None
    demande = db.execute(
        select(AccessRequest).where(AccessRequest.email == email)
        .order_by(AccessRequest.id.desc())
    ).scalars().first()
    if demande is None:
        demande = AccessRequest(email=email, kind="invitation")
        db.add(demande)
    demande.name = nom or demande.name or ""
    demande.lang = i18n.valide(lang)
    demande.confirmed_at = demande.confirmed_at or datetime.now()
    demande.decided_at = None
    accepter(db, demande)
    return demande


def lire_invitation(db: Session, jeton: str) -> tuple[str, AccessRequest | None]:
    """ok, expire ou invalide. Une invitation renvoyee ou annulee est invalide."""
    etat, data = _lire(SEL_INVITATION, jeton, settings.invitation_days * 86400)
    if etat != "ok":
        return etat, None
    demande = db.get(AccessRequest, data["r"])
    if (demande is None or demande.status != DEMANDE_ACCEPTEE or not demande.nonce
            or demande.email != data["e"]
            or not secrets.compare_digest(demande.nonce, str(data.get("n", "")))):
        return "invalide", None
    return "ok", demande


def purger(db: Session) -> int:
    """Efface ce qui n'a plus de raison d'etre garde. Renvoie le nombre."""
    maintenant = datetime.now()
    n = 0
    n += db.execute(delete(AccessRequest).where(
        AccessRequest.status == DEMANDE_NON_CONFIRMEE,
        AccessRequest.created_at < maintenant - timedelta(hours=settings.candidature_confirm_hours),
    )).rowcount or 0
    garde = maintenant - timedelta(days=settings.candidature_keep_days)
    n += db.execute(delete(AccessRequest).where(
        AccessRequest.status == DEMANDE_REFUSEE, AccessRequest.decided_at < garde,
    )).rowcount or 0
    n += db.execute(delete(AccessRequest).where(
        AccessRequest.status == DEMANDE_ACCEPTEE, AccessRequest.invited_at < garde,
    )).rowcount or 0
    db.commit()
    return n


def run_purge() -> None:
    """Tache quotidienne du planificateur."""
    from .db import SessionLocal
    try:
        with SessionLocal() as db:
            n = purger(db)
        if n:
            log.info("Demandes d'acces effacees : %s", n)
    except Exception:
        log.exception("Purge des demandes d'acces en echec")


# ----------------------------------------------------------------- mails

MAIL_CONFIRMATION = """Bonjour {nom},

Tu as demande un acces a Taskflow. Pour confirmer que cette adresse
est bien la tienne, ouvre ce lien :

  {lien}

Le lien est valable {heures} heures. Ta demande sera ensuite lue par
la personne qui gere le service, et tu recevras sa reponse ici.

Si tu n'as rien demande, ignore ce message : sans confirmation, la
demande est effacee automatiquement."""

MAIL_INVITATION = """Bonjour{nom},

Bonne nouvelle : ton acces a Taskflow est pret. Pour creer ton compte,
ouvre ce lien et choisis ton mot de passe :

  {lien}

Le lien est valable {jours} jours et ne sert qu'une fois."""

MAIL_REFUS = """Bonjour {nom},

Merci pour ta demande d'acces a Taskflow. Le service est pour l'instant
ouvert a un petit nombre de personnes, et ta demande n'a pas pu etre
retenue cette fois.

Tes informations seront effacees sous {jours} jours. Tu pourras refaire
une demande plus tard."""


def mail_confirmation(demande: AccessRequest) -> tuple[str, str]:
    with i18n.en_langue(demande.lang):
        return (t("Taskflow : confirme ta demande d'acces"),
                tm(MAIL_CONFIRMATION, nom=demande.name, lien=lien_confirmation(demande),
                   heures=settings.candidature_confirm_hours))


def mail_invitation(demande: AccessRequest) -> tuple[str, str]:
    with i18n.en_langue(demande.lang):
        return (t("Taskflow : ton acces est pret"),
                tm(MAIL_INVITATION, nom=(" " + demande.name) if demande.name else "",
                   lien=lien_invitation(demande), jours=settings.invitation_days))


def mail_refus(demande: AccessRequest) -> tuple[str, str]:
    with i18n.en_langue(demande.lang):
        return (t("Taskflow : ta demande d'acces"),
                tm(MAIL_REFUS, nom=demande.name, jours=settings.candidature_keep_days))


def mail_admin(demande: AccessRequest) -> tuple[str, str]:
    """Avis a l'administrateur, en francais comme les autres mails
    d'administration. Tout ce qu'il faut pour decider sans ouvrir la page."""
    with i18n.en_langue("fr"):
        lib = lambda liste, v: t(libelle(liste, v)) if libelle(liste, v) else "-"
        activite = lib(ACTIVITES, demande.activity)
        if demande.activity_other:
            activite += f" ({demande.activity_other})"
        source = lib(SOURCES, demande.source)
        if demande.referrer:
            source += f" ({demande.referrer})"
        lignes = [
            "Nouvelle demande d’accès à Taskflow, adresse confirmée.",
            "",
            f"  Nom       : {demande.name}",
            f"  Adresse   : {demande.email}",
            f"  Activité  : {activite}",
            f"  Outil     : {lib(OUTILS, demande.current_tool)}",
            f"  Connu par : {source}",
            f"  Retour    : {'d’accord pour un retour dans 2-3 semaines' if demande.feedback_ok else 'non'}",
            f"  Langue    : {demande.lang}",
            "",
            "Ce qu’il ou elle veut organiser :",
            demande.usage_text,
            "",
            f"Accepter ou refuser : {_base()}/admin/candidatures",
        ]
    return f"Taskflow : demande d’accès de {demande.name}", "\n".join(lignes)
