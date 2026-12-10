"""Protection contre les requetes forgees depuis un autre site (CSRF).

Le probleme, concretement : tant que ton navigateur a une session Taskflow
ouverte, n'importe quelle page d'un autre site peut lui faire envoyer un
formulaire vers `/orders/12/delete`. Le navigateur joint le cookie de session
tout seul -- c'est son travail -- et l'application, qui ne voit qu'une requete
authentifiee parfaitement normale, execute. Aucun mot de passe n'a fuite,
aucune faille n'a ete exploitee, et la commande a disparu.

`SameSite=Lax` bloque deja l'essentiel des cas : le cookie n'est pas joint aux
requetes POST venues d'un autre domaine. C'est une bonne premiere barriere,
mais elle repose entierement sur le navigateur, elle ne couvre pas les
sous-domaines, et elle disparait si le reglage change un jour. Un jeton verifie
cote serveur ne depend de personne.

Le principe : chaque session porte un jeton aleatoire, recopie dans un champ
cache de chaque formulaire. A la reception d'un POST, le jeton du formulaire
doit correspondre a celui de la session. Un site tiers peut faire envoyer la
requete, mais il ne peut pas lire le jeton -- la politique d'origine des
navigateurs le lui interdit.

Choix d'implementation : un middleware ASGI brut plutot qu'une dependance
FastAPI posee sur chaque route. Une dependance qu'on oublie d'ajouter sur une
seule route laisse un trou, et rien ne le signale. Ici, la protection est
active par defaut sur tout ce qui modifie quelque chose, et les rares
exceptions sont declarees explicitement plus bas.
"""

import hmac
import html
import re
import logging
import secrets

from starlette.requests import Request
from starlette.responses import HTMLResponse

log = logging.getLogger("taskflow.csrf")

FIELD = "csrf_token"
HEADER = "x-csrf-token"
SESSION_KEY = "_csrf"
_CHEMIN_SUR = re.compile(r"/[A-Za-z0-9/_.-]*")


def _taille_max() -> int:
    """Plafond d'un corps de requete : le plus gros televersement permis,
    plus une marge pour les autres champs du formulaire."""
    from .config import settings
    return (int(settings.max_upload_mb) + 2) * 1024 * 1024

# Ces methodes ne modifient rien : elles n'ont pas a etre protegees.
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}

# Chemins dispenses de jeton. La liste doit rester minuscule et chaque entree
# doit se justifier -- c'est exactement la ou se logent les oublis.
EXEMPT_PREFIXES = (
    "/healthz",   # sonde de vie, sans effet de bord
    "/feed/",     # flux ICS : lecture seule, protege par son propre jeton d'URL
)


