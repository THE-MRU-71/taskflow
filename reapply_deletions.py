#!/usr/bin/env python3
"""Reapplique les suppressions apres la restauration d'une sauvegarde.

    cd /opt/taskflow
    .venv/bin/python reapply_deletions.py           # liste ce qui serait fait
    .venv/bin/python reapply_deletions.py --faire   # applique

A lancer **avant de remettre le service en ligne**, sur une base restauree.

Pourquoi c'est necessaire : une sauvegarde ramene les donnees telles
qu'elles etaient a sa date. Un compte supprime depuis y figure encore, et
sans cette etape il reviendrait a la vie -- une suppression demandee par
quelqu'un serait silencieusement annulee. C'est exactement ce que la page
/confidentialite promet de ne pas laisser arriver.

Le journal (`DELETION_LOG_PATH`) doit vivre sur un point de montage de
l'hote, hors du volume sauvegarde : s'il etait restaure avec le reste, il
aurait oublie les suppressions qu'il est cense rejouer.

Sans argument, le script n'ecrit rien : il affiche ce qu'il ferait. C'est
volontaire -- la commande se tape souvent dans l'urgence d'une remise en
service, et une suppression lancee par megarde ne se rattrape pas.
"""

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
os.chdir(Path(__file__).parent)

from sqlalchemy import select  # noqa: E402

from app.clisafe import sur  # noqa: E402
from app import deletions  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Task, User  # noqa: E402


def cree_apres(user, quand: str) -> bool:
    """Le compte a-t-il ete cree apres l'evenement du journal ?"""
    if not user.created_at or not quand or quand == "?":
        return False
    return user.created_at.isoformat(timespec="seconds") > quand


def main() -> int:
    appliquer = "--faire" in sys.argv[1:]

    evenements = deletions.lire()
    if not evenements:
        chemin = settings.deletion_log_path or "(aucun chemin configure)"
        print(f"Journal vide ou introuvable : {chemin}")
        print("Rien a reappliquer. Si des comptes ont ete supprimes depuis la")
        print("sauvegarde, il faudra les retirer a la main.")
        return 0

    comptes = []
    taches = []
    for e in evenements:
        if e.get("evenement") == "compte_supprime" and e.get("email"):
            comptes.append((e["email"], e.get("quand", "?"), e.get("motif", "?")))
        elif e.get("evenement") == "tache_supprimee" and e.get("task_id"):
            taches.append((e.get("email", "?"), int(e["task_id"]), e.get("quand", "?")))

    print(f"{len(evenements)} evenement(s) dans le journal.\n")

    a_faire_comptes = []
    a_faire_taches = []

    with SessionLocal() as db:
        for email, quand, motif in comptes:
            user = db.execute(
                select(User).where(User.email == email)
            ).scalar_one_or_none()
            # Un compte cree apres la suppression journalisee porte la meme
            # adresse, mais ce n'est pas celui qui a ete supprime : on n'y
            # touche pas (exemple : quelqu'un s'est reinscrit depuis).
            if user is not None and not cree_apres(user, quand):
                a_faire_comptes.append((user.id, email, quand, motif))

        for email, task_id, quand in taches:
            tache = db.get(Task, task_id)
            # Un identifiant peut avoir ete reattribue a une autre tache
            # depuis : on ne supprime que si elle appartient toujours au
            # compte qui l'avait effacee.
            if tache is not None and tache.user and tache.user.email == email:
                a_faire_taches.append((task_id, email, tache.title, quand))

        if not a_faire_comptes and not a_faire_taches:
            print("Rien a faire : la base ne contient aucune donnee supprimee.")
            return 0

        for _, email, quand, motif in a_faire_comptes:
            print(f"  COMPTE  {sur(email):<32} supprime le {sur(quand)} ({sur(motif)})")
        for task_id, email, titre, quand in a_faire_taches:
            print(f"  TACHE   #{task_id} « {sur(titre)} » de {sur(email)}, supprimee le {sur(quand)}")

        if not appliquer:
            print(f"\n{len(a_faire_comptes)} compte(s) et {len(a_faire_taches)} "
                  f"tache(s) a supprimer de nouveau.")
            print("Relance avec --faire pour appliquer.")
            return 0

        dossiers = []
        for user_id, email, _, _ in a_faire_comptes:
            user = db.get(User, user_id)
            if user is None:
                continue
            dossiers += [
                Path(settings.upload_dir) / f"task_{t.id}"
                for t in db.execute(
                    select(Task).where(Task.user_id == user_id)
                ).scalars()
            ]
            db.delete(user)

        for task_id, _, _, _ in a_faire_taches:
            tache = db.get(Task, task_id)
            if tache is not None:
                dossiers.append(Path(settings.upload_dir) / f"task_{task_id}")
                db.delete(tache)

        db.commit()

    for dossier in dossiers:
        shutil.rmtree(dossier, ignore_errors=True)

    print(f"\n{len(a_faire_comptes)} compte(s) et {len(a_faire_taches)} tache(s) "
          f"supprime(s) de nouveau.")
    print("Le service peut etre remis en ligne :  systemctl start taskflow")
    return 0


if __name__ == "__main__":
    sys.exit(main())
