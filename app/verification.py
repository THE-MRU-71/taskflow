"""Confirmation de l'adresse mail a l'inscription.

Le lien porte un jeton signe avec SECRET_KEY (itsdangerous, deja utilise
par les sessions). Rien n'est stocke en base pour le jeton : la signature
suffit a prouver qu'il vient du serveur, et l'horodatage qu'elle contient
suffit a le faire expirer.

Le jeton contient l'identifiant ET l'adresse du compte. Si l'adresse
changeait entre l'envoi et le clic, le lien ne confirmerait pas une adresse
que personne n'a verifiee.

Un sel propre a cet usage (« taskflow-verify-email ») : un jeton fabrique
pour autre chose avec la meme cle ne peut pas servir de confirmation.
"""

import hashlib

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import settings
from .i18n import t, tm

SEL = "taskflow-verify-email"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.secret_key, salt=SEL)


def make_token(user_id: int, email: str) -> str:
    return _serializer().dumps({"uid": user_id, "email": email})


def read_token(token: str) -> tuple[str, dict | None]:
    """Renvoie ("ok", donnees), ("expire", None) ou ("invalide", None)."""
    try:
        data = _serializer().loads(token, max_age=settings.verify_link_hours * 3600)
    except SignatureExpired:
        return "expire", None
    except BadSignature:
        return "invalide", None
    if not isinstance(data, dict) or "uid" not in data or "email" not in data:
        return "invalide", None
    return "ok", data


def link(user_id: int, email: str) -> str:
    return f"{settings.base_url.rstrip('/')}/verify-email/{make_token(user_id, email)}"


MAIL_CONFIRMATION = """Bonjour,

Un compte Taskflow vient d'etre cree avec cette adresse.
Pour l'activer, ouvre ce lien :

  {lien}

Le lien est valable {heures} heures.

Si tu n'es pas a l'origine de cette inscription, ignore simplement
ce message : sans confirmation, le compte sera supprime
automatiquement sous {jours} jours, et tu ne recevras plus rien
de notre part."""


def build_message(user_id: int, email: str) -> tuple[str, str]:
    """Dans la langue courante : celle de l'inscription, ou du compte
    (l'appelant fixe i18n.en_langue(user.lang) hors requete)."""
    corps = tm(MAIL_CONFIRMATION, lien=link(user_id, email),
               heures=settings.verify_link_hours, jours=settings.unverified_delete_days)
    return t("Taskflow : confirme ton adresse mail"), corps


# ------------------------------------------------ mot de passe oublie
#
# Lien valable 1 heure, et UNE seule fois : le jeton contient une empreinte
# du mot de passe actuel. Des qu'il est change, l'empreinte ne correspond
# plus et le lien meurt -- y compris les autres liens demandes entre-temps.
# Rien a stocker en base pour obtenir ce comportement.

SEL_RESET = "taskflow-reset-password"
RESET_SECONDES = 3600


def _empreinte(password_hash: str) -> str:
    import hashlib

    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:16]


def make_reset_token(user_id: int, password_hash: str) -> str:
    s = URLSafeTimedSerializer(settings.secret_key, salt=SEL_RESET)
    return s.dumps({"uid": user_id, "h": _empreinte(password_hash)})


def read_reset_token(token: str) -> tuple[str, dict | None]:
    """("ok", donnees) / ("expire", None) / ("invalide", None).

    L'empreinte n'est PAS verifiee ici : il faut le compte pour la comparer
    (voir reset_token_matches).
    """
    s = URLSafeTimedSerializer(settings.secret_key, salt=SEL_RESET)
    try:
        data = s.loads(token, max_age=RESET_SECONDES)
    except SignatureExpired:
        return "expire", None
    except BadSignature:
        return "invalide", None
    if not isinstance(data, dict) or "uid" not in data or "h" not in data:
        return "invalide", None
    return "ok", data


def reset_token_matches(data: dict, password_hash: str) -> bool:
    return data.get("h") == _empreinte(password_hash)


def build_reset_message(user_id: int, email: str, password_hash: str) -> tuple[str, str]:
    lien = f"{settings.base_url.rstrip('/')}/reset/{make_reset_token(user_id, password_hash)}"
    return t("Taskflow : reinitialiser ton mot de passe"), tm(MAIL_REINITIALISATION, email=email, lien=lien)


MAIL_REINITIALISATION = """Bonjour,

Une reinitialisation du mot de passe a ete demandee pour ton compte
Taskflow ({email}). Pour choisir un nouveau mot de passe :

  {lien}

Le lien est valable 1 heure et ne sert qu'une fois.

Si tu n'as rien demande, ignore ce message : ton mot de passe actuel
reste valable et personne ne peut s'en servir sans ce lien."""


# ------------------------------------------------ changement d'adresse

SEL_EMAIL = "taskflow-change-email"
EMAIL_SECONDES = 24 * 3600


def etat_compte(user) -> str:
    """Empreinte de l'etat du compte : secret de session, generation des
    sessions et mot de passe. Elle change si le compte est remplace par un
    autre, si le mot de passe change ou apres « me deconnecter partout » :
    un lien emis avant n'est alors plus accepte."""
    brut = f"{user.session_nonce or ''}|{user.session_version or 1}|{user.password_hash or ''}"
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()[:20]


def make_email_token(user, ancienne: str, nouvelle: str) -> str:
    s = URLSafeTimedSerializer(settings.secret_key, salt=SEL_EMAIL)
    return s.dumps({"uid": user.id, "old": ancienne, "new": nouvelle, "g": etat_compte(user)})


def read_email_token(token: str) -> tuple[str, dict | None]:
    s = URLSafeTimedSerializer(settings.secret_key, salt=SEL_EMAIL)
    try:
        data = s.loads(token, max_age=EMAIL_SECONDES)
    except SignatureExpired:
        return "expire", None
    except BadSignature:
        return "invalide", None
    if not isinstance(data, dict) or not {"uid", "old", "new"} <= set(data):
        return "invalide", None
    return "ok", data


def build_email_change_message(user, ancienne: str, nouvelle: str) -> tuple[str, str]:
    lien = (f"{settings.base_url.rstrip('/')}/settings/email/confirm/"
            f"{make_email_token(user, ancienne, nouvelle)}")
    return t("Taskflow : confirme ta nouvelle adresse"), tm(MAIL_NOUVELLE_ADRESSE, ancienne=ancienne, lien=lien)


MAIL_NOUVELLE_ADRESSE = """Bonjour,

Le compte Taskflow {ancienne} demande a utiliser cette adresse
pour se connecter et recevoir ses rappels. Pour confirmer :

  {lien}

Le lien est valable 24 heures. Tant qu'il n'est pas ouvert, rien ne
change. Si tu n'es pas a l'origine de cette demande, ignore ce message."""


def masquer(email: str) -> str:
    """t***@exemple.com : assez pour se reconnaitre, pas assez pour etre lu
    par-dessus l'epaule sur un ecran de notification."""
    local, _, domaine = (email or "").partition("@")
    return f"{local[:1]}***@{domaine}" if domaine else "***"