def get_token(session: dict) -> str:
    """Jeton de la session, cree au premier appel."""
    token = session.get(SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[SESSION_KEY] = token
    return token


def rotate(session: dict) -> str:
    """Renouvelle le jeton. A appeler a la connexion.

    Sans cela, un jeton obtenu avant l'authentification resterait valable
    apres : c'est le principe de la fixation de session, applique au CSRF.
    """
    session[SESSION_KEY] = secrets.token_urlsafe(32)
    return session[SESSION_KEY]


def _page_erreur(chemin: str, session_existante: bool) -> str:
    """Page lisible par quelqu'un qui n'a rien demande a personne.

    Un mur de texte brut sur fond blanc, pour un visiteur qui essaie
    simplement de creer son compte, ressemble a un site casse. Il faut lui
    dire quoi faire, et lui donner le bouton pour le faire.
    """
    # Langue : celle de la requete, fixee par le middleware de langue, qui
    # enveloppe celui-ci.
    from .i18n import langue, t

    if session_existante:
        titre = t("Formulaire expire")
        explication = t(
            "Cette page est restee ouverte trop longtemps. Recharge-la et "
            "recommence, rien n'est perdu."
        )
    else:
        titre = t("Cookies bloques")
        explication = t(
            "Ton navigateur n'a pas conserve le cookie de session, sans lequel "
            "la connexion est impossible. Si tu as ouvert ce lien depuis une "
            "application (Instagram, Facebook, Messenger), ouvre-le plutot "
            "dans Safari ou Chrome : le navigateur integre de ces "
            "applications bloque souvent les cookies."
        )
    bouton = t("Reessayer")
    # Le chemin de la requete n'est repris que s'il a une forme simple de
    # chemin local ; tout le reste renvoie a l'accueil. Il est de toute facon
    # echappe avant d'entrer dans la page.
    if chemin in ("/login", "/register"):
        retour = "/login"
    elif _CHEMIN_SUR.fullmatch(chemin or "") and not chemin.startswith("//"):
        retour = chemin
    else:
        retour = "/"
    retour = html.escape(retour, quote=True)
    return f"""<!doctype html>
<html lang="{langue()}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titre}</title>
<style>
 body {{ font: 16px/1.6 system-ui, sans-serif; margin: 0; padding: 40px 20px;
        background: #F5F6F5; color: #1A1D1B; }}
 .box {{ max-width: 460px; margin: 0 auto; background: #fff; padding: 24px;
        border-radius: 12px; border: 1px solid #E2E5E3; }}
 h1 {{ font-size: 20px; margin: 0 0 10px; }}
 a.btn {{ display: inline-block; margin-top: 18px; padding: 10px 18px;
         background: #2F6F62; color: #fff; text-decoration: none;
         border-radius: 8px; }}
</style></head>
<body><div class="box">
  <h1>{titre}</h1>
  <p>{explication}</p>
  <a class="btn" href="{retour}">{bouton}</a>
</div></body></html>"""


class CSRFMiddleware:
    """Verifie le jeton sur toute requete qui modifie l'etat.

    Doit etre installe **a l'interieur** de SessionMiddleware, faute de quoi
    `scope["session"]` n'existe pas encore au moment de la verification.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in SAFE_METHODS:
            return await self.app(scope, receive, send)

        chemin = scope.get("path", "")
        if chemin.startswith(EXEMPT_PREFIXES):
            return await self.app(scope, receive, send)

        attendu = (scope.get("session") or {}).get(SESSION_KEY)
        if not attendu:
            # Pas de session : la requete sera refusee quoi qu'il arrive.
            # On repond tout de suite, sans lire le corps.
            log.warning("Requete refusee (CSRF : session absente) : %r", chemin[:200])
            reponse = HTMLResponse(_page_erreur(chemin, False), status_code=403)
            return await reponse(scope, receive, send)

        # Taille annoncee trop grande : refus avant toute lecture.
        limite = _taille_max()
        for cle, valeur in scope.get("headers", []):
            if cle == b"content-length":
                try:
                    if int(valeur) > limite:
                        return await self._trop_gros(scope, receive, send)
                except ValueError:
                    return await self._trop_gros(scope, receive, send)

        # Le corps doit etre lu pour trouver le jeton, mais il doit aussi
        # rester disponible pour la route qui suit : on le met en memoire,
        # plafonne, et on le rejoue.
        tampon = bytearray()
        while True:
            message = await receive()
            tampon += message.get("body", b"")
            if len(tampon) > limite:
                return await self._trop_gros(scope, receive, send)
            if not message.get("more_body", False):
                break
        corps = bytes(tampon)

        fourni = await self._extract(scope, corps)

        # compare_digest plutot que « == » : la comparaison est a duree
        # constante, elle ne laisse pas deviner le jeton caractere par
        # caractere en mesurant le temps de reponse.
        if not attendu or not fourni or not hmac.compare_digest(str(fourni), str(attendu)):
            # « attendu » vide veut dire qu'aucune session n'existait : le
            # cookie n'a pas ete pose. C'est un cas different d'un jeton
            # perime, et il merite un message different -- l'un se resout en
            # rechargeant, l'autre en autorisant les cookies.
            cause = "session absente" if not attendu else "jeton different"
            log.warning("Requete refusee (CSRF : %s) : %r", cause, chemin[:200])
            reponse = HTMLResponse(_page_erreur(chemin, bool(attendu)), status_code=403)
            return await reponse(scope, receive, send)

        await self.app(scope, self._replay(corps), send)

    @staticmethod
    async def _trop_gros(scope, receive, send):
        from starlette.responses import PlainTextResponse
        log.warning("Requete refusee : corps trop volumineux (%r)", scope.get("path", "")[:200])
        return await PlainTextResponse("Requête trop volumineuse.", status_code=413)(scope, receive, send)

    @staticmethod
    def _replay(corps: bytes):
        """Rend le corps a la route suivante, une seule fois."""
        envoye = False

        async def receive():
            nonlocal envoye
            if not envoye:
                envoye = True
                return {"type": "http.request", "body": corps, "more_body": False}
            return {"type": "http.disconnect"}

        return receive

    @staticmethod
    async def _extract(scope, corps: bytes) -> str | None:
        """Jeton trouve dans l'en-tete, sinon dans le formulaire."""
        for cle, valeur in scope.get("headers", []):
            if cle.decode("latin-1").lower() == HEADER:
                return valeur.decode("latin-1")

        request = Request(scope, CSRFMiddleware._replay(corps))
        try:
            form = await request.form()
        except Exception:          # corps illisible : pas de jeton, donc refus
            return None
        try:
            valeur = form.get(FIELD)
            return valeur if isinstance(valeur, str) else None
        finally:
            await form.close()     # fichiers temporaires du formulaire liberes
