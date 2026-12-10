"""Configuration des mails depuis le navigateur (3.9.0).

Au premier lancement, tant qu'aucun compte n'existe et que SMTP_HOST est vide
dans .env, la page de connexion envoie vers /configuration/mails : serveur
SMTP, expediteur, adresse de l'administrateur. On peut aussi passer l'etape.
Ensuite, seul le compte administrateur peut y revenir (Reglages > A propos),
en redonnant son mot de passe.

Pourquoi un fichier dans data/ et pas .env : .env appartient a root et le
service ne peut pas l'ecrire (ProtectSystem=strict). data/ est le seul dossier
que le service ecrit. Les valeurs de ce fichier PRIMENT sur celles de .env ;
« Revenir au .env » l'efface et retablit les valeurs lues au demarrage.

Le mot de passe SMTP y est en clair, comme dans .env : le fichier est cree
en 600 (lisible par le seul compte du service).
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from .config import settings

log = logging.getLogger("taskflow.mailsetup")

CHAMPS = ("smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from",
          "smtp_starttls", "smtp_ssl", "admin_email")

# Valeurs lues dans .env au demarrage, avant toute surcharge : c'est ce que
# « Revenir au .env » retablit.
_ORIGINE = {c: getattr(settings, c) for c in CHAMPS}


def fichier() -> Path:
    """mail-config.json, a cote de la base SQLite (donc dans data/)."""
    url = settings.database_url
    if url.startswith("sqlite:///"):
        return Path(url[len("sqlite:///"):]).parent / "mail-config.json"
    return Path("data") / "mail-config.json"


def lire() -> dict | None:
    try:
        return json.loads(fichier().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log.warning("mail-config.json illisible, ignore : %s", e)
        return None


def appliquer() -> None:
    """Reporte le fichier sur `settings` (au demarrage et apres chaque
    enregistrement). Un fichier « passe » ne change rien."""
    donnees = lire()
    if not donnees or donnees.get("skipped"):
        return
    for c in CHAMPS:
        if c in donnees:
            setattr(settings, c, donnees[c])


def depuis_interface() -> bool:
    donnees = lire()
    return bool(donnees and not donnees.get("skipped"))


def ecrire(valeurs: dict) -> None:
    """Ecriture atomique, fichier en 600 des sa creation."""
    cible = fichier()
    cible.parent.mkdir(parents=True, exist_ok=True)
    tmp = cible.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({**valeurs, "saved_at": datetime.now().isoformat(timespec="seconds")},
                  f, ensure_ascii=False, indent=2)
    os.replace(tmp, cible)


def enregistrer(valeurs: dict) -> None:
    ecrire({c: valeurs[c] for c in CHAMPS})
    appliquer()


def passer() -> None:
    ecrire({"skipped": True})


def revenir_au_env() -> None:
    try:
        fichier().unlink()
    except FileNotFoundError:
        pass
    for c, v in _ORIGINE.items():
        setattr(settings, c, v)


def a_proposer(aucun_compte: bool) -> bool:
    """La page de connexion doit-elle envoyer vers la configuration ?"""
    return (settings.mail_setup_page and aucun_compte
            and lire() is None and not settings.smtp_host)


def securite_actuelle() -> str:
    if settings.smtp_ssl or settings.smtp_port == 465:
        return "ssl"
    return "starttls" if settings.smtp_starttls else "aucune"


def valeurs_formulaire() -> dict:
    """Ce que la page affiche : jamais le mot de passe."""
    return {
        "smtp_host": settings.smtp_host,
        "smtp_port": settings.smtp_port,
        "smtp_user": settings.smtp_user,
        "smtp_from": "" if settings.smtp_from == "taskflow@localhost" else settings.smtp_from,
        "securite": securite_actuelle(),
        "admin_email": settings.admin_email,
        "mot_de_passe_connu": bool(settings.smtp_password),
    }


def _adresse_valide(a: str) -> bool:
    return ("@" in a and "." in a.split("@")[-1] and " " not in a
            and "\n" not in a and "\r" not in a and len(a) <= 254)


def lire_formulaire(form) -> tuple[dict, str]:
    """Valide le formulaire. Renvoie (valeurs, erreur) ; erreur vide = ok.

    Un mot de passe laisse vide garde celui deja connu : la page ne le
    renvoie jamais au navigateur.
    """
    host = (form.get("smtp_host") or "").strip()
    user = (form.get("smtp_user") or "").strip()
    expediteur = (form.get("smtp_from") or "").strip()
    admin = (form.get("admin_email") or "").strip().lower()
    securite = form.get("securite") or "starttls"
    mot_de_passe = form.get("smtp_password") or ""
    valeurs = {
        "smtp_host": host, "smtp_user": user, "smtp_from": expediteur,
        "admin_email": admin,
        "smtp_password": mot_de_passe if mot_de_passe else settings.smtp_password,
        "smtp_starttls": securite == "starttls",
        "smtp_ssl": securite == "ssl",
        "smtp_port": 587,
    }
    try:
        valeurs["smtp_port"] = int(form.get("smtp_port") or (465 if securite == "ssl" else 587))
    except ValueError:
        return valeurs, "Le port doit etre un nombre (587 ou 465 en general)."
    if not host or any(ch.isspace() for ch in host) or len(host) > 253:
        return valeurs, "Indique le serveur SMTP, sans espace (ex. smtp.gmail.com)."
    if not 1 <= valeurs["smtp_port"] <= 65535:
        return valeurs, "Le port doit etre compris entre 1 et 65535."
    if securite not in ("starttls", "ssl", "aucune"):
        return valeurs, "Choix de securite inconnu."
    if expediteur and not _adresse_valide(expediteur):
        return valeurs, "L'adresse d'expedition n'est pas valide."
    if admin and not _adresse_valide(admin):
        return valeurs, "L'adresse de l'administrateur n'est pas valide."
    if any(ch in user for ch in "\r\n"):
        return valeurs, "L'identifiant ne peut pas contenir de saut de ligne."
    return valeurs, ""


def comme_config(valeurs: dict) -> SimpleNamespace:
    """Objet lu par mailer.send_email(cfg=...) pour tester sans appliquer."""
    return SimpleNamespace(**{c: valeurs[c] for c in CHAMPS})
