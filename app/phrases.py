"""Phrases d'accompagnement des mails de rappel.

Le mail donne les faits ; ces phrases donnent le ton. Elles sont choisies
selon la situation reelle de la tache (en avance, jour J, en retard, tache
courte, gros chantier) : une vanne sur le retard n'a aucun sens deux jours
avant l'echeance, et un chantier de six heures ne merite pas de blague.

Reglage dans .env. Le champ doit exister dans app/config.py :
`reminder_tone: str = "neutre"` dans la classe Settings, sinon pydantic
ignore la ligne du .env.

    REMINDER_TONE=neutre     aucune phrase, comportement d'origine
    REMINDER_TONE=motivant   encouragements sobres
    REMINDER_TONE=drole      ironie douce et auto-derision

Le tirage est deterministe : la phrase depend de la tache et du jour, pas du
hasard pur. Deux consequences voulues :

  - le bouton « Lancer les rappels maintenant » ressort la meme phrase a
    chaque clic, ce qui permet de tester sans que tout bouge ;
  - deux taches rappelees le meme matin n'ont pas la meme phrase, et une
    tache relancee trois jours de suite en change chaque jour.

Sans accents, comme le reste du projet : un mail moitie accentue moitie pas
se remarque tout de suite.
"""

import hashlib
import os
from datetime import datetime

try:
    from .config import settings
except ImportError:  # module lance seul, hors application
    settings = None

TONES = ("neutre", "motivant", "drole")

# Au-dela, la tache est traitee comme un gros morceau : ton sobre, pas de
# vanne. Seule la duree estimee compte, rien d'autre : c'est le seul critere
# qui se lit de la meme facon pour tout le monde.
LONG_TASK_MINUTES = 240

# En dessous, la tache est traitee comme rapide : l'argument qui marche est
# « c'est plus court a faire qu'a repousser ».
SHORT_TASK_MINUTES = 30


PHRASES = {
    "drole": {
        "early": [
            "Rien ne brule encore, mais ca ne se fera pas tout seul.",
            "Tu as le temps. C'est exactement ce qu'on se disait la derniere fois.",
            "Envoye en avance, comme ca tu peux culpabiliser plus longtemps.",
            "Ceci est un rappel amical. Les suivants le seront moins.",
            "Encore quelques jours. Profites-en, ca passe vite.",
            "On est large. Enfin, on etait large.",
        ],
        "digest": [
            "Voila la journee. Elle ne se fera pas toute seule.",
            "Le programme du jour. Les surprises viendront d'elles-memes.",
            "Bonne journee. Le cafe est de ton cote.",
            "Tout est la. Il ne reste qu'a s'y mettre.",
            "Cafe d'abord, evidemment. Mais apres, ceci.",
            "Journee lancee. La liste attend, elle.",
        ],
        "digest_late": [
            "Il y a du retard. On fait comme si de rien n'etait ?",
            "Le passe est passe, mais il figure encore dans la liste.",
            "Quelques dossiers trainent. Ils te disent bonjour.",
            "En retard, mais organise. C'est deja ca.",
            "La liste s'allonge par le haut. Curieux, non ?",
            "Rien d'irrattrapable. Rien d'oublie non plus.",
        ],
        "today": [
            "C'est aujourd'hui. Pas demain, pas tout a l'heure : aujourd'hui.",
            "Jour J. Le cafe d'abord, la tache ensuite.",
            "L'echeance est arrivee, elle attend dehors.",
            "Derniere ligne droite, et elle est courte.",
            "Aujourd'hui ou jamais. Bon, plutot aujourd'hui.",
        ],
        "late": [
            "En retard. Ca arrive. Deux fois de suite, ca s'appelle une habitude.",
            "Cette tache commence a prendre la poussiere.",
            "Techniquement, l'echeance est derriere nous. Techniquement.",
            "Elle est toujours la. Elle attend. Elle est patiente.",
            "On ne juge pas. On rappelle, c'est tout.",
            "Le retard se rattrape mieux tot que tard. Donc : tot.",
        ],
        "short": [
            "Vingt minutes chrono et on n'en parle plus.",
            "Plus court a faire qu'a repousser.",
            "Le temps de lire ce mail, c'etait presque fini.",
            "Petite tache, petit effort, grande paix.",
        ],
        "big": [
            "Gros morceau : mieux vaut le commencer que le replanifier une fois de plus.",
            "Prevois large. Ton toi de la semaine prochaine te remerciera.",
            "Ce n'est pas une tache a caser entre deux choses.",
            "Celle-la, on ne la rate pas.",
        ],
    },
    "motivant": {
        "digest": [
            "Une journee de plus pour avancer. Prends-la dans l'ordre.",
            "Tu sais ou tu vas aujourd'hui : c'est deja la moitie du travail.",
            "Commence par la premiere. Le reste suivra.",
            "Bonne journee. Fais-en une de plus a ton actif.",
            "Rien d'insurmontable la-dedans. Un point apres l'autre.",
            "Le planning est clair. Il ne reste qu'a derouler.",
        ],
        "digest_late": [
            "Du retard, mais tout est visible. C'est ce qui permet de le rattraper.",
            "Reprends par le plus ancien : c'est celui qui pese le plus.",
            "Une journee suffit souvent a remettre la liste d'aplomb.",
            "Le retard se resorbe en commencant, pas en le regardant.",
            "Tu as le detail sous les yeux. Choisis-en une et attaque.",
            "Rien n'est perdu tant que rien n'est oublie.",
        ],
        "early": [
            "Tu as encore de la marge : c'est le meilleur moment pour t'y mettre.",
            "Commencer en avance, c'est finir sans stress.",
            "Rien d'urgent, juste de quoi prendre de l'avance.",
            "Un peu aujourd'hui, et demain sera calme.",
        ],
        "today": [
            "C'est aujourd'hui. Une bonne session et c'est plie.",
            "Jour J : concentre-toi dessus, le reste attendra.",
            "Tu sais faire. Il ne reste qu'a le faire.",
            "Une seule chose a boucler aujourd'hui, et c'est celle-ci.",
        ],
        "late": [
            "Un peu de retard, rien d'irrattrapable. On repart.",
            "La reprendre maintenant coute moins cher que d'y repenser tous les jours.",
            "Une heure dessus aujourd'hui et elle sort de la liste.",
            "Le plus dur est de la rouvrir. Apres, ca roule.",
        ],
        "short": [
            "C'est court : autant s'en debarrasser tout de suite.",
            "Quelques minutes suffisent pour la sortir de la liste.",
            "Une tache rapide de moins, c'est de la place pour les vraies.",
        ],
        "big": [
            "Gros chantier : decoupe-le, la premiere etape suffit pour aujourd'hui.",
            "Prends-le par un bout. L'avancement viendra tout seul.",
            "C'est celle qui merite ta meilleure plage horaire.",
            "Prevois large, travaille calme.",
        ],
    },
}


