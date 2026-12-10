"""Connexion avec Google (3.6) -- OpenID Connect, flux « code » avec PKCE.

Le parcours :

1. /auth/google : on tire trois secrets a usage unique (state, nonce,
   verificateur PKCE), gardes dans la session chiffree du navigateur, puis
   on envoie la personne chez Google.
2. Google renvoie sur /auth/google/retour avec un « code ». On verifie que
   `state` est bien celui de cette session (sinon : quelqu'un essaie de
   faire entrer la personne dans SON compte a lui), puis le serveur echange
   le code contre un « id_token » directement aupres de Google.
3. Le id_token dit qui est la personne : `sub` (identifiant stable), son
   adresse et si Google l'a verifiee. On controle l'emetteur, le
   destinataire (notre client), l'expiration et le nonce.

Pourquoi la signature du id_token n'est pas verifiee ici : il arrive par
la reponse HTTPS du serveur de jetons de Google, a une requete que NOUS
avons faite, avec notre secret. C'est le cas prevu par OpenID Connect Core
(3.1.3.7, point 6) : la verification TLS du serveur suffit. Cela evite de
telecharger et de suivre les cles de Google, et une dependance de plus.

Aucun jeton d'acces n'est garde : Taskflow ne lit rien chez Google.
Portees demandees : openid, email, profile -- rien d'autre.
"""

import base64
import hashlib
import json
import logging
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import settings

log = logging.getLogger("taskflow.google")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
EMETTEURS = ("https://accounts.google.com", "accounts.google.com")
CLE_SESSION = "oidc_google"
# Temps laisse pour choisir son compte chez Google et revenir.
DUREE_MAX = 10 * 60
INTENTIONS = ("login", "link")


class ErreurGoogle(Exception):
    """Reponse de Google absente, refusee ou incoherente."""


def adresse_retour() -> str:
    return settings.base_url.rstrip("/") + "/auth/google/retour"


def _b64url(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode("ascii")


def debut(session: dict, intention: str = "login") -> str:
    """Prepare la session et renvoie l'adresse Google ou envoyer la personne."""
    verificateur = secrets.token_urlsafe(48)
    etat = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(24)
    session[CLE_SESSION] = {
        "state": etat,
        "nonce": nonce,
        "verifier": verificateur,
        "intent": intention if intention in INTENTIONS else "login",
        "t": int(time.time()),
    }
    params = {
        "client_id": settings.google_client_id.strip(),
        "redirect_uri": adresse_retour(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": etat,
        "nonce": nonce,
        "code_challenge": _b64url(hashlib.sha256(verificateur.encode("ascii")).digest()),
        "code_challenge_method": "S256",
        # Toujours laisser choisir le compte : sur un PC partage, on ne veut
        # pas entrer silencieusement avec le Google de quelqu'un d'autre.
        "prompt": "select_account",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def reprendre(session: dict, etat_recu: str) -> dict | None:
    """Le contexte enregistre par debut(), retire de la session (usage
    unique), s'il correspond a `etat_recu` et n'a pas expire. Sinon None."""
    ctx = session.pop(CLE_SESSION, None)
    if not isinstance(ctx, dict) or not etat_recu:
        return None
    if not secrets.compare_digest(str(ctx.get("state", "")), etat_recu):
        return None
    if int(time.time()) - int(ctx.get("t", 0)) > DUREE_MAX:
        return None
    return ctx


def _poster_jeton(donnees: dict) -> dict:
    """Appel HTTPS au serveur de jetons de Google. Isole pour les tests."""
    corps = urllib.parse.urlencode(donnees).encode("ascii")
    requete = urllib.request.Request(
        TOKEN_URL, data=corps, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(requete, timeout=15) as rep:
            return json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # Le detail de Google (invalid_grant...) va au journal, pas a l'ecran.
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            detail = ""
        log.warning("Google a refuse l'echange du code (%s) : %s", e.code, detail)
        raise ErreurGoogle("refus") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        log.warning("Google injoignable pour l'echange du code : %s", e)
        raise ErreurGoogle("injoignable") from None
    except ValueError:
        raise ErreurGoogle("reponse illisible") from None


def _lire_id_token(jeton: str) -> dict:
    try:
        charge = jeton.split(".")[1]
        charge += "=" * (-len(charge) % 4)
        return json.loads(base64.urlsafe_b64decode(charge.encode("ascii")))
    except (IndexError, ValueError, UnicodeError):
        raise ErreurGoogle("id_token illisible") from None


def identite(code: str, ctx: dict) -> dict:
    """Echange le code et renvoie l'identite verifiee :
    {"sub", "email", "email_verified", "name"}. Leve ErreurGoogle sinon."""
    if not code:
        raise ErreurGoogle("pas de code")
    reponse = _poster_jeton({
        "code": code,
        "client_id": settings.google_client_id.strip(),
        "client_secret": settings.google_client_secret.strip(),
        "redirect_uri": adresse_retour(),
        "grant_type": "authorization_code",
        "code_verifier": ctx["verifier"],
    })
    jeton = reponse.get("id_token") if isinstance(reponse, dict) else None
    if not jeton:
        raise ErreurGoogle("pas de id_token")
    c = _lire_id_token(jeton)
    maintenant = int(time.time())
    if c.get("iss") not in EMETTEURS:
        raise ErreurGoogle("emetteur inattendu")
    aud = c.get("aud")
    if (aud if isinstance(aud, str) else None) != settings.google_client_id.strip():
        raise ErreurGoogle("destinataire inattendu")
    if not isinstance(c.get("exp"), (int, float)) or c["exp"] < maintenant - 60:
        raise ErreurGoogle("id_token expire")
    if not secrets.compare_digest(str(c.get("nonce", "")), str(ctx.get("nonce", ""))):
        raise ErreurGoogle("nonce different")
    sub = str(c.get("sub") or "").strip()
    if not sub or len(sub) > 255:
        raise ErreurGoogle("sub absent")
    return {
        "sub": sub,
        "email": str(c.get("email") or "").strip().lower()[:255],
        # Google l'envoie en booleen ; d'anciens jetons en texte « true ».
        "email_verified": c.get("email_verified") in (True, "true"),
        "name": str(c.get("given_name") or c.get("name") or "").strip()[:80],
    }
