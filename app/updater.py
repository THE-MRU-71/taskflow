"""Mise a jour depuis l'interface : ce que l'application peut voir et demander.

L'application ne fait JAMAIS la mise a jour elle-meme : elle tourne sous
l'utilisateur `taskflow`, sans droit sur le systeme, et c'est tres bien
ainsi. Elle se contente de :
  - lister les archives deposees par root dans /opt/taskflow/updates ;
  - deposer une demande (le nom d'une de ces archives) ;
  - lire le statut et le journal ecrits par le service root.

Le travail est fait par /usr/local/sbin/taskflow-update (taskflow-update.sh
dans l'archive), lance par systemd des qu'une demande apparait. Voir ce
script pour les verifications faites avant d'installer quoi que ce soit.
"""

import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from . import changelog
from .config import settings

# taskflow-v3.9.0.tar.gz ; l'ancien nom taskflow-light-v2.1.1.tar.gz et les
# archives datees d'avant la v2.1.1 (taskflow-light-2026.09.30.2.tar.gz)
# restent reconnus pour un retour arriere.
NOM = re.compile(r"^taskflow(?:-light)?-(?:v(\d+\.\d+(?:\.\d+)?)|(\d{4}\.\d{2}\.\d{2}\.\d+))\.tar\.gz$")


log = logging.getLogger("taskflow.updater")

# 3.9.0 : release GitHub. Etiquette « v3.9.1 », archive jointe
# « taskflow-v3.9.1.tar.gz » (fabriquee par build.sh).
ETIQUETTE = re.compile(r"^v?(\d+\.\d+(?:\.\d+)?)$")
DEPOT = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _version_du_nom(nom: str) -> str | None:
    m = NOM.match(nom)
    return changelog.normaliser(m.group(1) or m.group(2)) if m else None


def _dossier_archives() -> Path:
    return Path(settings.updates_dir)


def _base() -> Path:
    return Path(settings.update_base)


def version_installee() -> str | None:
    versions = changelog.lire()
    return changelog.normaliser(versions[0]["version"]) if versions else None


def archives() -> list[dict]:
    """Archives presentes, la plus recente d'abord, situees par rapport a la
    version installee : « newer », « current » ou « older »."""
    dossier = _dossier_archives()
    if not dossier.is_dir():
        return []
    actuelle = version_installee()
    resultat = []
    for f in dossier.iterdir():
        v = _version_du_nom(f.name)
        if v is None or not f.is_file():
            continue
        if actuelle is None:
            rang = "newer"
        else:
            c, a = changelog.cle(v), changelog.cle(actuelle)
            rang = "newer" if c > a else ("current" if c == a else "older")
        resultat.append({
            "name": f.name,
            "version": v,
            "rank": rang,
            "size_mb": round(f.stat().st_size / (1024 * 1024), 1),
        })
    return sorted(resultat, key=lambda x: changelog.cle(x["version"]), reverse=True)


def service_installe() -> bool:
    """Le dossier de demande n'existe que si install.sh a mis le service en
    place. Sans lui, un bouton qui ne declencherait rien serait trompeur."""
    return (_base() / "request").is_dir()


def en_attente() -> bool:
    return (_base() / "request" / "pending").exists()


def demander(nom: str) -> None:
    """Depose la demande. Ecriture puis renommage : le service ne doit
    jamais lire un nom a moitie ecrit."""
    if not NOM.match(nom):
        raise ValueError("nom d'archive invalide")
    dossier = _base() / "request"
    tmp = dossier / ".pending.tmp"
    tmp.write_text(nom + "\n", encoding="utf-8")
    os.replace(tmp, dossier / "pending")


def demander_github(version: str) -> None:
    """Demande l'installation de la release vX.Y.Z. Le service root lit le
    depot dans .env et telecharge lui-meme : seul le numero passe ici."""
    m = ETIQUETTE.match(version or "")
    if not m:
        raise ValueError("version invalide")
    dossier = _base() / "request"
    tmp = dossier / ".pending.tmp"
    tmp.write_text(f"github:v{m.group(1)}\n", encoding="utf-8")
    os.replace(tmp, dossier / "pending")


