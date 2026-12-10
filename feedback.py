#!/usr/bin/env python3
"""Affiche les retours laisses par les utilisateurs.

    cd /opt/taskflow
    .venv/bin/python feedback.py              les retours non traites
    .venv/bin/python feedback.py --tous       tout l'historique
    .venv/bin/python feedback.py --traite 12  marquer le retour 12 comme traite

Chaque retour part aussi par mail a ADMIN_EMAIL. Cette liste est le filet :
un mail peut se perdre, une ligne en base non.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
os.chdir(Path(__file__).parent)

from sqlalchemy import select  # noqa: E402

from app.clisafe import sur  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Feedback  # noqa: E402


def afficher(tous: bool) -> int:
    with SessionLocal() as db:
        requete = select(Feedback).order_by(Feedback.created_at.desc())
        if not tous:
            requete = requete.where(Feedback.handled.is_(False))
        retours = db.execute(requete).scalars().all()

        if not retours:
            print("Aucun retour non traite." if not tous else "Aucun retour.")
            return 0

        for r in retours:
            quand = r.created_at.strftime("%d/%m/%Y %H:%M") if r.created_at else "?"
            etat = "" if r.handled else "  [non traite]"
            print(f"\n--- #{r.id}  {quand}  {sur(r.email)}{etat}")
            for ligne in r.message.splitlines():
                print(f"    {sur(ligne)}")

        print(f"\n{len(retours)} retour(s).")
        if not tous:
            print("Marquer comme traite : .venv/bin/python feedback.py --traite <id>")
    return 0


def marquer(identifiant: str) -> int:
    try:
        numero = int(identifiant)
    except ValueError:
        print("Numero attendu apres --traite.")
        return 1

    with SessionLocal() as db:
        retour = db.get(Feedback, numero)
        if retour is None:
            print(f"Aucun retour #{numero}.")
            return 1
        retour.handled = True
        db.commit()
        print(f"Retour #{numero} marque comme traite.")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "--traite":
        return marquer(args[1]) if len(args) > 1 else marquer("")
    return afficher(tous=bool(args and args[0] == "--tous"))


if __name__ == "__main__":
    sys.exit(main())