def current_tone() -> str:
    """Ton actif. Valeur inconnue ou absente = neutre.

    Le .env est charge par pydantic-settings, qui garde les valeurs dans son
    objet `settings` sans les recopier dans os.environ : c'est donc lui qui
    fait foi. Le repli sur os.getenv ne sert qu'a lancer ce module seul.
    """
    raw = getattr(settings, "reminder_tone", None) or os.getenv("REMINDER_TONE", "")
    tone = raw.strip().lower()
    return tone if tone in TONES else "neutre"


def context_of(task, now: datetime) -> str:
    """Situation de la tache, du plus specifique au plus general.

    L'ordre compte : « big » passe avant « late » pour qu'un gros chantier
    en retard reste sobre au lieu de recevoir une vanne.
    """
    minutes = task.estimated_minutes or 0

    if minutes >= LONG_TASK_MINUTES:
        return "big"
    if task.deadline.date() < now.date():
        return "late"
    if task.deadline.date() == now.date():
        return "today"
    if 0 < minutes <= SHORT_TASK_MINUTES:
        return "short"
    return "early"


def _index(task_id: int, day, size: int) -> int:
    """Tirage stable : meme tache + meme jour = meme phrase.

    sha1 plutot que hash() : hash() est randomise a chaque demarrage de
    Python depuis la 3.3, la phrase changerait donc a chaque redemarrage du
    service.
    """
    raw = f"{task_id}-{day.isoformat()}".encode()
    return int(hashlib.sha1(raw).hexdigest()[:8], 16) % size


def reminder_phrase(task, now: datetime | None = None, tone: str | None = None) -> str:
    """Phrase a coller en pied de mail. Chaine vide si ton neutre."""
    tone = tone or current_tone()
    if tone == "neutre" or task.deadline is None:
        return ""

    now = now or datetime.now()
    pool = PHRASES.get(tone, {}).get(context_of(task, now))
    if not pool:
        return ""
    # Chaque phrase est une cle du catalogue : traduite dans la langue du
    # mail (fixee par l'appelant), avec le meme tirage dans les deux langues.
    from .i18n import t
    return t(pool[_index(task.id or 0, now.date(), len(pool))])


def digest_phrase(
    seed: int, now: datetime | None = None, late: bool = False, tone: str | None = None
) -> str:
    """Phrase de pied du recap du matin. Chaine vide si le ton est neutre.

    `seed` remplace l'identifiant de tache du tirage des rappels : le recap
    ne porte sur aucune tache en particulier. On passe l'identifiant du
    compte, ce qui donne le meme comportement -- une phrase stable dans la
    journee, differente le lendemain.
    """
    tone = tone or current_tone()
    if tone == "neutre":
        return ""

    now = now or datetime.now()
    pool = PHRASES.get(tone, {}).get("digest_late" if late else "digest")
    if not pool:
        return ""
    from .i18n import t
    return t(pool[_index(seed or 0, now.date(), len(pool))])


if __name__ == "__main__":
    # Apercu de toutes les phrases sans lancer l'application :
    #     cd /opt/taskflow && .venv/bin/python -m app.phrases
    for tone, contexts in PHRASES.items():
        print(f"\n=== {tone.upper()} ===")
        for context, lines in contexts.items():
            print(f"\n  [{context}]")
            for line in lines:
                print(f"    {line}")