# --- derniere release GitHub ------------------------------------------------
# Interrogee en arriere-plan : une page d'administration ne doit jamais
# attendre GitHub. Le resultat est garde en memoire ; un echec aussi (30 min),
# pour ne pas marteler l'API quand le reseau est coupe.
_cache: dict = {"at": 0.0, "release": None, "erreur": ""}
_verrou = threading.Lock()
_en_cours = threading.Event()


def depot() -> str:
    d = (settings.update_repo or "").strip()
    return d if DEPOT.match(d) else ""


def _appel_api(chemin: str):
    req = urllib.request.Request(
        settings.update_github_api.rstrip("/") + chemin,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "taskflow",
                 "X-GitHub-Api-Version": "2022-11-28"},
    )
    if settings.update_github_token.strip():
        req.add_header("Authorization", "Bearer " + settings.update_github_token.strip())
    with urllib.request.urlopen(req, timeout=8) as rep:
        return json.load(rep)


def verifier_github() -> dict | None:
    """Interroge GitHub maintenant. Renvoie la release, ou None (voir
    _cache["erreur"]). Une release sans archive jointe est signalee comme
    telle : le bouton d'installation n'a rien a telecharger."""
    d = depot()
    if not d:
        with _verrou:
            _cache.update(at=time.time(), release=None, erreur="UPDATE_REPO invalide ou vide")
        return None
    try:
        data = _appel_api(f"/repos/{d}/releases/latest")
        m = ETIQUETTE.match(str(data.get("tag_name") or ""))
        if not m:
            raise ValueError(f"etiquette inattendue : {data.get('tag_name')!r}")
        version = changelog.normaliser(m.group(1))
        noms = {a.get("name") for a in data.get("assets") or []}
        release = {
            "version": version,
            "tag": data.get("tag_name"),
            "url": data.get("html_url") or "",
            "published": (data.get("published_at") or "")[:10],
            "notes": (data.get("body") or "")[:4000],
            "asset_ok": f"taskflow-v{m.group(1)}.tar.gz" in noms,
        }
        with _verrou:
            _cache.update(at=time.time(), release=release, erreur="")
        return release
    except urllib.error.HTTPError as e:
        erreur = (f"HTTP {e.code}" + (" : depot introuvable, ou prive sans UPDATE_GITHUB_TOKEN"
                                       if e.code == 404 else ""))
    except Exception as e:  # reseau coupe, DNS, JSON...
        erreur = str(e) or e.__class__.__name__
    log.info("Verification GitHub impossible : %s", erreur)
    with _verrou:
        # Echec : nouvel essai dans 30 minutes au plus tard.
        _cache.update(at=time.time() - max(0, settings.update_check_hours * 3600 - 1800),
                      release=_cache.get("release"), erreur=erreur)
    return None


def _rafraichir_en_fond() -> None:
    if _en_cours.is_set():
        return
    _en_cours.set()

    def _travail():
        try:
            verifier_github()
        finally:
            _en_cours.clear()
    threading.Thread(target=_travail, name="taskflow-github", daemon=True).start()


def release_github() -> dict:
    """Ce que l'on sait de la derniere release, sans jamais attendre :
    {release, erreur, at, newer}. Lance une verification en fond si le
    resultat a plus de UPDATE_CHECK_HOURS heures."""
    heures = settings.update_check_hours
    with _verrou:
        etat = dict(_cache)
    if heures > 0 and depot() and time.time() - etat["at"] > heures * 3600:
        _rafraichir_en_fond()
    rel = etat["release"]
    actuelle = version_installee()
    newer = bool(rel and (actuelle is None or changelog.cle(rel["version"]) > changelog.cle(actuelle)))
    return {"release": rel, "erreur": etat["erreur"], "newer": newer,
            "checked": datetime.fromtimestamp(etat["at"]).strftime("%d/%m/%Y %H:%M") if etat["at"] else "",
            "repo": depot()}


def statut() -> dict | None:
    try:
        data = json.loads((_base() / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def journal(lignes: int = 60) -> str:
    try:
        texte = (_base() / "update.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(texte.splitlines()[-lignes:])


def etat_pour_affichage() -> dict:
    """Tout ce que la page et son rafraichissement ont besoin de savoir."""
    s = statut() or {}
    return {
        "installed": version_installee(),
        "pending": en_attente(),
        "state": s.get("state"),
        "archive": s.get("archive"),
        "message": s.get("message"),
        "at": s.get("at"),
        "now": datetime.now().isoformat(timespec="seconds"),
    }
