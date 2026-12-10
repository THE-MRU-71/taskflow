"""Import de taches depuis un autre outil.

Trois formats, reconnus tout seuls :
  - CSV quelconque : colonnes reconnues par leur nom (titre / title,
    echeance / due, duree / duration, categorie / category, notes...),
    separateur virgule, point-virgule (Excel en francais) ou tabulation ;
  - export CSV de Todoist (colonnes TYPE, CONTENT, DATE...) ;
  - export de Google Tasks (Tasks.json de Google Takeout).

L'import se fait en deux temps : analyse -> apercu -> confirmation. Entre
les deux, le resultat de l'analyse attend dans un fichier temporaire propre
au compte (uploads/.imports/), efface a la confirmation, a l'abandon, ou au
plus tard apres une heure. Rien n'est cree sans que la personne ait vu ce
qui allait l'etre.
"""

import csv
import io
import json
import re
import secrets
import time as _time
import unicodedata
from datetime import datetime, time
from pathlib import Path

from . import i18n
from .config import settings
from .quickadd import parse as parse_rapide

MAX_OCTETS = 2 * 1024 * 1024
MAX_TACHES = 1000
MAX_AVERT = 50
DUREE_VIE = 3600
HEURE_DEFAUT = time(18, 0)

SYNONYMES = {
    "title": ["titre", "title", "tache", "task", "nom", "name", "intitule", "sujet", "subject", "content"],
    "deadline": ["echeance", "deadline", "due", "due date", "date d'echeance", "date echeance",
                 "date limite", "date", "pour le"],
    "minutes": ["duree", "duree (min)", "duree estimee", "duration", "minutes", "estimation",
                "estimated_minutes", "temps"],
    "category": ["categorie", "category", "liste", "list", "projet", "project", "section", "dossier"],
    "notes": ["notes", "note", "description", "details", "commentaire", "commentaires", "comment"],
    "priority": ["priorite", "priority", "importance"],
    "done": ["termine", "terminee", "fait", "done", "completed", "statut", "status", "etat"],
}
OUI = {"1", "oui", "yes", "true", "vrai", "x", "fait", "termine", "terminee", "done",
       "completed", "complete", "closed"}


def _cle(texte: str) -> str:
    t = unicodedata.normalize("NFD", (texte or "").strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _dossier() -> Path:
    d = Path(settings.upload_dir) / ".imports"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------ conversions

def _lire_date_brute(brut: str) -> datetime | None:
    """ISO (2026-10-12, 2026-10-12T14:30, ...Z), ou jour/mois/annee a la
    francaise (12/10/2026, 12-10-2026 14:30). Sans heure : 18h00."""
    s = (brut or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?)?(?:Z|[+-]\d{2}:?\d{2})?$", s)
    if m:
        a, mo, j, h, mi = m.groups()
        try:
            if h is None or (h == "00" and mi == "00" and s.endswith("Z")):
                # Google Tasks donne minuit UTC pour « ce jour-la » : la date seule compte.
                return datetime.combine(datetime(int(a), int(mo), int(j)).date(), HEURE_DEFAUT)
            return datetime(int(a), int(mo), int(j), int(h), int(mi))
        except ValueError:
            return None
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})(?:\s+(\d{1,2})[:h](\d{2}))?$", s)
    if m:
        j, mo, a, h, mi = m.groups()
        an = int(a) + (2000 if len(a) == 2 else 0)
        try:
            if h is None:
                return datetime.combine(datetime(an, int(mo), int(j)).date(), HEURE_DEFAUT)
            return datetime(an, int(mo), int(j), int(h), int(mi))
        except ValueError:
            return None
    return None


def lire_date(brut):
    """Date d'une cellule importee ; annee hors 2000-2100 = non reconnue."""
    from .utils import date_plausible
    return date_plausible(_lire_date_brute(brut))


def lire_minutes(brut: str) -> int | None:
    s = (brut or "").strip().lower().replace(",", ".")
    if not s:
        return None
    if re.fullmatch(r"\d{1,4}", s):
        return int(s) if 0 < int(s) <= 24 * 60 else None
    r = parse_rapide(s)
    return r["minutes"] if not r["title"] else None


def lire_priorite(brut: str, todoist: bool = False) -> int:
    s = _cle(brut)
    if todoist:
        # Todoist : 4 = p1 (urgente) ... 1 = p4 (normale).
        return 1 if s in ("4", "3") else 2
    if s in ("1", "haute", "high", "urgent", "urgente", "!"):
        return 1
    if s in ("3", "basse", "low"):
        return 3
    return 2


# ---------------------------------------------------------------- formats

