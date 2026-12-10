"""Affichage sans risque dans un terminal.

Les scripts d'administration (feedback.py, delete_account.py,
reapply_deletions.py) affichent des textes saisis par les utilisateurs :
adresses, retours, titres de taches. Un caractere de controle glisse dans
l'un d'eux serait interprete par le terminal de l'administrateur (lignes
effacees ou reecrites, titre de fenetre modifie). Ici, ils sont rendus
visibles sous forme echappee (\\x1b, \\n...) au lieu d'etre executes.
"""

import unicodedata


def sur(texte) -> str:
    s = "" if texte is None else str(texte)
    return "".join(
        c if (c == " " or not unicodedata.category(c).startswith("C")) else repr(c)[1:-1]
        for c in s
    )
