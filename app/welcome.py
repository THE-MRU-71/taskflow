"""Presentation d'accueil : ce que l'outil sait faire, dit une seule fois.

Le contenu vit ici et non dans le gabarit, parce qu'il sert deux fois : sur le
tableau de bord au premier passage, et dans le mail envoye a l'inscription.
Deux redactions separees divergeraient a la premiere modification.

Pourquoi les deux plutot que l'un ou l'autre :

  - **le panneau** arrive au bon moment, quand la personne a l'outil sous les
    yeux et peut essayer tout de suite ;
  - **le mail** se retrouve trois semaines plus tard, quand on se demande a
    quoi servait ce truc, et il prouve au passage que l'adresse de connexion
    recoit bien -- si ce mail n'arrive pas, aucun rappel n'arrivera non plus.

Le ton est volontairement court : une personne qui decouvre un outil ne lit
pas un manuel. Le README est la pour le reste.
"""

# Chaque entree : titre, une phrase, et l'endroit ou ca se passe.
FEATURES = [
    (
        "Il apprend combien de temps tu mets",
        "Note le temps reellement passe quand tu termines une tache. Des la "
        "deuxieme du meme genre, la duree se pre-remplit toute seule, et le "
        "tableau de bord te dit si tu sous-estimes ou sur-estimes.",
        "Tableau de bord",
    ),
    (
        "Il te previent avant l'echeance",
        "Un mail part sur ton adresse de connexion avant chaque echeance, et "
        "relance tant que la tache n'est pas faite. Tu choisis combien de "
        "jours avant, a quelle heure, a quel rythme -- ou tu coupes tout "
        "d'un interrupteur, quand tu veux.",
        "Reglages",
    ),
    (
        "Un recap chaque matin",
        "Ce qui est en retard, ce qui tombe aujourd'hui, et le temps qu'il te "
        "reste vraiment dans la journee. Rien a signaler, pas de mail. Il se "
        "coupe separement des rappels.",
        "Reglages",
    ),
    (
        "Il dit quand la semaine ne tient pas",
        "Les journees en depassement sont reperees, avec des decalages "
        "concrets a valider. Rien ne bouge sans ton accord.",
        "Planning",
    ),
    (
        "Le temps hors travail compte aussi",
        "Sport, rendez-vous, cours : ces plages retirent du temps disponible "
        "au lieu d'ajouter de la charge. La capacite affichee devient realiste.",
        "Activites",
    ),
    (
        "Un chronometre qui te suit",
        "Lance-le depuis le telephone, il reste visible sur l'ordinateur. Ou "
        "saisis les creneaux apres coup si tu as oublie.",
        "Fiche d'une tache",
    ),
    (
        "Tes echeances dans ton agenda",
        "Un flux a ajouter a Google Agenda, Apple Calendrier ou Thunderbird. "
        "Chaque tache y occupe un vrai creneau, pas un point.",
        "Reglages",
    ),
]

FIRST_STEPS = [
    "Cree une premiere tache avec une echeance et une duree estimee.",
    "Passe par les reglages pour choisir l'heure de tes rappels, ou les "
    "couper si tu prefere ne rien recevoir par mail.",
    "Renseigne ta capacite par jour et tes jours travailles : tout le "
    "planning en depend.",
]


def build_message(user, base_url: str) -> tuple[str, str]:
    """Mail de bienvenue, dans la langue du compte. Texte brut, comme les
    rappels. Les textes de FEATURES et FIRST_STEPS sont des cles de
    traduction : le meme catalogue sert a la page d'accueil."""
    from .i18n import en_langue, t

    with en_langue(getattr(user, "lang", None)):
        lignes = [
            t("Bienvenue sur Taskflow, {0}.", user.email),
            "",
            t("Ton compte est cree. Ce que l'outil sait faire, en sept points :"),
            "",
        ]
        for titre, texte, ou in FEATURES:
            lignes.append(f"* {t(titre)}")
            lignes.append(f"  {t(texte)}")
            lignes.append(f"  -> {t(ou)}")
            lignes.append("")

        lignes.append(t("POUR COMMENCER"))
        for etape in FIRST_STEPS:
            lignes.append(f"  - {t(etape)}")
        lignes.append("")
        lignes.append(t("Ouvrir Taskflow : {0}/", base_url))
        lignes.append("")
        lignes.append(t(
            "Ce message part une seule fois, a la creation du compte. S'il est "
            "arrive, tes rappels arriveront aussi."
        ))
        return t("Bienvenue sur Taskflow"), "\n".join(lignes)
