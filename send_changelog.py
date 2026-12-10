"""Envoie par mail le journal des modifications apres une installation.

Lance automatiquement par install.sh. A la main :

    cd /opt/taskflow
    .venv/bin/python send_changelog.py            # envoie ce qui est nouveau
    .venv/bin/python send_changelog.py --dry-run  # affiche sans envoyer
    .venv/bin/python send_changelog.py --all      # renvoie tout l'historique

Principe : CHANGELOG.md liste les versions, la plus recente en tete. Le
fichier .changelog_sent retient la derniere version envoyee.
  - premier passage (fichier absent) : tout l'historique part ;
  - passages suivants : seulement les versions plus recentes ;
  - rien de neuf (reinstallation de la meme archive) : aucun mail.

Si l'envoi echoue, .changelog_sent n'est pas modifie : les memes versions
repartiront a la prochaine installation. Un journal perdu en silence serait
pire qu'un journal recu en double.

Destinataire : CHANGELOG_EMAIL dans .env, envoi par le serveur SMTP deja
configure pour les rappels. CHANGELOG_EMAIL vide = rien n'est envoye.
"""

import argparse
import socket
import sys
from datetime import datetime
from pathlib import Path

from app import changelog as _changelog
from app.config import settings
from app.mailer import send_email

# Lecture du fichier partagee avec le panneau d'annonces (app/changelog.py).
# Les noms sont re-exportes ici : parse et cle s'utilisent aussi depuis ce
# script, et les tests les appellent sous ce nom.
parse = _changelog.parse
cle = _changelog.cle


def a_envoyer(versions: list[dict], derniere: str | None) -> list[dict]:
    tri = sorted(versions, key=lambda v: cle(v["version"]), reverse=True)
    if derniere is None:
        return tri
    return [v for v in tri if cle(v["version"]) > cle(derniere)]


def construire(versions: list[dict], complet: bool) -> tuple[str, str]:
    recente = versions[0]
    maintenant = datetime.now().strftime("%d/%m/%Y à %H:%M")
    if complet:
        sujet = f"Taskflow : historique complet des modifications ({_changelog.affiche(recente['version'])})"
        intro = "Premier envoi : voici l’historique complet des modifications."
    elif len(versions) == 1:
        sujet = f"Taskflow : {_changelog.affiche(recente['version'])} installée"
        intro = "Modifications apportées par cette installation."
    else:
        sujet = f"Taskflow : {len(versions)} versions installées (jusqu’à {_changelog.affiche(recente['version'])})"
        intro = "Modifications apportées depuis la dernière installation."

    lignes = [
        intro,
        "",
        f"  Installation : {maintenant}",
        f"  Serveur      : {socket.gethostname()}",
        f"  Adresse      : {settings.base_url}",
        "",
    ]
    for v in versions:
        titre = f"Version {_changelog.affiche(v['version'])} du {v['date']}"
        lignes += ["=" * len(titre), titre, "=" * len(titre), "", v["body"], ""]
    lignes += ["--", "Journal complet sur le serveur : /opt/taskflow/CHANGELOG.md"]
    # Rappel du panneau d'annonces : c'est le moment de choisir ce que les
    # utilisateurs verront de cette mise a jour.
    if settings.admin_email.strip():
        lignes.append(
            "Annoncer les nouveautés aux utilisateurs : "
            f"{settings.base_url.rstrip('/')}/admin/annonces"
        )
    return sujet, "\n".join(lignes)


def main(argv=None) -> int:
    ici = Path(__file__).resolve().parent
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--file", default=str(ici / "CHANGELOG.md"))
    p.add_argument("--state", default=str(ici / ".changelog_sent"))
    p.add_argument("--all", action="store_true", help="renvoyer tout l'historique")
    p.add_argument("--dry-run", action="store_true", help="afficher sans envoyer")
    args = p.parse_args(argv)

    destinataire = settings.changelog_email.strip()
    if not destinataire and not args.dry_run:
        print("CHANGELOG_EMAIL vide dans .env : aucun envoi.")
        return 0

    fichier = Path(args.file)
    if not fichier.exists():
        print(f"{fichier} introuvable.")
        return 1
    versions = parse(fichier.read_text(encoding="utf-8"))
    if not versions:
        print("Aucune version trouvee dans le journal.")
        return 1

    etat = Path(args.state)
    derniere = None if args.all or not etat.exists() else (etat.read_text().strip() or None)
    nouvelles = a_envoyer(versions, derniere)
    if not nouvelles:
        print(f"Rien de nouveau depuis la version {derniere} : aucun mail.")
        return 0

    sujet, corps = construire(nouvelles, complet=derniere is None)
    if args.dry_run:
        print(f"A : {destinataire or '(CHANGELOG_EMAIL vide)'}\nObjet : {sujet}\n\n{corps}")
        return 0

    succes, detail = send_email(destinataire, sujet, corps)
    if not succes:
        print(f"Envoi impossible ({detail}). Il sera retente a la prochaine installation.")
        return 1

    etat.write_text(nouvelles[0]["version"] + "\n")
    print(f"Journal envoye a {destinataire} : {len(nouvelles)} version(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
