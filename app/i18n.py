"""Traduction francais / anglais.

Le texte francais sert de cle : `_("Mes taches")` renvoie « My tasks » en
anglais, et le texte tel quel en francais. Un texte absent du catalogue
reste en francais plutot que de casser la page -- et les tests
(test_correctifs.py, section i18n) verifient qu'il n'en manque aucun.

Catalogue : app/locales/en.json, { "texte francais": "English text" }.
Le francais affiche passe lui aussi par un catalogue, app/locales/fr.json,
{ "texte francais sans accents": "texte avec accents et typographie" } :
les cles restent celles du code (ASCII), l'affichage est accentue, avec
espaces insecables devant : ; ! ? et guillemets « ». ACCENTS = False rend
le texte des cles tel quel (les tests anciens comparent ces cles).
Les cles sont comparees espaces normalises : un texte de gabarit ecrit sur
plusieurs lignes correspond a sa cle sur une ligne.

Variables : `_("Tache ajoutee : {0}", titre)` ou `t("... {nom}", nom=x)`.
La traduction garde les memes {0} / {nom}, a la place qui convient a la
phrase anglaise.

La langue courante vit dans une variable de contexte, fixee pour chaque
requete par le middleware (cookie, sinon langue du navigateur), et le temps
d'un envoi de mail par `en_langue(user.lang)`.
"""

import contextlib
import contextvars
import json
from pathlib import Path

from markupsafe import Markup, escape

LANGUES = ("fr", "en")
DEFAUT = "fr"
COOKIE = "tf_lang"

_courante: contextvars.ContextVar[str] = contextvars.ContextVar("tf_lang", default=DEFAUT)
_CATALOGUE: dict[str, str] | None = None
_CATALOGUE_FR: dict[str, str] | None = None
_BRUT_FR: dict[str, str] | None = None

# Affichage francais accentue (catalogue fr.json). Les tests le coupent
# pour comparer les pages aux cles du code.
ACCENTS = True

# Cles demandees en anglais mais absentes du catalogue. Rempli en continu ;
# lu par les tests pour prouver que chaque page est entierement traduite.
MANQUANTES: set[str] = set()
# Idem pour le catalogue francais accentue.
MANQUANTES_FR: set[str] = set()


def _norme(texte: str) -> str:
    return " ".join(str(texte).split())


def catalogue() -> dict[str, str]:
    global _CATALOGUE
    if _CATALOGUE is None:
        chemin = Path(__file__).parent / "locales" / "en.json"
        brut = json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}
        _CATALOGUE = {_norme(k): v for k, v in brut.items()}
    return _CATALOGUE


def _lire(nom: str) -> dict[str, str]:
    chemin = Path(__file__).parent / "locales" / nom
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}


def catalogue_fr() -> dict[str, str]:
    global _CATALOGUE_FR
    if _CATALOGUE_FR is None:
        _CATALOGUE_FR = {_norme(k): v for k, v in _lire("fr.json").items()}
    return _CATALOGUE_FR


def _catalogue_brut_fr() -> dict[str, str]:
    global _BRUT_FR
    if _BRUT_FR is None:
        _BRUT_FR = _lire("fr.json")
    return _BRUT_FR


def _francais(texte) -> str:
    """Texte francais affiche : version accentuee du catalogue, en gardant
    les espaces de debut et de fin de l'original (lignes de mail)."""
    brut = str(texte)
    if not ACCENTS:
        return brut
    cle = _norme(brut)
    v = catalogue_fr().get(cle)
    if v is None:
        if cle:
            MANQUANTES_FR.add(cle)
        return brut
    debut = brut[: len(brut) - len(brut.lstrip())]
    fin = brut[len(brut.rstrip()):]
    return debut + v + fin


def recharger() -> None:
    global _CATALOGUE, _BRUT, _CATALOGUE_FR, _BRUT_FR
    _CATALOGUE = None
    _BRUT = None
    _CATALOGUE_FR = None
    _BRUT_FR = None


def valide(lang: str | None) -> str:
    return lang if lang in LANGUES else DEFAUT


def langue() -> str:
    return _courante.get()


def utiliser(lang: str | None):
    """Fixe la langue pour la suite du contexte ; renvoie le jeton de reset."""
    return _courante.set(valide(lang))


@contextlib.contextmanager
def en_langue(lang: str | None):
    """Le temps d'un bloc : sert aux mails, construits hors requete."""
    jeton = _courante.set(valide(lang))
    try:
        yield
    finally:
        _courante.reset(jeton)


def depuis_navigateur(accept_language: str | None) -> str:
    """« en-GB,en;q=0.9,fr;q=0.8 » -> en. Premiere langue connue, dans
    l'ordre de preference annonce par le navigateur."""
    for morceau in (accept_language or "").split(","):
        code = morceau.split(";")[0].strip().lower()[:2]
        if code in LANGUES:
            return code
    return DEFAUT


def traduire(texte: str) -> str:
    """Texte dans la langue courante, sans formatage."""
    if _courante.get() == DEFAUT:
        return _francais(texte)
    cle = _norme(texte)
    trad = catalogue().get(cle)
    if trad is None:
        MANQUANTES.add(cle)
        return cle
    return trad


def t(texte: str, *args, **kwargs) -> str:
    """Pour le code Python : chaine simple (messages, mails)."""
    s = traduire(texte)
    return s.format(*args, **kwargs) if (args or kwargs) else s


