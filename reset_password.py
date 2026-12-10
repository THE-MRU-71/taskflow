#!/usr/bin/env python3
"""Reinitialise le mot de passe d'un compte, depuis le serveur.

    cd /opt/taskflow
    .venv/bin/python reset_password.py quelquun@exemple.com

Depuis la version 2.0, chacun peut reinitialiser son mot de passe
seul, depuis « Mot de passe oublie ? » sur la page de connexion. Ce script
reste pour les cas ou le lien ne peut pas servir : plus d'acces a la boite
mail, serveur SMTP en panne. Verifie alors de vive voix que la demande vient
bien de la bonne personne.

Le mot de passe est saisi sans apparaitre a l'ecran et ne passe jamais par la
ligne de commande : un mot de passe tape dans une commande reste dans
l'historique du shell, lisible par tout ce qui lit ce fichier ensuite.
"""

import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
os.chdir(Path(__file__).parent)

from sqlalchemy import select  # noqa: E402

from app.auth import end_all_sessions, hash_password  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402

MIN_LENGTH = 8


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip().split("\n\n")[1])
        print("\nComptes existants :")
        with SessionLocal() as db:
            for user in db.execute(select(User).order_by(User.email)).scalars():
                print(f"  {user.email}")
        return 1

    adresse = sys.argv[1].strip().lower()

    with SessionLocal() as db:
        user = db.execute(
            select(User).where(User.email == adresse)
        ).scalar_one_or_none()

        if user is None:
            print(f"Aucun compte avec l'adresse {adresse}.")
            print("Relance sans argument pour voir la liste des comptes.")
            return 1

        print(f"Compte : {user.email}")
        nouveau = getpass.getpass("Nouveau mot de passe : ")
        if len(nouveau) < MIN_LENGTH:
            print(f"Trop court : {MIN_LENGTH} caracteres au minimum.")
            return 1
        if nouveau != getpass.getpass("Confirme : "):
            print("Les deux saisies different, rien n'a ete change.")
            return 1

        user.password_hash = hash_password(nouveau)
        # Deconnecte tous les appareils : si le compte etait utilise par
        # quelqu'un d'autre, il en sort maintenant.
        end_all_sessions(None, user)
        db.commit()

    print(f"\nMot de passe change pour {adresse}.")
    print("Transmets-le par un canal separe, et demande a la personne de le")
    print("changer elle-meme depuis Reglages des sa connexion : tant qu'elle")
    print("ne l'a pas fait, tu connais son mot de passe.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
