"""En-tetes de securite HTTP.

Chaque en-tete ferme une porte precise ; ils sont poses sur toutes les
reponses, pages comme fichiers statiques.

La politique CSP (Content-Security-Policy) est la plus utile et la plus
exigeante. Elle dit au navigateur : n'execute que les scripts venant de ce
site, plus les blocs <script> portant le jeton (nonce) de CETTE reponse. Si
quelqu'un parvenait un jour a glisser du HTML dans une page -- un nom de
tache mal echappe, par exemple -- son script serait refuse par le navigateur
au lieu de s'executer avec la session de la victime.

Consequence pour les gabarits : plus aucun onclick="..." / onsubmit="..."
dans le HTML. Les comportements passent par des attributs data-* traites
par /static/ui.js (voir ce fichier).

Les styles gardent 'unsafe-inline' : les gabarits utilisent des attributs
style="..." (couleur d'accent, barres de charge). Une injection de style ne
permet pas d'executer du code ; le gain ne vaudrait pas la reecriture.
"""

import secrets

from fastapi import Request

from .config import settings



def build_csp(nonce: str) -> str:
    directives = [
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "style-src 'self' 'unsafe-inline'",
        # Polices hebergees par l'application : plus aucune origine externe.
        "font-src 'self'",
        # data: et blob: pour les apercus d'images generes cote navigateur
        "img-src 'self' data: blob:",
        "connect-src 'self'",
        "object-src 'none'",
        # empeche une balise <base> injectee de detourner les liens relatifs
        "base-uri 'self'",
        # les formulaires ne peuvent poster que vers ce site
        "form-action 'self'",
        # personne ne peut afficher Taskflow dans un cadre (clickjacking)
        "frame-ancestors 'none'",
    ]
    return "; ".join(directives)


async def security_headers(request: Request, call_next):
    # Le nonce est tire AVANT le rendu : les gabarits le lisent dans
    # request.state pour le poser sur leurs blocs <script>. Un nouveau a
    # chaque reponse, sinon il ne protegerait de rien.
    nonce = secrets.token_urlsafe(16)
    request.state.csp_nonce = nonce

    reponse = await call_next(request)
    h = reponse.headers

    # Le navigateur ne devine pas le type d'un fichier : une piece jointe
    # declaree image ne sera jamais executee comme du HTML ou du JS.
    h["X-Content-Type-Options"] = "nosniff"
    # Doublon volontaire de frame-ancestors pour les vieux navigateurs.
    h["X-Frame-Options"] = "DENY"
    # Aucune adresse de page n'est transmise aux sites exterieurs
    # (liens dans les notes) : elles peuvent contenir des identifiants.
    h["Referrer-Policy"] = "same-origin"
    h["Permissions-Policy"] = "geolocation=(), microphone=(), camera=(), payment=(), usb=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"

    # HSTS : le navigateur refusera desormais le HTTP pour ce domaine. Seulement
    # quand le service est servi en HTTPS -- en HTTP sur le LAN, l'en-tete
    # serait ignore au mieux, et source de confusion au pire.
    if settings.secure_cookies:
        h["Strict-Transport-Security"] = "max-age=31536000"

    mode = settings.csp_mode.strip().lower()
    if mode in ("enforce", "report") and reponse.headers.get(
        "content-type", ""
    ).startswith("text/html"):
        nom = (
            "Content-Security-Policy"
            if mode == "enforce"
            else "Content-Security-Policy-Report-Only"
        )
        h[nom] = build_csp(nonce)

    return reponse