def _(texte: str, *args, **kwargs) -> Markup:
    """Pour les gabarits.

    Le texte traduit est sur (il vient des gabarits ou du catalogue, ecrits
    a la main) et peut contenir du balisage (<strong>, <a href=...>). Les
    VALEURS inserees, elles, sont echappees : un titre de tache contenant
    du HTML s'affiche tel quel, il ne s'execute pas.
    """
    s = Markup(traduire(texte))
    if args or kwargs:
        return s.format(*[escape(a) for a in args],
                        **{k: escape(v) for k, v in kwargs.items()})
    return s


def libelle(texte) -> str:
    """Libelle qui PEUT venir de l'utilisateur (type d'activite, par exemple :
    une liste proposee, mais aussi la saisie libre). Traduit s'il fait partie
    du catalogue, laisse tel quel sinon -- et jamais compte comme manquant :
    ce que la personne a ecrit n'a pas a etre traduit."""
    if texte is None:
        return ""
    if _courante.get() == DEFAUT:
        if not ACCENTS:
            return str(texte)
        return catalogue_fr().get(_norme(texte), str(texte))
    return catalogue().get(_norme(texte), str(texte))


# --- textes longs : mails ----------------------------------------------------
# Les mails sont du texte brut : sauts de ligne et alignements comptent. La
# cle est donc comparee telle quelle, sans normaliser les espaces, et la
# traduction rendue telle quelle. Catalogue : la meme table, cles exactes.


def tm(texte: str, *args, **kwargs) -> str:
    """Comme t(), mais pour un texte multi-ligne dont la mise en forme compte."""
    if _courante.get() == DEFAUT:
        s = _catalogue_brut_fr().get(texte) if ACCENTS else texte
        if s is None:
            MANQUANTES_FR.add(texte)
            s = texte
    else:
        brut = _catalogue_brut()
        s = brut.get(texte)
        if s is None:
            MANQUANTES.add(texte)
            s = texte
    return s.format(*args, **kwargs) if (args or kwargs) else s


_BRUT: dict[str, str] | None = None


def _catalogue_brut() -> dict[str, str]:
    global _BRUT
    if _BRUT is None:
        chemin = Path(__file__).parent / "locales" / "en.json"
        _BRUT = json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}
    return _BRUT


# --- textes des scripts (static/*.js) ------------------------------------
# Transmis par base.html dans window.TF_T, dans la langue de la page. Toute
# chaine passee a T('...') dans un script doit figurer ici : les tests le
# verifient.
TEXTES_JS = [
    # 3.7.1 : changer l'heure dans la vue jour (static/dayview-move.js)
    "echeance {0}",
    # 3.6.1 : etape de la visite guidee sur le glisser-deposer
    "Ou deplace-la toi-meme",
    "Attrape une tache et lache-la sur un autre jour : seule la date change, l'heure reste. Au telephone, appui long puis glisse. Ca marche aussi dans le Calendrier.",
    # 3.6 : glisser-deposer (static/move.js)
    "Lacher sur : {0}",
    "Choisis un autre jour",
    "Ton tableau de bord",
    "Quatre chiffres pour situer la journee : ce qui a depasse son echeance, ce qui tombe aujourd'hui, la semaine qui vient, et ce que tu as deja termine.",
    "La charge des 7 jours",
    "Chaque barre additionne les durees estimees du jour. Une barre qui depasse ta capacite est hachuree en rouge : la journee ne tiendra pas, et tu le vois avant de la vivre.",
    "Creons ta premiere tache",
    "Ce bouton est accessible depuis n'importe quelle page. Clique sur Suivant, on y va ensemble.",
    "Un intitule clair",
    "Ecris ce que tu dois faire, comme tu le dirais a voix haute. « Rappeler le garage » vaut mieux que « Garage ».",
    "Une categorie",
    "Elle sert a deux choses : retrouver tes taches, et surtout apprendre separement le temps que prend chaque type de travail. Tu peux en creer une a la volee dans le champ d'a cote.",
    "Le coeur de l'outil",
    "Estime la duree, meme approximativement. Quand tu termineras la tache, tu saisiras le temps reellement passe. Des la deuxieme tache du meme genre, ce champ se remplira tout seul a partir de ton propre historique.",
    "Les rappels",
    "Par defaut la tache suit les reglages de ton compte. Pour une echeance sensible, tu peux lui donner son propre rythme sans toucher au reste.",
    "Ce qui n'est pas du travail",
    "Sport, rendez-vous, cours : ces plages ne sont pas des taches. Elles <strong>retirent du temps disponible</strong> au lieu d'ajouter de la charge. Sans elles, l'outil croit que tu as six heures devant toi alors que tu en as quatre.",
    "Quand la semaine coince",
    "Cette page repere les journees en depassement et propose des decalages precis. Rien ne bouge sans que tu valides : l'outil conseille, il ne reorganise pas ton agenda dans ton dos.",
    "Tu gardes la main",
    "Rappels et recap du matin se coupent ici, independamment l'un de l'autre. Tu trouveras aussi sur cette page ta capacite par jour, tes jours travailles, tes categories et le flux pour ton agenda.",
    "C'est tout",
    "Ce champ cherche dans tes intitules, tes notes et tes types, taches terminees comprises. Bonne route : la presentation complete reste disponible dans les reglages.",
    "Terminer",
    "Suivant",
    "Fermer la visite",
    "Passer",
    "a jour",
    "hors ligne",
    "(titre manquant)",
    "duree apprise",
    "sans date ni duree",
    "Demande transmise, en attente de prise en charge...",
    "Installation en cours...",
    "Redemarrage du service en cours...",
    "Mise a jour terminee.",
    "Rechargement...",
    "Echec :",
    "voir le journal."
]


def textes_js() -> dict:
    """{ texte francais : texte affiche } pour les scripts de la page."""
    if langue() == DEFAUT and not ACCENTS:
        return {}
    return {k: traduire(k) for k in TEXTES_JS}

