"""Journal des suppressions.

Une sauvegarde restauree ramene les donnees telles qu'elles etaient a sa
date -- y compris celles d'un compte supprime depuis. Sans trace exterieure,
personne ne saurait qu'il faut les effacer de nouveau, et une suppression
demandee par quelqu'un serait silencieusement annulee.

D'ou ce journal, volontairement **hors de la base** et sur un point de
montage de l'hote : s'il vivait dans le meme fichier SQLite, la restauration
l'emporterait avec le reste, et il ne servirait a rien. Il doit aussi etre
exclu des instantanes restaurables de ce meme volume.

Format : une ligne JSON par evenement, jamais modifiee, jamais relue par
l'application. Seul `reapply_deletions.py` s'en sert, apres restauration.

Contenu volontairement minimal : de quoi retrouver quoi effacer, rien de
plus. Conserver le detail de ce qu'on vient de supprimer serait absurde --
le journal deviendrait lui-meme la copie qu'on cherchait a faire disparaitre.
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path

from .config import settings

log = logging.getLogger("taskflow.deletions")


def _fichier() -> Path | None:
    chemin = (settings.deletion_log_path or "").strip()
    return Path(chemin) if chemin else None


def enregistrer(evenement: str, **details) -> bool:
    """Ajoute une ligne au journal. Renvoie True si elle est bien ecrite.

    Un echec n'interrompt jamais la suppression en cours : refuser d'effacer
    un compte parce qu'un disque est plein reviendrait a retenir les donnees
    de quelqu'un qui a demande leur effacement. L'echec part dans les logs,
    bruyamment, car il faudra rejouer la suppression a la main apres une
    restauration.
    """
    fichier = _fichier()
    if fichier is None:
        return False

    ligne = {"quand": datetime.now().isoformat(timespec="seconds"),
             "evenement": evenement, **details}
    try:
        fichier.parent.mkdir(parents=True, exist_ok=True)
        # Ouverture en ajout : deux processus (le service web et le job de
        # purge) peuvent ecrire, et une ecriture d'une seule ligne courte en
        # mode "a" n'est pas coupee en deux sous Linux.
        with fichier.open("a", encoding="utf-8") as sortie:
            sortie.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            sortie.flush()
            os.fsync(sortie.fileno())
        return True
    except OSError as erreur:
        log.error(
            "JOURNAL DES SUPPRESSIONS INDISPONIBLE (%s) : %s non enregistre -- %s",
            fichier, ligne, erreur,
        )
        return False


def compte_supprime(email: str, motif: str = "demande") -> bool:
    """motif : « demande » (l'utilisateur), « admin », « inactivite »,
    « non_confirme » (adresse jamais confirmee)."""
    return enregistrer("compte_supprime", email=email, motif=motif)


def tache_supprimee(email: str, task_id: int) -> bool:
    return enregistrer("tache_supprimee", email=email, task_id=task_id)


def lire() -> list[dict]:
    """Relit le journal. Utilise uniquement par reapply_deletions.py."""
    fichier = _fichier()
    if fichier is None or not fichier.exists():
        return []

    evenements = []
    for numero, ligne in enumerate(fichier.read_text(encoding="utf-8").splitlines(), 1):
        ligne = ligne.strip()
        if not ligne:
            continue
        try:
            evenements.append(json.loads(ligne))
        except json.JSONDecodeError:
            # Une ligne illisible -- coupure d'alimentation en pleine
            # ecriture -- ne doit pas empecher de traiter les autres.
            log.warning("Ligne %d du journal illisible, ignoree", numero)
    return evenements
