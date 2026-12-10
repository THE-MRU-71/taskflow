"""Limitation du nombre de tentatives, en memoire.

Pourquoi pas une librairie (slowapi...) : le service tourne dans un seul
processus uvicorn, un dictionnaire suffit, et chaque dependance de plus est
une dependance a surveiller avec pip-audit.

Pourquoi en memoire seulement : les cles contiennent des adresses IP et des
adresses mail. Les ecrire sur le disque creerait un journal de frequentation
qu'il faudrait ensuite declarer, proteger et purger. Ici, elles disparaissent
d'elles-memes au bout de la fenetre, et toutes au redemarrage. Le prix a
payer -- un redemarrage remet les compteurs a zero -- est negligeable.

Fenetre glissante : on garde l'horodatage de chaque tentative et on compte
celles des N dernieres secondes. Contrairement a une fenetre fixe (« 5 par
heure pile »), il n'y a pas de moment ou l'on peut enchainer 2 x 5 essais a
cheval sur deux heures.
"""

import ipaddress
import logging
import threading
import time
from collections import deque

from fastapi import Request

from .config import settings

log = logging.getLogger("taskflow.ratelimit")

_verrou = threading.Lock()
_essais: dict[str, deque] = {}
# -inf plutot que 0 : time.monotonic() part de zero au demarrage de la
# machine. Avec 0, le premier menage attendrait 5 minutes apres un reboot.
_dernier_menage = float("-inf")

# (nombre maximal, fenetre en secondes). Reglages fixes plutot qu'en .env :
# ce sont des garde-fous, pas des choix de fonctionnement, et une valeur mal
# tapee (0, 99999) les rendrait inutiles sans que personne ne le remarque.
LIMITES = {
    # Echecs de connexion sur UN compte, d'ou qu'ils viennent : c'est ce qui
    # arrete une attaque repartie sur plusieurs adresses IP.
    "login_email": (5, 15 * 60),
    # Toutes les tentatives de connexion d'une meme adresse IP, reussies ou
    # non : ce qui arrete quelqu'un qui essaie un mot de passe sur des
    # centaines de comptes differents.
    "login_ip": (20, 15 * 60),
    # Creations de compte depuis une meme adresse IP.
    "register_ip": (5, 60 * 60),
    # Renvoi du lien de confirmation : chaque clic envoie un vrai mail.
    "verify_resend": (3, 60 * 60),
    # Formulaire de retour : chaque envoi part aussi dans la boite admin.
    "feedback": (5, 60 * 60),
    # Mot de passe oublie : par adresse IP, et par adresse mail visee --
    # sans la seconde, on pourrait inonder la boite de quelqu'un de liens
    # depuis plusieurs adresses.
    "forgot_ip": (5, 60 * 60),
    "forgot_email": (3, 60 * 60),
    # Changement d'adresse mail : chaque demande envoie un mail a une
    # adresse choisie par l'utilisateur.
    "email_change": (3, 60 * 60),
    # Mail de test et renvoi de la presentation : chaque clic passe par le
    # serveur d'envoi de l'operateur, dont le quota est partage par tous.
    "test_mail": (3, 60 * 60),
    "welcome_resend": (2, 60 * 60),
    # Import : l'analyse d'un fichier coute du temps de calcul au serveur.
    "import": (10, 60 * 60),
    # Demandes d'acces : chaque envoi fait partir un mail de confirmation,
    # par adresse IP et par adresse visee.
    "candidature_ip": (5, 60 * 60),
    "candidature_email": (3, 24 * 60 * 60),
    # Actions de l'administrateur qui envoient un mail (invitation, renvoi).
    "admin_invite": (30, 60 * 60),
    # 3.0 : projets partages. Chaque invitation peut faire partir un mail
    # vers une adresse choisie par l'utilisateur, comme chaque tache confiee
    # a un autre membre.
    "projet_invite": (20, 24 * 60 * 60),
    "projet_mail": (40, 60 * 60),
    # 3.6 : « Continuer avec Google ». Chaque depart fait un aller-retour
    # chez Google ; 20 par quart d'heure laisse largement le droit a l'erreur.
    "google_ip": (20, 15 * 60),
    # 3.4 : assistant IA. Chaque question occupe le serveur d'IA plusieurs
    # secondes ; compte par compte, pas par adresse.
    "assistant": (30, 60 * 60),
}


def _adresse(texte: str):
    try:
        return ipaddress.ip_address(texte.strip())
    except ValueError:
        return None


def _proxys_de_confiance() -> list:
    reseaux = []
    for morceau in (settings.trusted_proxies or "").split(","):
        morceau = morceau.strip()
        if morceau:
            try:
                reseaux.append(ipaddress.ip_network(morceau, strict=False))
            except ValueError:
                log.warning("TRUSTED_PROXIES : valeur ignoree %r", morceau)
    return reseaux


def _pair_de_confiance(ip) -> bool:
    """Le pair peut-il transmettre l'adresse du visiteur ?"""
    reseaux = _proxys_de_confiance()
    if not reseaux:
        return _interne(ip)
    return ip is not None and any(ip in r for r in reseaux)


def cle_adresse(texte: str) -> str:
    """Forme unique d'une adresse pour les compteurs.

    Une meme adresse IPv6 s'ecrit de plusieurs facons (majuscules, zeros) : on
    garde sa forme canonique. Et un seul abonnement IPv6 dispose en general
    d'un bloc /64 entier : compter adresse par adresse lui donnerait des
    milliards d'essais. Les IPv6 sont donc comptees par /64.
    """
    ip = _adresse(texte)
    if ip is None:
        return texte
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


