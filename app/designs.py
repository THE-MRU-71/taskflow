"""Habillages a l'essai, pour le compte administrateur seul (3.1).

Cinq directions visuelles appliquees aux pages existantes, choisies depuis
l'onglet « Designer ». C'est un banc d'essai : rien ne change pour les autres
comptes, qui ne recoivent ni l'onglet, ni la feuille de style, ni l'attribut.

Le choix vit dans la session, pas en base ni dans un cookie de plus :
  - aucune colonne a ajouter, aucune migration ;
  - la page confidentialite reste exacte (« un seul cookie, de session ») ;
  - a la deconnexion, l'interface d'origine revient toute seule -- un essai
    rate ne peut donc pas laisser l'administrateur devant une page illisible.

Un habillage n'est que du CSS (static/designs.css) accroche a l'attribut
data-design de <html>. Aucune route, aucun gabarit de page ne se comporte
differemment selon l'habillage.
"""

from . import announcements

CLE_SESSION = "design"

# cle -> (nom affiche, inspiration, description). L'ordre est celui de la
# page. Les noms sont des noms propres : ils ne se traduisent pas.
DESIGNS = {
    "graphite": ("Graphite", "Linear",
                 "Sombre et dense : barre laterale compacte, chiffres en mono, aucun effet."),
    "prism": ("Prism", "ClickUp",
              "Barre laterale violette, cartes arrondies, indicateurs colores."),
    "mosaic": ("Mosaic", "Monday",
               "Panneaux blancs sur fond gris, couleurs franches, titres appuyes."),
    "atelier": ("Atelier", "Asana",
                "Blanc et aere : titres fins, cartes au trait, boutons en pastille."),
    "lagoon": ("Lagoon", "",
               "Bandeau lagon fonce, navigation en pastilles, polices actuelles de Taskflow."),
}

# Habillages sombres : le gabarit force alors data-theme, pour que les
# reglages de couleur prevus pour le theme sombre s'appliquent aussi.
SOMBRES = {"graphite"}


def valide(choix: str | None) -> str:
    """La cle si elle designe un habillage connu, sinon chaine vide
    (= interface d'origine). Jamais la valeur recue telle quelle : elle finit
    dans un attribut HTML."""
    return choix if choix in DESIGNS else ""


def pour(request, user) -> str:
    """Habillage a appliquer a cette page : vide pour tout le monde sauf
    l'administrateur qui en a choisi un."""
    if not user or not announcements.is_admin(user):
        return ""
    try:
        return valide(request.session.get(CLE_SESSION))
    except Exception:
        # Gabarit rendu sans requete ni session (page d'erreur) : origine.
        return ""


def theme(design: str) -> str:
    """Valeur de data-theme imposee par un habillage."""
    return "sombre" if design in SOMBRES else "clair"


def liste() -> list[dict]:
    return [
        {"key": k, "name": nom, "inspired": inspire, "description": texte}
        for k, (nom, inspire, texte) in DESIGNS.items()
    ]
