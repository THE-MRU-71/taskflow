#!/usr/bin/env python3
"""Supprime un compte et tout ce qu'il contient, depuis le serveur.

    cd /opt/taskflow
    .venv/bin/python delete_account.py adresse@exemple.com

L'interface propose deja a chacun de supprimer son propre compte. Ce script
sert a l'autre cas : celui ou la personne ne peut plus se connecter, ne
repond plus, ou n'a jamais rien eu a faire la. Heberger le service, c'est
pouvoir reprendre la place -- sans avoir a bricoler du SQL a la main, ou on
oublie invariablement les fichiers deposes sur le disque.

Ce que la suppression emporte : le compte, ses taches, ses categories, ses
activites, ses creneaux de temps, ses etapes et ses pieces jointes, fichiers
compris. Les autres comptes ne sont pas touches.

Il n'y a pas de corbeille. La seule restauration possible est la sauvegarde
de la base, qui ramene TOUTE l'instance a sa date : les autres comptes
perdraient ce qu'ils ont fait depuis. Fais une copie avant si le moindre
doute subsiste :

    sqlite3 /opt/taskflow/taskflow.db ".backup /root/avant-suppression.db"
"""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import os  # noqa: E402

os.chdir(Path(__file__).parent)

from sqlalchemy import select  # noqa: E402

from app.clisafe import sur  # noqa: E402
from app import deletions  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Task, User  # noqa: E402


def lister() -> None:
    print("Comptes existants :\n")
    with SessionLocal() as db:
        comptes = db.execute(select(User).order_by(User.created_at)).scalars().all()
        if not comptes:
            print("  (aucun)")
            return
        for user in comptes:
            cree = user.created_at.strftime("%d/%m/%Y") if user.created_at else "?"
            taches = db.execute(
                select(Task).where(Task.user_id == user.id)
            ).scalars().all()
            print(f"  {sur(user.email):<32} cree le {cree}   {len(taches)} tache(s)")


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage : .venv/bin/python delete_account.py adresse@exemple.com\n")
        lister()
        return 1

    adresse = sys.argv[1].strip().lower()

    with SessionLocal() as db:
        user = db.execute(
            select(User).where(User.email == adresse)
        ).scalar_one_or_none()
        if user is None:
            print(f"Aucun compte avec l'adresse {sur(adresse)}.\n")
            lister()
            return 1

        taches = db.execute(
            select(Task).where(Task.user_id == user.id)
        ).scalars().all()
        cree = user.created_at.strftime("%d/%m/%Y") if user.created_at else "?"

        print(f"Compte  : {sur(user.email)}")
        print(f"Cree le : {cree}")
        print(f"Contenu : {len(taches)} tache(s)")
        print("\nCette suppression est definitive et sans retour arriere.")

        if input(f"Recopie l'adresse pour confirmer : ").strip().lower() != adresse:
            print("Adresse differente, rien n'a ete supprime.")
            return 1

        # Les fichiers joints vivent sur le disque, pas en base : la cascade
        # SQL effacerait leurs metadonnees et laisserait les fichiers
        # orphelins, sans plus rien pour dire ou ils etaient.
        dossiers = [
            Path(settings.upload_dir) / f"task_{tache.id}" for tache in taches
        ]

        db.delete(user)
        db.commit()

    # Trace hors base : sans elle, restaurer une sauvegarde ferait revivre ce
    # compte sans que rien ne le signale.
    if not deletions.compte_supprime(adresse, motif="admin"):
        print("\nATTENTION : le journal des suppressions n'a pas pu etre ecrit.")
        print("Note cette suppression quelque part : apres une restauration,")
        print("elle devra etre refaite a la main.")

    efface = 0
    for dossier in dossiers:
        if dossier.exists():
            shutil.rmtree(dossier, ignore_errors=True)
            efface += 1

    print(f"\nCompte {sur(adresse)} supprime.")
    if efface:
        print(f"{efface} dossier(s) de pieces jointes efface(s) du disque.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