def _interne(ip) -> bool:
    """Adresse de loopback ou de reseau prive : jamais celle d'un visiteur
    d'Internet, toujours celle d'un intermediaire (tunnel, proxy) ou du LAN."""
    return ip is None or ip.is_private or ip.is_loopback or ip.is_link_local


def resolve_ip(request: Request) -> tuple[str, str]:
    """(adresse du visiteur, d'ou elle vient).

    Trois montages possibles derriere Cloudflare Tunnel, et le code doit etre
    juste dans les trois sans qu'on ait a savoir lequel est en place :

    1. cloudflared dans la meme LXC : uvicorn voit 127.0.0.1, et par defaut
       il remplace deja cette adresse par celle de X-Forwarded-For. La
       connexion arrive donc avec l'IP publique du visiteur.
    2. cloudflared sur une autre machine du LAN : la connexion vient d'une
       IP privee (10.x...). La vraie adresse est dans CF-Connecting-IP.
    3. acces direct depuis le LAN : IP privee, sans en-tete Cloudflare.

    Regle : l'en-tete n'est cru que si la connexion vient d'une adresse
    interne. Quelqu'un sur Internet qui joindrait le service directement ne
    peut donc pas choisir son adresse en ecrivant l'en-tete lui-meme.

    Sources renvoyees : "cloudflare" (lue dans l'en-tete), "directe"
    (adresse de la connexion), "interne" (adresse privee faute de mieux).
    """
    pair = request.client.host if request.client else ""
    ip_pair = _adresse(pair)

    entete = settings.client_ip_header.strip()
    if entete and _pair_de_confiance(ip_pair):
        valeur = request.headers.get(entete, "").split(",")[0].strip()
        if _adresse(valeur) is not None:
            return valeur, "cloudflare"

    return (pair or "inconnu"), ("interne" if _interne(ip_pair) else "directe")


def client_ip(request: Request) -> str:
    return resolve_ip(request)[0]


_deja_signale = False


def ip_key(request: Request) -> str | None:
    """Cle pour les limites par adresse IP, ou None s'il ne faut pas limiter.

    Une adresse interne n'est PAS limitee. Si l'en-tete Cloudflare manque,
    tous les visiteurs d'Internet arrivent avec l'adresse du tunnel : les
    compter ensemble ferait qu'une seule personne qui se trompe de mot de
    passe bloquerait tout le monde. Dans ce cas, seules les limites par
    compte (login_email) restent actives -- elles ne dependent pas de l'IP.
    """
    global _deja_signale
    ip, source = resolve_ip(request)
    if source == "interne":
        if not _deja_signale:
            _deja_signale = True
            log.warning(
                "Adresse des visiteurs indisponible (connexion interne sans "
                "en-tete %s) : limites par IP inactives, limites par compte "
                "maintenues.", settings.client_ip_header or "d'origine",
            )
        return None
    return cle_adresse(ip)


def _menage(maintenant: float) -> None:
    """Retire les cles dont toutes les tentatives sont perimees.

    Sans ce menage, chaque adresse IP de passage laisserait une entree vide
    pour toujours : une fuite de memoire lente, et des adresses gardees bien
    au-dela de leur utilite.
    """
    global _dernier_menage
    if maintenant - _dernier_menage < 300:
        return
    _dernier_menage = maintenant
    # Fenetre propre a chaque regle (cle « regle:valeur ») : une regle a
    # fenetre longue (24 h) ne doit pas faire garder les compteurs des autres.
    fenetre_max = max(f for _, f in LIMITES.values())
    def fenetre(cle: str) -> int:
        return LIMITES.get(cle.split(":", 1)[0], (0, fenetre_max))[1]
    for cle in [c for c, d in _essais.items() if not d or maintenant - d[-1] > fenetre(c)]:
        del _essais[cle]


def _file(regle: str, cle: str, maintenant: float) -> deque:
    _, fenetre = LIMITES[regle]
    d = _essais.setdefault(f"{regle}:{cle}", deque())
    while d and maintenant - d[0] > fenetre:
        d.popleft()
    return d


def bloque(regle: str, cle: str | None) -> int:
    """0 si l'action est permise, sinon le nombre de minutes a attendre.

    Ne compte rien : on verifie d'abord, on enregistre ensuite avec
    `compter`. Separer les deux permet de ne compter que les echecs pour la
    connexion (un utilisateur qui se connecte bien ne doit pas s'user son
    quota), et toutes les tentatives pour l'inscription.
    """
    if not settings.rate_limit_enabled or cle is None:
        return 0
    maximum, fenetre = LIMITES[regle]
    maintenant = time.monotonic()
    with _verrou:
        _menage(maintenant)
        d = _file(regle, cle, maintenant)
        if len(d) < maximum:
            return 0
        reste = fenetre - (maintenant - d[0])
    return max(1, int(reste // 60) + 1)


def compter(regle: str, cle: str | None) -> None:
    if not settings.rate_limit_enabled or cle is None:
        return
    maintenant = time.monotonic()
    with _verrou:
        _file(regle, cle, maintenant).append(maintenant)


def effacer(regle: str, cle: str) -> None:
    """Remet un compteur a zero -- apres une connexion reussie, par exemple."""
    with _verrou:
        _essais.pop(f"{regle}:{cle}", None)


def reset() -> None:
    """Vide tout. Sert aux tests."""
    with _verrou:
        _essais.clear()


def message(minutes: int) -> str:
    from .i18n import t

    if minutes == 1:
        return t("Trop de tentatives. Reessaie dans 1 minute.")
    return t("Trop de tentatives. Reessaie dans {0} minutes.", minutes)