def _decoder(contenu: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return contenu.decode(enc)
        except UnicodeDecodeError:
            continue
    return contenu.decode("utf-8", errors="replace")


def _google_tasks(data) -> tuple[list[dict], list[str]]:
    listes = data.get("items", []) if isinstance(data, dict) else []
    if isinstance(data, dict) and "title" in data and "items" in data and data.get("kind") == "tasks#tasks":
        listes = [data]
    taches, avert, excedent = [], [], 0
    for liste in listes if isinstance(listes, list) else []:
        if not isinstance(liste, dict):
            continue
        nom_liste = str(liste.get("title") or "").strip()
        for it in liste.get("items", []) or []:
            if not isinstance(it, dict) or it.get("deleted"):
                continue
            titre = str(it.get("title") or "").strip()
            if not titre:
                continue
            if len(taches) >= MAX_TACHES:      # au-dela : compte, sans analyser
                excedent += 1
                continue
            echeance = lire_date(str(it.get("due") or ""))
            if it.get("due") and echeance is None:
                avert.append(i18n.t("« {0} » : date non reconnue ({1})", titre[:40], it.get("due")))
            taches.append({
                "title": titre, "deadline": echeance, "minutes": None,
                "category": nom_liste or None, "notes": str(it.get("notes") or "").strip(),
                "priority": 2, "done": it.get("status") == "completed",
            })
    return taches, avert, excedent


def _todoist(lignes) -> tuple[list[dict], list[str], int]:
    taches, avert, section, excedent = [], [], None, 0
    for l in lignes:
        type_ = _cle(l.get("TYPE", ""))
        if type_ == "section":
            section = (l.get("CONTENT") or "").strip() or None
            continue
        if type_ != "task":
            continue
        # Todoist ajoute les etiquettes (@maison) dans le titre : on les retire.
        titre = re.sub(r"\s@\S+", "", (l.get("CONTENT") or "")).strip()
        if not titre:
            continue
        if len(taches) >= MAX_TACHES:
            excedent += 1
            continue
        brut_date = (l.get("DATE") or "").strip()
        echeance = lire_date(brut_date)
        if brut_date and echeance is None:
            avert.append(i18n.t("« {0} » : date Todoist non reprise ({1})", titre[:40], brut_date))
        minutes = None
        if (l.get("DURATION") or "").strip():
            unite = _cle(l.get("DURATION_UNIT", ""))
            try:
                n = int(float(l["DURATION"]))
                minutes = n * (24 * 60 if unite.startswith("day") else 1)
                # Meme plafond que la saisie : une valeur aberrante ne doit pas
                # fausser les estimations ni le flux agenda.
                minutes = max(1, min(minutes, 24 * 60))
            except (ValueError, OverflowError):
                minutes = None
        taches.append({
            "title": titre, "deadline": echeance, "minutes": minutes,
            "category": section, "notes": (l.get("DESCRIPTION") or "").strip(),
            "priority": lire_priorite(l.get("PRIORITY", ""), todoist=True), "done": False,
        })
    return taches, avert, excedent


def _csv_generique(lignes, entetes: list[str]) -> tuple[list[dict], list[str], int]:
    colonnes = {}
    normes = {_cle(e): e for e in entetes}
    for champ, noms in SYNONYMES.items():
        for n in noms:
            if n in normes and normes[n] not in colonnes.values():
                colonnes[champ] = normes[n]
                break
    if "title" not in colonnes:
        raise ValueError(i18n.t("Aucune colonne de titre trouvee. La premiere ligne doit nommer les colonnes, "
            "par exemple : titre;echeance;duree;categorie;notes"))
    taches, avert, excedent = [], [], 0
    for n, l in enumerate(lignes, start=2):
        titre = (l.get(colonnes["title"]) or "").strip()
        if not titre:
            continue
        if len(taches) >= MAX_TACHES:
            excedent += 1
            continue
        brut_date = (l.get(colonnes["deadline"]) or "").strip() if "deadline" in colonnes else ""
        echeance = lire_date(brut_date)
        if brut_date and echeance is None:
            avert.append(i18n.t("Ligne {0} : date non reconnue ({1})", n, brut_date[:30]))
        brut_duree = (l.get(colonnes["minutes"]) or "").strip() if "minutes" in colonnes else ""
        minutes = lire_minutes(brut_duree)
        if brut_duree and minutes is None:
            avert.append(i18n.t("Ligne {0} : duree non reconnue ({1})", n, brut_duree[:20]))
        brut_etat = _cle(l.get(colonnes["done"], "")) if "done" in colonnes else ""
        taches.append({
            "title": titre,
            "deadline": echeance,
            "minutes": minutes,
            "category": (l.get(colonnes["category"]) or "").strip() or None if "category" in colonnes else None,
            "notes": (l.get(colonnes["notes"]) or "").strip() if "notes" in colonnes else "",
            "priority": lire_priorite(l.get(colonnes["priority"], "")) if "priority" in colonnes else 2,
            "done": brut_etat in OUI,
        })
    return taches, avert, excedent


def analyser(nom_fichier: str, contenu: bytes) -> dict:
    """Reconnait le format et en tire les taches. Leve ValueError avec un
    message lisible si le fichier ne peut pas servir."""
    if len(contenu) > MAX_OCTETS:
        raise ValueError(i18n.t("Fichier trop volumineux (2 Mo maximum)."))
    if not contenu.strip():
        raise ValueError(i18n.t("Le fichier est vide."))
    texte = _decoder(contenu)

    if nom_fichier.lower().endswith(".json") or texte.lstrip().startswith("{"):
        try:
            data = json.loads(texte)
            taches, avert, excedent = _google_tasks(data)
        except (ValueError, RecursionError, TypeError, AttributeError):
            raise ValueError(i18n.t("Fichier JSON illisible."))
        format_ = "Google Tasks"
        if not taches and not avert:
            raise ValueError(i18n.t("Aucune tache trouvee : ce JSON ne ressemble pas a un export Google Tasks (Tasks.json)."))
    else:
        echantillon = texte[:4096]
        try:
            dialecte = csv.Sniffer().sniff(echantillon, delimiters=",;\t")
            sep = dialecte.delimiter
        except csv.Error:
            sep = ";" if echantillon.count(";") > echantillon.count(",") else ","
        lecteur = csv.DictReader(io.StringIO(texte), delimiter=sep)
        entetes = [e or "" for e in (lecteur.fieldnames or [])]
        # Lecture ligne a ligne (pas de liste complete en memoire).
        if {"TYPE", "CONTENT"} <= set(entetes):
            taches, avert, excedent = _todoist(lecteur)
            format_ = "Todoist"
        else:
            taches, avert, excedent = _csv_generique(lecteur, entetes)
            format_ = "CSV"

    if not taches:
        raise ValueError(i18n.t("Aucune tache a importer dans ce fichier."))
    coupees = excedent
    taches = taches[:MAX_TACHES]
    # Les avertissements sont plafonnes eux aussi : 50 suffisent pour voir ce
    # qui cloche, le reste est resume.
    if len(avert) > MAX_AVERT:
        reste = len(avert) - MAX_AVERT
        avert = avert[:MAX_AVERT] + [i18n.t("... et {0} autre(s).", reste)]
    if coupees:
        avert.insert(0, i18n.t("{0} tache(s) au-dela de {1} ignorees : importe-les en un second fichier.", coupees, MAX_TACHES))
    for t in taches:
        t["title"] = t["title"][:200]
        t["category"] = (t["category"] or "")[:60] or None
        t["notes"] = (t["notes"] or "")[:5000]
    return {"format": format_, "tasks": taches, "warnings": avert}


# ------------------------------------------------------ attente d'apercu

def _serialiser(t: dict) -> dict:
    return {**t, "deadline": t["deadline"].isoformat() if t["deadline"] else None}


def mettre_en_attente(user_id: int, resultat: dict) -> str:
    nettoyer()
    jeton = secrets.token_urlsafe(16)
    chemin = _dossier() / f"{user_id}-{jeton}.json"
    donnees = {**resultat, "tasks": [_serialiser(t) for t in resultat["tasks"]]}
    chemin.write_text(json.dumps(donnees, ensure_ascii=False), encoding="utf-8")
    return jeton


def reprendre(user_id: int, jeton: str) -> dict | None:
    """Le resultat en attente, s'il appartient bien a ce compte."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,40}", jeton or ""):
        return None
    chemin = _dossier() / f"{user_id}-{jeton}.json"
    if not chemin.exists() or _time.time() - chemin.stat().st_mtime > DUREE_VIE:
        return None
    data = json.loads(chemin.read_text(encoding="utf-8"))
    for t in data["tasks"]:
        t["deadline"] = datetime.fromisoformat(t["deadline"]) if t["deadline"] else None
    return data


def oublier(user_id: int, jeton: str | None = None) -> None:
    """Efface un import en attente, ou tous ceux du compte (suppression)."""
    motif = f"{user_id}-{jeton}.json" if jeton else f"{user_id}-*.json"
    for f in _dossier().glob(motif):
        f.unlink(missing_ok=True)


def nettoyer() -> None:
    limite = _time.time() - DUREE_VIE
    for f in _dossier().glob("*.json"):
        try:
            if f.stat().st_mtime < limite:
                f.unlink(missing_ok=True)
        except OSError:
            pass


MODELE_CSV = (
    "titre;échéance;durée;catégorie;notes;priorité;terminé\r\n"
    "Rappeler le garage;12/10/2026 14:30;30;Perso;Demander le devis;haute;\r\n"
    "Déclaration d'impôts;15/10/2026;1h30;Administratif;;;\r\n"
    "Ranger le garage;;2h;Maison;;basse;\r\n"
)

# Meme modele, colonnes en anglais (reconnues aussi, voir SYNONYMES).
MODELE_CSV_EN = (
    "title;due;duration;category;notes;priority;done\r\n"
    "Call the garage;12/10/2026 14:30;30;Personal;Ask for the quote;high;\r\n"
    "Tax return;15/10/2026;1h30;Paperwork;;;\r\n"
    "Tidy the garage;;2h;Home;;low;\r\n"
)

