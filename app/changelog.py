"""Lecture de CHANGELOG.md.

Partage entre send_changelog.py (le mail envoye a chaque installation) et le
panneau d'annonces (/admin/annonces), pour que les deux lisent exactement
le meme fichier de la meme facon.
"""

import re
from pathlib import Path

ENTETE = re.compile(r"^## \[(?P<version>[0-9.]+)\] - (?P<date>\d{4}-\d{2}-\d{2})\s*$", re.M)

# Relatif au dossier de travail du service (/opt/taskflow), comme app/static.
FICHIER = Path("CHANGELOG.md")


def parse(texte: str) -> list[dict]:
    """Versions du fichier, dans l'ordre ou elles apparaissent."""
    reperes = list(ENTETE.finditer(texte))
    versions = []
    for i, m in enumerate(reperes):
        fin = reperes[i + 1].start() if i + 1 < len(reperes) else len(texte)
        versions.append({
            "version": m["version"],
            "date": m["date"],
            "body": texte[m.end():fin].strip(),
        })
    return versions


# Numerotation : MAJEUR.MINEUR, avec un troisieme chiffre pour les simples
# correctifs (2.1.1). Avant la v2.1.1, les versions etaient datees
# (2026.09.30.2) ; ces numeros restent enregistres sur les serveurs deja
# installes -- dernier mail de journal envoye, annonces publiees, archives
# dans updates/ -- et sont traduits ici pour se comparer correctement.
ANCIENNES = {
    "2026.09.24.1": "1.0",
    "2026.09.24.2": "1.1",
    "2026.09.25.1": "1.1.1",
    "2026.09.25.2": "1.1.2",
    "2026.09.25.3": "1.1.3",
    "2026.09.25.4": "1.2",
    "2026.09.30.1": "2.0",
    "2026.09.30.2": "2.1",
}
FORMAT = re.compile(r"^\d+\.\d+(?:\.\d+)?$")


def normaliser(version: str) -> str:
    """Numero actuel d'une version, ancienne datee ou non."""
    v = (version or "").strip().lstrip("vV")
    return ANCIENNES.get(v, v)


def cle(version: str) -> tuple:
    """2.1 -> (2, 1, 0) ; 2.1.1 -> (2, 1, 1) ; 2026.09.30.2 -> (2, 1, 0).

    Comparaison numerique, chiffre par chiffre : « 2.10 » vient bien apres
    « 2.9 », ce qu'une comparaison de chaines inverserait. Une ancienne
    version datee inconnue de la table garde son propre rang (2026, ...) :
    elle passe alors devant tout, plutot que d'etre perdue.
    """
    morceaux = tuple(int(x) for x in normaliser(version).split("."))
    return morceaux + (0,) * (3 - len(morceaux)) if len(morceaux) < 3 else morceaux


def affiche(version: str) -> str:
    """« v2.1 », pour l'affichage."""
    return "v" + normaliser(version) if version else ""


BREF = "En bref"


def en_bref(body: str) -> list[str]:
    """Lignes de la section « ### En bref » d'une version.

    Sans cette section (journal ecrit avant qu'elle existe, ou oubli), les
    trois premiers points de la version servent de resume : mieux vaut un
    resume approximatif qu'une version vide dans l'onglet.
    """
    lignes: list[str] = []
    dedans = False
    for ligne in body.splitlines():
        brut = ligne.rstrip()
        if brut.startswith("### "):
            if dedans:
                break
            dedans = brut[4:].strip() == BREF
            continue
        nette = brut.lstrip()
        if dedans and nette.startswith("- "):
            lignes.append(nette[2:].strip())
        elif dedans and nette and lignes and brut.startswith(" "):
            lignes[-1] += " " + nette
    if lignes:
        return lignes
    return [it["text"] for it in items(body)[:3]]


def detail(body: str) -> str:
    """Le corps d'une version sans sa section « En bref »."""
    sortie, saute = [], False
    for ligne in body.splitlines():
        if ligne.startswith("### "):
            saute = ligne[4:].strip() == BREF
        if not saute:
            sortie.append(ligne)
    return "\n".join(sortie).strip()


def items(body: str) -> list[dict]:
    """Points d'une version, avec la section qui les contient.

    « ### Correctifs » donne la section ; chaque ligne en « - » (ou en
    « - » indente, pour les sous-points) commence un point ; les lignes
    suivantes indentees le prolongent. Le texte est rejoint sur une ligne :
    il sera reformule par l'administrateur avant d'etre montre.
    """
    section = ""
    resultat: list[dict] = []
    for ligne in body.splitlines():
        brut = ligne.rstrip()
        if brut.startswith("### "):
            section = brut[4:].strip()
            continue
        if section == BREF:
            # Resume deja ecrit pour l'onglet Change log : le reprendre ici
            # ferait apparaitre chaque nouveaute deux fois dans les annonces.
            continue
        nette = brut.lstrip()
        if nette.startswith("- "):
            resultat.append({"section": section, "text": nette[2:].strip()})
        elif nette and resultat and brut.startswith(" "):
            resultat[-1]["text"] += " " + nette
    return resultat


def lire(fichier: Path | None = None) -> list[dict]:
    """Versions du journal, la plus recente d'abord ; [] si le fichier manque."""
    f = fichier or FICHIER
    if not f.exists():
        return []
    versions = parse(f.read_text(encoding="utf-8"))
    return sorted(versions, key=lambda v: cle(v["version"]), reverse=True)
