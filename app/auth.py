from datetime import date, datetime, time
import bcrypt
from fastapi import Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from .db import get_db
from .models import User


class NotAuthenticated(Exception):
    """Levee quand une page protegee est demandee sans session valide."""


class EmailNotVerified(Exception):
    """Session valide, mais adresse mail pas encore confirmee.

    Distincte de NotAuthenticated : la personne est bien connectee, on ne la
    renvoie pas au formulaire de connexion mais a la page qui explique quoi
    faire (et permet de renvoyer le lien).
    """


# bcrypt ne lit que les 72 premiers octets d'un mot de passe. Jusqu'a la
# version 4, il tronquait en silence ; depuis la 5, il leve une erreur. Sans
# cette troncature explicite, un compte cree avec un long mot de passe (une
# phrase de passe, des accents -- 2 octets chacun en UTF-8) ne pourrait plus
# se connecter apres la mise a jour : verify_password renverrait False.
# Tronquer ici reproduit exactement ce que faisait l'ancienne version.
BCRYPT_MAX_BYTES = 72


def _octets(plain: str) -> bytes:
    return plain.encode("utf-8")[:BCRYPT_MAX_BYTES]


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(_octets(plain), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_octets(plain), hashed.encode("utf-8"))
    except ValueError:
        return False


def login_user(request: Request, user: User) -> None:
    """Ouvre la session et renouvelle le jeton CSRF.

    Sans cette rotation, un jeton obtenu avant l'authentification resterait
    valable apres : c'est la fixation de session, appliquee au CSRF. Quelqu'un
    qui parvient a faire utiliser un jeton qu'il connait a une victime pourrait
    ensuite forger des requetes valides une fois celle-ci connectee.
    """
    from .csrf import rotate

    request.session["user_id"] = user.id
    # Numero de generation des sessions du compte, recopie dans le cookie.
    # Le relever (end_all_sessions) invalide d'un coup tous les cookies
    # emis avant, sur tous les appareils : c'est « me deconnecter partout ».
    request.session["sv"] = user.session_version or 1
    request.session["sn"] = user.session_nonce or ""
    rotate(request.session)


def end_all_sessions(request: Request | None, user: User) -> None:
    """Deconnecte tous les appareils de ce compte.

    Le cookie de session est signe mais stocke chez le visiteur : le serveur
    ne peut pas l'effacer a distance. Il peut en revanche refuser tout cookie
    qui porte une generation depassee -- c'est ce que fait current_user_any.

    Si `request` est fourni, la session en cours est aussitot rouverte avec
    la nouvelle generation : on deconnecte les AUTRES appareils, pas celui
    qui vient de cliquer. Le commit reste a la charge de l'appelant.
    """
    user.session_version = (user.session_version or 1) + 1
    if request is not None:
        login_user(request, user)


def logout_user(request: Request) -> None:
    request.session.clear()


def current_user_any(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """Utilisateur connecte, adresse confirmee ou non.

    Reservee aux quelques routes qu'un compte non confirme doit pouvoir
    atteindre : la page d'attente et le renvoi du lien. Partout ailleurs,
    c'est current_user.
    """
    user_id = request.session.get("user_id")
    if not user_id:
        raise NotAuthenticated()
    user = db.get(User, user_id)
    if user is None:
        request.session.clear()
        raise NotAuthenticated()
    # Cookie d'une generation depassee : l'appareil a ete deconnecte a
    # distance (bouton, changement ou reinitialisation du mot de passe).
    # Un cookie sans numero date d'avant cette fonction : il reste valable
    # tant que le compte n'a jamais demande de deconnexion generale.
    if request.session.get("sv", 1) != (user.session_version or 1):
        request.session.clear()
        raise NotAuthenticated()
    # Le cookie doit porter le secret de CE compte. Sinon il a ete emis pour
    # un autre compte (supprime depuis) qui avait le meme numero, ou avant
    # la v2.4 : dans les deux cas, on redemande la connexion.
    if not session_valide(request, user):
        request.session.clear()
        raise NotAuthenticated()
    # Compte suspendu par l'administrateur (2.7) : la session tombe.
    if user.suspended_at is not None:
        request.session.clear()
        raise NotAuthenticated()
    noter_visite(db, user)
    return user


def noter_visite(db: Session, user: User) -> None:
    """Jour de la derniere visite (2.8), ecrit au plus une fois par jour.

    Seulement le jour : l'heure ne sert a rien et en dirait trop. Cette date
    alimente le bilan mensuel (combien de comptes actifs, sans nom) et la
    purge des comptes dormants -- qui ne visait jusqu'ici que la date de
    connexion, alors qu'une session reste ouverte des semaines.
    """
    jour = datetime.combine(date.today(), time.min)
    if user.last_active_at is None or user.last_active_at < jour:
        user.last_active_at = jour
        try:
            db.commit()
        except Exception:
            db.rollback()


def session_valide(request: Request, user: User) -> bool:
    """Le cookie appartient-il bien a ce compte, a cette generation ?"""
    import hmac

    if request.session.get("sv", 1) != (user.session_version or 1):
        return False
    attendu = user.session_nonce or ""
    return bool(attendu) and hmac.compare_digest(str(request.session.get("sn", "")), attendu)


def is_verified(user: User) -> bool:
    from .config import settings

    return (not settings.require_email_verification) or user.email_verified_at is not None


def current_user(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """Dependance a mettre sur toutes les routes protegees.

    Le controle de confirmation est fait ici, une fois, plutot que dans
    chaque route : une route oubliee serait une porte ouverte, alors qu'ici
    c'est l'exception (current_user_any) qu'il faut demander explicitement.
    """
    user = current_user_any(request, db)
    if not is_verified(user):
        raise EmailNotVerified()
    return user


def redirect_to_login() -> RedirectResponse:
    return RedirectResponse("/login", status_code=303)
