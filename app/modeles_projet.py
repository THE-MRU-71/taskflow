"""Modeles de projet (3.5).

Un modele, c'est la categorie choisie a la creation d'un projet : il decide
quels modules la page du projet propose et quels exemples ses champs
affichent. Le choix est fige a la creation (Project.modele).

Pour ajouter un modele : une entree de plus dans MODELES, et les textes
(label, description, exemples) dans app/locales/en.json et fr.json. Rien
d'autre a toucher -- les routes et les pages lisent tout ici.

Champs d'un modele :
  label          nom affiche dans la liste « Categorie »
  description    une phrase sous la liste, pour aider a choisir
  budget         True = page « Budget et participants » (tarifs, groupes,
                 paiements, depenses, export Excel)
  exemple_nom    exemple dans le champ « Nom du projet »
  exemple_tache  exemple dans le champ « Intitule » d'une tache du projet
  guide          (facultatif) nom de la video app/static/guides/<guide>.mp4
                 (et de son image d'attente <guide>.jpg). S'il est present,
                 un bouton « Guide d'utilisation : <label> » s'affiche sur
                 la page du projet et sur celle du budget.
  guide_langues  (facultatif) langues qui ont leur propre video, en plus du
                 francais : « en » -> app/static/guides/<guide>-en.mp4 et
                 <guide>-en.jpg. Une langue absente de la liste recoit la
                 video francaise.
  etapes         (facultatif) les etapes du guide, ecrites sous la video :
                 on les lit sans lancer la video, et on y revient vite.

Les textes sont des CLES de traduction (francais sans accents), traduites
a l'affichage.
"""

MODELES: dict[str, dict] = {
    "fete": {
        "label": "Fete",
        "description": "Taches a repartir, plus un budget : tarifs, groupes de participants, paiements recus et depenses.",
        "budget": True,
        "exemple_nom": "ex. Fete de fin d'annee",
        "exemple_tache": "ex. Reserver la salle",
        "guide": "fete",
        "guide_langues": ["en"],
        "etapes": [
            "Cree le projet avec la categorie « Fete ».",
            "Ajoute les autres organisateurs avec leur User ID (bloc Membres). Ils acceptent l'invitation depuis leur page Projets.",
            "Ouvre « Budget et participants ».",
            "Ajoute un tarif par prix : Adulte, Enfant...",
            "Ajoute un groupe par famille ou bande d'amis : le nombre de personnes a chaque tarif, et le responsable qui encaisse leur argent.",
            "Argent recu : ouvre le groupe (clic sur son nom) et enregistre le paiement, avec la date et le moyen. Un paiement en plusieurs fois est suivi tout seul ; le groupe est coche quand il a tout paye.",
            "Note les depenses : le prevu sert au budget, le reel le remplace une fois connu.",
            "Suis le resultat en haut de la page, et telecharge tout en Excel.",
        ],
    },
    "general": {
        "label": "General (taches seulement)",
        "description": "Des taches a repartir entre plusieurs personnes, sans budget.",
        "budget": False,
        "exemple_nom": "ex. Demenagement du bureau",
        "exemple_tache": "ex. Preparer la liste du materiel",
    },
}

# Modele propose en premier a la creation. Les projets crees avant la 3.5
# sont tous des « fete » (ils avaient deja le budget) : voir db.py.
MODELE_DEFAUT = "fete"


def modele(cle: str | None) -> dict:
    """Le modele d'une cle, ou celui par defaut si la cle est inconnue (un
    modele retire du code ne doit pas casser les projets qui l'utilisaient)."""
    return MODELES.get(cle or "", MODELES[MODELE_DEFAUT])


def cle_valide(cle: str | None) -> str:
    return cle if cle in MODELES else MODELE_DEFAUT


def fichier_guide(m: dict, lang: str) -> str:
    """Nom de base de la video du guide pour cette langue (sans extension)."""
    if lang in m.get("guide_langues", ()):
        return f"{m['guide']}-{lang}"
    return m["guide"]


def a_budget(projet) -> bool:
    return bool(modele(getattr(projet, "modele", None))["budget"])
